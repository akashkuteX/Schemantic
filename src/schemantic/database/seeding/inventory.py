import random
from collections.abc import Iterable, Sequence

from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig

WAREHOUSE_LOCATIONS = [
    ("Syracuse", "NY", "13202"),
    ("Chicago", "IL", "60601"),
    ("Los Angeles", "CA", "90012"),
    ("Dallas", "TX", "75201"),
    ("Atlanta", "GA", "30303"),
    ("Seattle", "WA", "98101"),
    ("Phoenix", "AZ", "85004"),
    ("Denver", "CO", "80202"),
    ("Philadelphia", "PA", "19103"),
    ("Miami", "FL", "33131"),
    ("Boston", "MA", "02108"),
    ("Minneapolis", "MN", "55401"),
]


def seed_inventory(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed + 8)

    existing = conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM business.warehouses
            UNION ALL
            SELECT 1 FROM business.inventory
            UNION ALL
            SELECT 1 FROM business.inventory_movements
        )
        """
    ).fetchone()

    if existing and existing[0]:
        raise RuntimeError("Inventory tables already contain data")

    if not 3 <= config.warehouse_count <= len(WAREHOUSE_LOCATIONS):
        raise ValueError("Invalid warehouse count")

    # Generate warehouses across US regions
    warehouse_count = copy_rows(
        conn,
        table="warehouses",
        columns=[
            "warehouse_code",
            "warehouse_name",
            "address_line_1",
            "city",
            "state",
            "postal_code",
            "country_code",
            "capacity_units",
            "created_at",
            "updated_at",
        ],
        rows=(
            (
                f"WH-{i:03d}",
                f"{city} Distribution Center",
                f"{100 + i} Commerce Way",
                city,
                state,
                postal_code,
                "US",
                config.product_count * 100,
                config.start_at,
                config.start_at,
            )
            for i, (city, state, postal_code) in enumerate(
                WAREHOUSE_LOCATIONS[: config.warehouse_count],
                start=1,
            )
        ),
    )

    warehouse_ids = [
        int(row[0])
        for row in conn.execute(
            """
            SELECT warehouse_id
            FROM business.warehouses
            ORDER BY warehouse_code
            """
        )
    ]

    product_ids = [
        int(row[0])
        for row in conn.execute(
            """
            SELECT product_id
            FROM business.products
            ORDER BY sku
            """
        )
    ]

    # Create one inventory record per warehouse and product
    inventory_count = copy_rows(
        conn,
        table="inventory",
        columns=[
            "warehouse_id",
            "product_id",
            "reorder_level",
            "updated_at",
        ],
        rows=(
            (
                warehouse_id,
                product_id,
                rng.randint(5, 25),
                config.start_at,
            )
            for warehouse_id in warehouse_ids
            for product_id in product_ids
        ),
    )

    # Allocate orders to warehouses
    allocate_order_warehouses(conn, config)

    # Retrieve inventory identities before starting COPY
    inventory_records = conn.execute(
        """
        SELECT inventory_id, reorder_level
        FROM business.inventory
        ORDER BY inventory_id
        """
    ).fetchall()

    def opening_rows() -> Iterable[Sequence[object]]:
        for inventory_id, reorder_level in inventory_records:
            # Some products begin below their reorder level
            if rng.random() < 0.15:
                quantity = rng.randint(1, max(1, reorder_level - 1))
            else:
                quantity = rng.randint(
                    reorder_level,
                    reorder_level * 2,
                )

            yield (
                inventory_id,
                f"OPEN-{inventory_id}",
                "restock",
                quantity,
                config.start_at,
            )

    opening_count = copy_rows(
        conn,
        table="inventory_movements",
        columns=[
            "inventory_id",
            "movement_reference",
            "movement_type",
            "quantity_delta",
            "occurred_at",
        ],
        rows=opening_rows(),
    )

    # Stage shipped order items for efficient SQL processing
    conn.execute(
        """
        CREATE TEMP TABLE seed_shipped_items
        ON COMMIT DROP AS
        SELECT
            oi.order_item_id,
            i.inventory_id,
            oi.quantity,
            h.changed_at AS shipped_at
        FROM business.order_items oi
        JOIN pg_temp.seed_order_warehouse ow
            ON oi.order_id = ow.order_id
        JOIN business.inventory i
            ON i.warehouse_id = ow.warehouse_id
            AND i.product_id = oi.product_id
        JOIN business.order_status_history h
            ON oi.order_id = h.order_id
            AND h.new_status = 'shipped'
        """
    )

    conn.execute(
        """
        CREATE UNIQUE INDEX
        ON pg_temp.seed_shipped_items(order_item_id)
        """
    )

    # Replenish stock at the beginning of each month
    restock_count = conn.execute(
        """
        INSERT INTO business.inventory_movements (
            inventory_id,
            movement_reference,
            movement_type,
            quantity_delta,
            occurred_at
        )
        SELECT
            inventory_id,
            'RESTOCK-' || inventory_id || '-' ||
                TO_CHAR(
                    month_start AT TIME ZONE 'UTC',
                    'YYYYMM'
                ),
            'restock'::business.inventory_movement_type,
            SUM(quantity)::INTEGER,
            GREATEST(month_start, %s)
        FROM (
            SELECT
                inventory_id,
                quantity,
                DATE_TRUNC(
                    'month',
                    shipped_at,
                    'UTC'
                ) AS month_start
            FROM pg_temp.seed_shipped_items
        ) monthly_demand
        GROUP BY inventory_id, month_start
        """,
        (config.start_at,),
    ).rowcount

    # Deduct stock for every shipped order item
    sale_count = conn.execute(
        """
        INSERT INTO business.inventory_movements (
            inventory_id,
            order_item_id,
            movement_reference,
            movement_type,
            quantity_delta,
            occurred_at
        )
        SELECT
            inventory_id,
            order_item_id,
            'SALE-' || order_item_id,
            'sale'::business.inventory_movement_type,
            -quantity,
            shipped_at
        FROM pg_temp.seed_shipped_items
        ORDER BY inventory_id, shipped_at, order_item_id
        """
    ).rowcount

    # Restore stock for successful product returns
    return_count = conn.execute(
        """
        INSERT INTO business.inventory_movements (
            inventory_id,
            order_item_id,
            movement_reference,
            movement_type,
            quantity_delta,
            occurred_at
        )
        SELECT
            s.inventory_id,
            s.order_item_id,
            'RETURN-' || r.refund_id,
            'customer_return'::business.inventory_movement_type,
            s.quantity,
            r.processed_at
        FROM business.refunds r
        JOIN pg_temp.seed_shipped_items s
            ON r.order_item_id = s.order_item_id
        WHERE r.status = 'succeeded'
          AND r.reason = 'product_return'
        """
    ).rowcount

    # Verify that stock balances match movement history
    mismatches = conn.execute(
        """
        SELECT COUNT(*)
        FROM business.inventory i
        LEFT JOIN (
            SELECT
                inventory_id,
                SUM(quantity_delta) AS calculated_stock
            FROM business.inventory_movements
            GROUP BY inventory_id
        ) m
            ON i.inventory_id = m.inventory_id
        WHERE i.quantity_on_hand
            <> COALESCE(m.calculated_stock, 0)
        """
    ).fetchone()

    if mismatches != (0,):
        raise RuntimeError("Inventory reconciliation failed")

    return {
        "warehouses": warehouse_count,
        "inventory": inventory_count,
        "inventory_movements": (opening_count + restock_count + sale_count + return_count),
    }


def allocate_order_warehouses(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> None:
    # Allocate orders regionally and distribute them across warehouses
    conn.execute(
        """
        CREATE TEMP TABLE seed_order_warehouse
        ON COMMIT DROP AS
        WITH warehouse_regions AS (
            SELECT
                warehouse_id,
                CASE
                    WHEN state IN ('NY', 'MA', 'PA', 'FL', 'GA')
                        THEN 'east'
                    WHEN state IN ('CA', 'WA', 'AZ')
                        THEN 'west'
                    ELSE 'central'
                END AS region
            FROM business.warehouses
        ),
        ranked_warehouses AS (
            SELECT
                warehouse_id,
                region,
                ROW_NUMBER() OVER (
                    PARTITION BY region
                    ORDER BY warehouse_id
                ) AS warehouse_rank,
                COUNT(*) OVER (
                    PARTITION BY region
                ) AS warehouse_count
            FROM warehouse_regions
        ),
        order_regions AS (
            SELECT
                order_id,
                order_number,
                CASE
                    WHEN shipping_state IN (
                        'NY', 'MA', 'PA', 'FL', 'GA'
                    )
                        THEN 'east'
                    WHEN shipping_state IN ('CA', 'WA', 'AZ')
                        THEN 'west'
                    ELSE 'central'
                END AS region
            FROM business.orders
        ),
        ranked_orders AS (
            SELECT
                order_id,
                region,
                ROW_NUMBER() OVER (
                    PARTITION BY region
                    ORDER BY order_number
                ) AS order_rank
            FROM order_regions
        )
        SELECT
            o.order_id,
            w.warehouse_id
        FROM ranked_orders o
        JOIN ranked_warehouses w
            ON o.region = w.region
            AND w.warehouse_rank = (
                (o.order_rank - 1) % w.warehouse_count
            ) + 1
        """
    )

    conn.execute(
        """
        ALTER TABLE pg_temp.seed_order_warehouse
        ADD PRIMARY KEY (order_id)
        """
    )

    result = conn.execute("SELECT COUNT(*) FROM pg_temp.seed_order_warehouse").fetchone()

    if result != (config.order_count,):
        raise RuntimeError("Some orders have no warehouse allocation")
