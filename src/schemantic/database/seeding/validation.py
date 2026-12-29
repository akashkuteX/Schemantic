from psycopg import Connection, sql
from psycopg.rows import TupleRow

from schemantic.database.seeding.config import SeedConfig


def validate_dataset(
    conn: Connection[TupleRow],
    config: SeedConfig,
    stats: dict[str, int],
) -> dict[str, int]:
    expected_counts = {
        **stats,
        "customer_segments": 4,
        "carriers": 4,
    }

    if len(expected_counts) != 20:
        raise RuntimeError("Expected exactly 20 business tables")

    actual_counts: dict[str, int] = {}

    print("\nValidating table counts...", flush=True)

    for table, expected in expected_counts.items():
        query = sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier("business", table))

        result = conn.execute(query).fetchone()

        if result is None or result[0] != expected:
            raise RuntimeError(f"Incorrect record count for {table}")

        actual_counts[table] = int(result[0])

    targets = {
        "categories": 20,
        "customers": config.customer_count,
        "products": config.product_count,
        "brands": config.brand_count,
        "suppliers": config.supplier_count,
        "orders": config.order_count,
        "campaigns": config.campaign_count,
        "discounts": config.discount_count,
        "warehouses": config.warehouse_count,
        "inventory": (config.warehouse_count * config.product_count),
        "product_reviews": config.review_count,
    }

    for table, expected in targets.items():
        if actual_counts.get(table) != expected:
            raise RuntimeError(f"Dataset target not met for {table}")

    print("PASS: Table counts and dataset targets", flush=True)

    def check(
        name: str,
        query: str,
        params: tuple[object, ...] = (),
    ) -> None:
        result = conn.execute(
            sql.SQL(query),
            params,
        ).fetchone()

        if result != (0,):
            raise RuntimeError(f"Validation failed: {name}. Violations: {result}")

        print(f"PASS: {name}", flush=True)

    # Every customer has exactly one default shipping address
    check(
        "Customer default addresses",
        """
        SELECT COUNT(*)
        FROM (
            SELECT c.customer_id
            FROM business.customers c
            LEFT JOIN business.addresses a
                ON c.customer_id = a.customer_id
            GROUP BY c.customer_id
            HAVING COUNT(a.address_id)
                FILTER (WHERE a.is_default_shipping) <> 1
        ) invalid
        """,
    )

    # Orders must occur within valid customer and campaign dates
    check(
        "Customer and campaign eligibility",
        """
        SELECT COUNT(*)
        FROM business.orders o
        JOIN business.customers c
            ON o.customer_id = c.customer_id
        LEFT JOIN business.campaigns m
            ON o.campaign_id = m.campaign_id
        WHERE o.ordered_at < c.created_at
           OR o.ordered_at >= %s
           OR (
                NOT c.is_active
                AND o.ordered_at >= c.updated_at
           )
           OR (
                o.campaign_id IS NOT NULL
                AND (
                    o.ordered_at < m.starts_at
                    OR o.ordered_at >= m.ends_at
                )
           )
        """,
        (config.as_of,),
    )

    # Order item counts and calculated tax must be correct
    check(
        "Order items and tax reconciliation",
        """
        SELECT COUNT(*)
        FROM (
            SELECT o.order_id
            FROM business.orders o
            LEFT JOIN business.order_items oi
                ON o.order_id = oi.order_id
            GROUP BY o.order_id, o.tax_amount
            HAVING COUNT(oi.order_item_id) NOT BETWEEN %s AND %s
                OR COUNT(oi.order_item_id)
                    <> COUNT(DISTINCT oi.product_id)
                OR o.tax_amount <> ROUND(
                    COALESCE(SUM(oi.line_total), 0) * 0.08,
                    2
                )
        ) invalid
        """,
        (
            config.min_items_per_order,
            config.max_items_per_order,
        ),
    )

    # Discounts must be valid at the time of purchase
    check(
        "Discount eligibility and calculation",
        """
        SELECT COUNT(*)
        FROM business.order_items oi
        JOIN business.orders o
            ON oi.order_id = o.order_id
        LEFT JOIN business.discounts d
            ON oi.discount_id = d.discount_id
        WHERE (
            oi.discount_id IS NULL
            AND oi.discount_amount <> 0
        )
        OR (
            oi.discount_id IS NOT NULL
            AND (
                o.ordered_at < d.starts_at
                OR o.ordered_at >= d.ends_at
                OR NOT d.is_active
                OR (
                    d.campaign_id IS NOT NULL
                    AND d.campaign_id IS DISTINCT FROM o.campaign_id
                )
                OR oi.discount_amount <> CASE
                    WHEN d.discount_type = 'percentage'
                        THEN ROUND(
                            oi.quantity * oi.unit_price
                            * d.discount_value / 100,
                            2
                        )
                    ELSE LEAST(
                        d.discount_value,
                        oi.quantity * oi.unit_price
                    )
                END
            )
        )
        """,
    )

    # Check historical order status transitions
    check(
        "Order lifecycle transitions",
        """
        WITH timeline AS (
            SELECT
                h.*,
                LAG(h.new_status) OVER (
                    PARTITION BY h.order_id
                    ORDER BY h.changed_at, h.history_id
                ) AS expected_previous
            FROM business.order_status_history h
        )
        SELECT COUNT(*)
        FROM timeline t
        JOIN business.orders o
            ON t.order_id = o.order_id
        WHERE t.previous_status IS DISTINCT FROM t.expected_previous
           OR t.changed_at >= %s
           OR (
                t.expected_previous IS NULL
                AND (
                    t.new_status <> 'pending'
                    OR t.changed_at <> o.ordered_at
                )
           )
           OR (
                t.expected_previous IS NOT NULL
                AND NOT (
                    (
                        t.expected_previous = 'pending'
                        AND t.new_status IN ('confirmed', 'cancelled')
                    )
                    OR (
                        t.expected_previous = 'confirmed'
                        AND t.new_status IN ('processing', 'cancelled')
                    )
                    OR (
                        t.expected_previous = 'processing'
                        AND t.new_status IN ('shipped', 'cancelled')
                    )
                    OR (
                        t.expected_previous = 'shipped'
                        AND t.new_status = 'delivered'
                    )
                )
           )
        """,
        (config.as_of,),
    )

    # Current order status must match the latest historical event
    check(
        "Current order status reconciliation",
        """
        WITH latest AS (
            SELECT DISTINCT ON (order_id)
                order_id,
                new_status,
                changed_at
            FROM business.order_status_history
            ORDER BY order_id, changed_at DESC, history_id DESC
        )
        SELECT COUNT(*)
        FROM business.orders o
        LEFT JOIN latest h
            ON o.order_id = h.order_id
        WHERE o.status IS DISTINCT FROM h.new_status
           OR o.status_changed_at IS DISTINCT FROM h.changed_at
        """,
    )

    # Successful payments must match confirmed order totals
    check(
        "Payment reconciliation",
        """
        WITH totals AS (
            SELECT
                order_id,
                SUM(line_total) AS subtotal
            FROM business.order_items
            GROUP BY order_id
        ),
        confirmations AS (
            SELECT DISTINCT order_id
            FROM business.order_status_history
            WHERE new_status = 'confirmed'
        ),
        collected AS (
            SELECT
                order_id,
                SUM(amount) AS total
            FROM business.payments
            WHERE status = 'succeeded'
            GROUP BY order_id
        )
        SELECT COUNT(*)
        FROM business.orders o
        JOIN totals t
            ON o.order_id = t.order_id
        LEFT JOIN confirmations h
            ON o.order_id = h.order_id
        LEFT JOIN collected p
            ON o.order_id = p.order_id
        WHERE COALESCE(p.total, 0) <> CASE
            WHEN h.order_id IS NOT NULL
            THEN t.subtotal + o.shipping_fee + o.tax_amount
            ELSE 0
        END
        """,
    )

    # Refunds must never exceed the original payment
    check(
        "Refund balance limits",
        """
        SELECT COUNT(*)
        FROM (
            SELECT p.payment_id
            FROM business.payments p
            JOIN business.refunds r
                ON p.payment_id = r.payment_id
            GROUP BY p.payment_id, p.amount
            HAVING SUM(r.amount)
                FILTER (
                    WHERE r.status IN ('pending', 'succeeded')
                ) > p.amount
        ) invalid
        """,
    )

    check(
        "Refund chronology and ownership",
        """
        SELECT COUNT(*)
        FROM business.refunds r
        JOIN business.payments p
            ON r.payment_id = p.payment_id
        LEFT JOIN business.order_items oi
            ON r.order_item_id = oi.order_item_id
        WHERE p.status <> 'succeeded'
           OR r.requested_at < p.processed_at
           OR r.requested_at >= %s
           OR r.processed_at >= %s
           OR (
                r.order_item_id IS NOT NULL
                AND oi.order_id IS DISTINCT FROM p.order_id
           )
        """,
        (config.as_of, config.as_of),
    )

    # Current stock must equal the sum of movement quantities
    check(
        "Inventory balance reconciliation",
        """
        SELECT COUNT(*)
        FROM business.inventory i
        LEFT JOIN (
            SELECT
                inventory_id,
                SUM(quantity_delta) AS stock
            FROM business.inventory_movements
            GROUP BY inventory_id
        ) m
            ON i.inventory_id = m.inventory_id
        WHERE i.quantity_on_hand <> COALESCE(m.stock, 0)
        """,
    )

    # Historical inventory must never become negative
    check(
        "Historical stock balances",
        """
        WITH balances AS (
            SELECT SUM(quantity_delta) OVER (
                PARTITION BY inventory_id
                ORDER BY occurred_at, movement_id
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) AS stock
            FROM business.inventory_movements
        )
        SELECT COUNT(*)
        FROM balances
        WHERE stock < 0
        """,
    )

    # Shipment timestamps must match order history
    check(
        "Shipment lifecycle consistency",
        """
        WITH lifecycle AS (
            SELECT
                order_id,
                MIN(changed_at) FILTER (
                    WHERE new_status = 'confirmed'
                ) AS confirmed_at,
                MIN(changed_at) FILTER (
                    WHERE new_status = 'shipped'
                ) AS shipped_at,
                MIN(changed_at) FILTER (
                    WHERE new_status = 'delivered'
                ) AS delivered_at
            FROM business.order_status_history
            GROUP BY order_id
        )
        SELECT COUNT(*)
        FROM lifecycle h
        LEFT JOIN business.shipments s
            ON h.order_id = s.order_id
        WHERE (
            (h.confirmed_at IS NOT NULL)
                <> (s.shipment_id IS NOT NULL)
        )
        OR (
            s.shipment_id IS NOT NULL
            AND (
                s.shipped_at IS DISTINCT FROM h.shipped_at
                OR s.delivered_at IS DISTINCT FROM h.delivered_at
            )
        )
        """,
    )

    # Delivered and shipped items must have stock deductions
    check(
        "Shipment and inventory consistency",
        """
        WITH sales AS (
            SELECT
                order_item_id,
                COUNT(*) AS movements,
                SUM(quantity_delta) AS quantity_delta,
                MIN(inventory_id) AS inventory_id,
                MIN(occurred_at) AS occurred_at
            FROM business.inventory_movements
            WHERE movement_type = 'sale'
            GROUP BY order_item_id
        )
        SELECT COUNT(*)
        FROM business.order_items oi
        LEFT JOIN business.shipments s
            ON oi.order_id = s.order_id
        LEFT JOIN sales m
            ON oi.order_item_id = m.order_item_id
        LEFT JOIN business.inventory i
            ON m.inventory_id = i.inventory_id
        WHERE (
            s.shipped_at IS NULL
            AND m.movements IS NOT NULL
        )
        OR (
            s.shipped_at IS NOT NULL
            AND (
                COALESCE(m.movements, 0) <> 1
                OR m.quantity_delta IS DISTINCT FROM -oi.quantity
                OR i.warehouse_id IS DISTINCT FROM s.warehouse_id
                OR i.product_id IS DISTINCT FROM oi.product_id
                OR m.occurred_at IS DISTINCT FROM s.shipped_at
            )
        )
        """,
    )

    # Reviews must occur after a successful delivery
    check(
        "Verified-purchase review eligibility",
        """
        SELECT COUNT(*)
        FROM business.product_reviews r
        JOIN business.order_items oi
            ON r.order_item_id = oi.order_item_id
        JOIN business.orders o
            ON oi.order_id = o.order_id
        LEFT JOIN business.shipments s
            ON o.order_id = s.order_id
        WHERE o.status <> 'delivered'
           OR s.delivered_at IS NULL
           OR r.created_at < s.delivered_at
           OR r.created_at >= %s
        """,
        (config.as_of,),
    )

    print("\nAll dataset validations passed.", flush=True)

    return actual_counts
