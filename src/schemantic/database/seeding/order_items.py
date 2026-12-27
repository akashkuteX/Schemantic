import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import accumulate

from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig


@dataclass(frozen=True, slots=True)
class ProductSnapshot:
    product_id: int
    unit_price: Decimal
    unit_cost: Decimal


@dataclass(frozen=True, slots=True)
class DiscountSnapshot:
    discount_id: int
    campaign_id: int | None
    discount_type: str
    discount_value: Decimal
    starts_at: datetime
    ends_at: datetime


def seed_order_items(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed + 5)

    existing = conn.execute("SELECT EXISTS (SELECT 1 FROM business.order_items)").fetchone()

    if existing and existing[0]:
        raise RuntimeError("Order items already exist")

    # Retrieve the active product catalog
    products = [
        ProductSnapshot(*row)
        for row in conn.execute(
            """
            SELECT product_id, unit_price, unit_cost
            FROM business.products
            WHERE is_active = TRUE
            ORDER BY product_id
            """
        )
    ]

    if not products:
        raise RuntimeError("No active products found")

    if not (1 <= config.min_items_per_order <= config.max_items_per_order <= len(products)):
        raise ValueError("Invalid order item configuration")

    # Randomly assign popularity to 20% of the catalog
    rng.shuffle(products)

    popular_count = max(1, len(products) // 5)

    product_weights = [8 if index < popular_count else 1 for index in range(len(products))]

    cumulative_product_weights = list(accumulate(product_weights))

    # Retrieve available promotional discounts
    discounts = [
        DiscountSnapshot(*row)
        for row in conn.execute(
            """
            SELECT
                discount_id,
                campaign_id,
                discount_type,
                discount_value,
                starts_at,
                ends_at
            FROM business.discounts
            WHERE is_active = TRUE
            ORDER BY discount_id
            """
        )
    ]

    discounts_by_campaign: dict[int | None, list[DiscountSnapshot]] = {}

    for discount in discounts:
        discounts_by_campaign.setdefault(discount.campaign_id, []).append(discount)

    batch_size = 10_000
    last_id = 0
    total_items = 0
    total_orders = 0

    def item_rows(
        orders: list[TupleRow],
    ) -> Iterable[Sequence[object]]:
        for order_id, ordered_at, campaign_id, segment in orders:
            item_count = rng.randint(
                config.min_items_per_order,
                config.max_items_per_order,
            )

            selected_products: set[int] = set()

            # Independent promotions are available to all orders
            eligible_discounts = list(discounts_by_campaign.get(None, []))

            # Include promotions associated with the order's campaign
            if campaign_id is not None:
                eligible_discounts.extend(discounts_by_campaign.get(int(campaign_id), []))

            # Check that each promotion was valid on the order date
            eligible_discounts = [
                discount
                for discount in eligible_discounts
                if discount.starts_at <= ordered_at < discount.ends_at
            ]

            for _ in range(item_count):
                # Select distinct products within each order
                while True:
                    product = rng.choices(
                        products,
                        cum_weights=cumulative_product_weights,
                        k=1,
                    )[0]

                    if product.product_id not in selected_products:
                        selected_products.add(product.product_id)
                        break

                # Enterprise customers generally purchase more units
                if segment == "Enterprise":
                    quantity = rng.randint(2, 10)
                else:
                    quantity = rng.choices(
                        [1, 2, 3, 4, 5],
                        weights=[65, 20, 10, 4, 1],
                        k=1,
                    )[0]

                gross_amount = quantity * product.unit_price

                discount_id: int | None = None
                discount_amount = Decimal("0.00")

                discount_probability = 0.65 if campaign_id is not None else 0.25

                if eligible_discounts and rng.random() < discount_probability:
                    discount = rng.choice(eligible_discounts)

                    if discount.discount_type == "percentage":
                        discount_amount = (
                            gross_amount * discount.discount_value / Decimal("100")
                        ).quantize(
                            Decimal("0.01"),
                            rounding=ROUND_HALF_UP,
                        )

                    else:
                        discount_amount = min(
                            discount.discount_value,
                            gross_amount,
                        )

                    if discount_amount > 0:
                        discount_id = discount.discount_id

                yield (
                    order_id,
                    product.product_id,
                    quantity,
                    product.unit_price,
                    product.unit_cost,
                    discount_amount,
                    discount_id,
                )

    # Process orders using keyset pagination
    while True:
        orders = conn.execute(
            """
            SELECT
                o.order_id,
                o.ordered_at,
                o.campaign_id,
                s.segment_name
            FROM business.orders o
            JOIN business.customers c
                ON o.customer_id = c.customer_id
            JOIN business.customer_segments s
                ON c.segment_id = s.segment_id
            WHERE o.order_id > %s
            ORDER BY o.order_id
            LIMIT %s
            """,
            (last_id, batch_size),
        ).fetchall()

        if not orders:
            break

        inserted = copy_rows(
            conn,
            table="order_items",
            columns=[
                "order_id",
                "product_id",
                "quantity",
                "unit_price",
                "unit_cost",
                "discount_amount",
                "discount_id",
            ],
            rows=item_rows(orders),
        )

        total_items += inserted
        total_orders += len(orders)
        last_id = int(orders[-1][0])

    # Calculate synthetic sales tax at 8% of merchandise value
    updated_orders = conn.execute(
        """
        UPDATE business.orders o
        SET tax_amount = ROUND(t.subtotal * 0.08, 2)
        FROM (
            SELECT
                order_id,
                SUM(line_total) AS subtotal
            FROM business.order_items
            GROUP BY order_id
        ) t
        WHERE o.order_id = t.order_id
        """
    ).rowcount

    if updated_orders != total_orders:
        raise RuntimeError("Some orders do not have associated order items")

    return {
        "order_items": total_items,
    }
