import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig

CARRIER_WEIGHTS = {
    "UPS": 36,
    "FEDEX": 32,
    "USPS": 22,
    "DHL": 10,
}

ON_TIME_PROBABILITIES = {
    "UPS": 0.94,
    "FEDEX": 0.92,
    "USPS": 0.86,
    "DHL": 0.90,
}

SHIPPING_COST_RANGES = {
    "standard": (350, 1200),
    "express": (800, 2200),
    "overnight": (2000, 4500),
}

SHIPPING_DURATION = {
    "standard": 7,
    "express": 4,
    "overnight": 2,
}


@dataclass(frozen=True, slots=True)
class ShipmentOrder:
    order_id: int
    order_number: str
    order_status: str
    status_changed_at: datetime
    warehouse_id: int
    confirmed_at: datetime | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    cancelled_at: datetime | None


def seed_shipments(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed + 9)

    existing = conn.execute("SELECT EXISTS (SELECT 1 FROM business.shipments)").fetchone()

    if existing and existing[0]:
        raise RuntimeError("Shipments already exist")

    carriers = {
        str(code): int(carrier_id)
        for carrier_id, code in conn.execute(
            """
            SELECT carrier_id, carrier_code
            FROM business.carriers
            WHERE is_active = TRUE
            """
        )
    }

    if not CARRIER_WEIGHTS.keys() <= carriers.keys():
        raise RuntimeError("Required carriers are missing")

    carrier_codes = list(CARRIER_WEIGHTS)
    carrier_weights = list(CARRIER_WEIGHTS.values())

    batch_size = 10_000
    last_id = 0
    total_shipments = 0

    def shipment_rows(
        orders: list[ShipmentOrder],
    ) -> Iterable[Sequence[object]]:
        for order in orders:
            # Orders must be confirmed before shipment creation
            if order.confirmed_at is None:
                continue

            created_at = order.confirmed_at

            carrier_code = rng.choices(
                carrier_codes,
                weights=carrier_weights,
                k=1,
            )[0]

            carrier_id = carriers[carrier_code]

            # Select shipping method based on synthetic transit duration
            if order.delivered_at is not None and order.shipped_at is not None:
                transit_duration = order.delivered_at - order.shipped_at

                if transit_duration <= timedelta(days=2):
                    method_weights = [30, 40, 30]
                elif transit_duration <= timedelta(days=4):
                    method_weights = [60, 38, 2]
                else:
                    method_weights = [95, 5, 0]

            else:
                method_weights = [75, 20, 5]

            shipping_method = rng.choices(
                ["standard", "express", "overnight"],
                weights=method_weights,
                k=1,
            )[0]

            promised_delivery_at = created_at + timedelta(days=SHIPPING_DURATION[shipping_method])

            tracking_number: str | None = None
            shipping_cost = Decimal("0.00")

            shipped_at = order.shipped_at
            delivered_at = order.delivered_at

            updated_at = order.status_changed_at

            if order.order_status == "cancelled":
                status = "cancelled"

            elif shipped_at is None:
                status = "pending"

            else:
                tracking_number = f"TRK-{carrier_code}-{order.order_number}"

                minimum, maximum = SHIPPING_COST_RANGES[shipping_method]

                shipping_cost = Decimal(rng.randint(minimum, maximum)) / 100

                if delivered_at is not None:
                    status = "delivered"

                    # Generate controlled delivery performance scenarios
                    if rng.random() < ON_TIME_PROBABILITIES[carrier_code]:
                        promised_delivery_at = delivered_at + timedelta(hours=rng.randint(2, 36))

                    else:
                        promised_delivery_at = max(
                            shipped_at + timedelta(hours=1),
                            delivered_at - timedelta(hours=rng.randint(2, 36)),
                        )

                    updated_at = delivered_at

                else:
                    time_in_transit = config.as_of - shipped_at

                    if time_in_transit < timedelta(hours=12):
                        status = "shipped"

                    elif promised_delivery_at < config.as_of and rng.random() < 0.08:
                        status = "delivery_failed"

                    else:
                        status = "in_transit"

                    updated_at = min(
                        config.as_of - timedelta(seconds=1),
                        shipped_at + timedelta(hours=12),
                    )

            yield (
                order.order_id,
                order.warehouse_id,
                carrier_id,
                f"SHP-{order.order_number}",
                tracking_number,
                shipping_method,
                status,
                shipping_cost,
                promised_delivery_at,
                shipped_at,
                delivered_at,
                created_at,
                updated_at,
            )

    while True:
        orders = [
            ShipmentOrder(*row)
            for row in conn.execute(
                """
                SELECT
                    o.order_id,
                    o.order_number,
                    o.status::TEXT,
                    o.status_changed_at,
                    ow.warehouse_id,
                    l.confirmed_at,
                    l.shipped_at,
                    l.delivered_at,
                    l.cancelled_at
                FROM business.orders o
                JOIN pg_temp.seed_order_warehouse ow
                    ON o.order_id = ow.order_id
                JOIN pg_temp.seed_order_lifecycle l
                    ON o.order_id = l.order_id
                WHERE o.order_id > %s
                ORDER BY o.order_id
                LIMIT %s
                """,
                (last_id, batch_size),
            )
        ]

        if not orders:
            break

        total_shipments += copy_rows(
            conn,
            table="shipments",
            columns=[
                "order_id",
                "warehouse_id",
                "carrier_id",
                "shipment_number",
                "tracking_number",
                "shipping_method",
                "status",
                "shipping_cost",
                "promised_delivery_at",
                "shipped_at",
                "delivered_at",
                "created_at",
                "updated_at",
            ],
            rows=shipment_rows(orders),
        )

        last_id = orders[-1].order_id

    # Verify shipment count against confirmed orders
    expected = conn.execute(
        """
        SELECT COUNT(*)
        FROM pg_temp.seed_order_lifecycle
        WHERE confirmed_at IS NOT NULL
        """
    ).fetchone()

    if expected != (total_shipments,):
        raise RuntimeError("Shipment count validation failed")

    return {
        "shipments": total_shipments,
    }
