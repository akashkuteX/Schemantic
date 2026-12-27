import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import accumulate

from psycopg import Connection, sql
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig

PURCHASE_WEIGHTS = {
    "Regular": 1,
    "Premium": 2,
    "VIP": 4,
    "Enterprise": 6,
}


@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    customer_id: int
    segment: str
    created_at: datetime
    inactive_at: datetime | None
    address_line_1: str
    address_line_2: str | None
    city: str
    state: str | None
    postal_code: str
    country_code: str


def seed_orders(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed + 3)

    existing = conn.execute("SELECT EXISTS (SELECT 1 FROM business.orders)").fetchone()

    if existing and existing[0]:
        raise RuntimeError("Orders already exist")

    # Retrieve customers and default shipping addresses
    customers = [
        CustomerSnapshot(*row)
        for row in conn.execute(
            """
            SELECT
                c.customer_id,
                s.segment_name,
                c.created_at,
                CASE
                    WHEN c.is_active THEN NULL
                    ELSE c.updated_at
                END AS inactive_at,
                a.address_line_1,
                a.address_line_2,
                a.city,
                a.state,
                a.postal_code,
                a.country_code
            FROM business.customers c
            JOIN business.customer_segments s
                ON c.segment_id = s.segment_id
            JOIN business.addresses a
                ON c.customer_id = a.customer_id
            WHERE a.is_default_shipping = TRUE
            ORDER BY c.customer_id
            """
        )
    ]

    if not customers:
        raise RuntimeError("No eligible customers found")

    # Precompute cumulative customer weights
    customer_weights = list(
        accumulate(PURCHASE_WEIGHTS[customer.segment] for customer in customers)
    )

    campaigns = conn.execute(
        """
        SELECT campaign_id, starts_at, ends_at
        FROM business.campaigns
        ORDER BY campaign_id
        """
    ).fetchall()

    total_seconds = int((config.as_of - config.start_at).total_seconds())

    if total_seconds <= 0:
        raise ValueError("Invalid order generation date range")

    day_count = (total_seconds + 86399) // 86400

    days = [config.start_at + timedelta(days=i) for i in range(day_count)]

    # Higher demand during holidays and weekends
    day_weights = []

    for day in days:
        weight = 2.2 if day.month in (11, 12) else 1.0

        if day.weekday() >= 5:
            weight *= 1.15

        day_weights.append(weight)

    cumulative_day_weights = list(accumulate(day_weights))

    def choose_customer(
        ordered_at: datetime,
    ) -> CustomerSnapshot:
        for _ in range(100):
            customer = rng.choices(
                customers,
                cum_weights=customer_weights,
                k=1,
            )[0]

            if customer.created_at <= ordered_at and (
                customer.inactive_at is None or ordered_at < customer.inactive_at
            ):
                return customer

        # Fallback for dates with fewer eligible customers
        eligible = [
            customer
            for customer in customers
            if customer.created_at <= ordered_at
            and (customer.inactive_at is None or ordered_at < customer.inactive_at)
        ]

        if not eligible:
            raise RuntimeError("No customers available on order date")

        return rng.choices(
            eligible,
            weights=[PURCHASE_WEIGHTS[customer.segment] for customer in eligible],
            k=1,
        )[0]

    def order_rows() -> Iterable[Sequence[object]]:
        for i in range(1, config.order_count + 1):
            day = rng.choices(
                days,
                cum_weights=cumulative_day_weights,
                k=1,
            )[0]

            available_seconds = min(
                86400,
                int((config.as_of - day).total_seconds()),
            )

            ordered_at = day + timedelta(seconds=rng.randrange(available_seconds))

            customer = choose_customer(ordered_at)

            eligible_campaigns = [
                int(campaign_id)
                for campaign_id, starts_at, ends_at in campaigns
                if starts_at <= ordered_at < ends_at
            ]

            campaign_id = (
                rng.choice(eligible_campaigns)
                if eligible_campaigns and rng.random() < 0.55
                else None
            )

            free_shipping_probability = 0.8 if customer.segment in ("VIP", "Enterprise") else 0.4

            shipping_fee = (
                Decimal("0.00")
                if rng.random() < free_shipping_probability
                else rng.choice(
                    [
                        Decimal("5.99"),
                        Decimal("8.99"),
                        Decimal("12.99"),
                    ]
                )
            )

            yield (
                customer.customer_id,
                f"ORD-{i:08d}",
                ordered_at,
                ordered_at,
                ordered_at,
                shipping_fee,
                customer.address_line_1,
                customer.address_line_2,
                customer.city,
                customer.state,
                customer.postal_code,
                customer.country_code,
                campaign_id,
            )

    order_count = copy_rows(
        conn,
        table="orders",
        columns=[
            "customer_id",
            "order_number",
            "ordered_at",
            "status_changed_at",
            "updated_at",
            "shipping_fee",
            "shipping_address_line_1",
            "shipping_address_line_2",
            "shipping_city",
            "shipping_state",
            "shipping_postal_code",
            "shipping_country_code",
            "campaign_id",
        ],
        rows=order_rows(),
    )

    history_count = seed_order_lifecycle(conn, config)

    return {
        "orders": order_count,
        "order_status_history": history_count,
    }


def seed_order_lifecycle(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> int:
    rng = random.Random(config.random_seed + 4)

    # Temporary staging table for planned status transitions
    conn.execute(
        """
        CREATE TEMP TABLE seed_order_lifecycle (
            order_id BIGINT PRIMARY KEY,
            confirmed_at TIMESTAMPTZ,
            processing_at TIMESTAMPTZ,
            shipped_at TIMESTAMPTZ,
            delivered_at TIMESTAMPTZ,
            cancelled_at TIMESTAMPTZ
        ) ON COMMIT DROP
        """
    )

    batch_size = 10_000
    last_id = 0

    def lifecycle_rows(
        orders: list[TupleRow],
    ) -> Iterable[Sequence[object]]:
        for order_id, ordered_at in orders:
            if not isinstance(ordered_at, datetime):
                raise RuntimeError("Invalid order timestamp")

            confirmed_at = ordered_at + timedelta(minutes=rng.randint(5, 120))

            processing_at = confirmed_at + timedelta(hours=rng.randint(1, 24))

            shipped_at = processing_at + timedelta(hours=rng.randint(4, 48))

            delivered_at = shipped_at + timedelta(
                days=rng.randint(1, 7),
                hours=rng.randint(0, 23),
            )

            events = [
                ("confirmed", confirmed_at),
                ("processing", processing_at),
                ("shipped", shipped_at),
                ("delivered", delivered_at),
            ]

            # Approximately 6% of orders are scheduled for cancellation
            if rng.random() < 0.06:
                stage = rng.choices(
                    [0, 1, 2],
                    weights=[50, 35, 15],
                    k=1,
                )[0]

                previous_time = ordered_at if stage == 0 else events[stage - 1][1]

                next_time = events[stage][1]

                gap_seconds = int((next_time - previous_time).total_seconds())

                cancelled_at = previous_time + timedelta(seconds=rng.randint(1, gap_seconds - 1))

                events = events[:stage] + [("cancelled", cancelled_at)]

            # Exclude events occurring after the dataset cutoff
            completed_events = {
                status: timestamp for status, timestamp in events if timestamp < config.as_of
            }

            yield (
                order_id,
                completed_events.get("confirmed"),
                completed_events.get("processing"),
                completed_events.get("shipped"),
                completed_events.get("delivered"),
                completed_events.get("cancelled"),
            )

    # Process orders in batches using keyset pagination
    while True:
        orders = conn.execute(
            """
            SELECT order_id, ordered_at
            FROM business.orders
            WHERE order_id > %s
            ORDER BY order_id
            LIMIT %s
            """,
            (last_id, batch_size),
        ).fetchall()

        if not orders:
            break

        copy_rows(
            conn,
            table="seed_order_lifecycle",
            columns=[
                "order_id",
                "confirmed_at",
                "processing_at",
                "shipped_at",
                "delivered_at",
                "cancelled_at",
            ],
            rows=lifecycle_rows(orders),
            schema="pg_temp",
        )

        last_id = int(orders[-1][0])

    # Apply transitions in chronological lifecycle order
    statuses = [
        "confirmed",
        "processing",
        "shipped",
        "delivered",
        "cancelled",
    ]

    for status in statuses:
        timestamp_column = sql.Identifier(f"{status}_at")

        query = sql.SQL(
            """
            UPDATE business.orders o
            SET
                status = {}::business.order_status,
                status_changed_at = l.{}
            FROM pg_temp.seed_order_lifecycle l
            WHERE o.order_id = l.order_id
              AND l.{} IS NOT NULL
            """
        ).format(
            sql.Literal(status),
            timestamp_column,
            timestamp_column,
        )

        conn.execute(query)

    # Existing triggers automatically create order history
    result = conn.execute("SELECT COUNT(*) FROM business.order_status_history").fetchone()

    if result is None:
        raise RuntimeError("Unable to count order history")

    return int(result[0])
