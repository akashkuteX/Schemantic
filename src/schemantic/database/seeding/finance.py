import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig

PAYMENT_METHODS = [
    "credit_card",
    "debit_card",
    "paypal",
    "bank_transfer",
    "gift_card",
]

PAYMENT_WEIGHTS = [45, 25, 20, 7, 3]


@dataclass(frozen=True, slots=True)
class PaymentOrder:
    order_id: int
    order_number: str
    ordered_at: datetime
    status: str
    confirmed_at: datetime | None
    cancelled_at: datetime | None
    total_amount: Decimal


@dataclass(frozen=True, slots=True)
class RefundPayment:
    payment_id: int
    order_id: int
    amount: Decimal
    order_number: str
    order_status: str
    status_changed_at: datetime


def seed_finance(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    existing = conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM business.payments
            UNION ALL
            SELECT 1 FROM business.refunds
        )
        """
    ).fetchone()

    if existing and existing[0]:
        raise RuntimeError("Finance tables already contain data")

    payment_count = seed_payments(conn, config)
    refund_count = seed_refunds(conn, config)

    return {
        "payments": payment_count,
        "refunds": refund_count,
    }


def seed_payments(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> int:
    rng = random.Random(config.random_seed + 6)

    batch_size = 10_000
    last_id = 0
    total_payments = 0

    def payment_method() -> str:
        return rng.choices(
            PAYMENT_METHODS,
            weights=PAYMENT_WEIGHTS,
            k=1,
        )[0]

    def payment_rows(
        orders: list[PaymentOrder],
    ) -> Iterable[Sequence[object]]:
        for order in orders:
            # Free orders do not require payment transactions
            if order.total_amount <= 0:
                continue

            reference = f"PAY-{order.order_number}"

            # Orders without a confirmation event
            if order.confirmed_at is None:
                if order.status == "cancelled":
                    if order.cancelled_at is None:
                        raise RuntimeError("Cancelled order has no cancellation timestamp")

                    yield (
                        order.order_id,
                        payment_method(),
                        order.total_amount,
                        "failed",
                        f"{reference}-01",
                        order.ordered_at,
                        order.cancelled_at,
                        order.cancelled_at,
                    )

                else:
                    yield (
                        order.order_id,
                        payment_method(),
                        order.total_amount,
                        "pending",
                        f"{reference}-01",
                        order.ordered_at,
                        None,
                        order.ordered_at,
                    )

                continue

            # Generate failed attempts before successful payment
            failed_attempts = rng.choices(
                [0, 1, 2],
                weights=[88, 10, 2],
                k=1,
            )[0]

            for attempt in range(failed_attempts):
                attempted_at = order.ordered_at + timedelta(minutes=attempt * 2)

                processed_at = attempted_at + timedelta(minutes=1)

                yield (
                    order.order_id,
                    payment_method(),
                    order.total_amount,
                    "failed",
                    f"{reference}-{attempt + 1:02d}",
                    attempted_at,
                    processed_at,
                    processed_at,
                )

            # Successful payment at order confirmation
            attempted_at = order.ordered_at + timedelta(minutes=failed_attempts * 2)

            yield (
                order.order_id,
                payment_method(),
                order.total_amount,
                "succeeded",
                f"{reference}-{failed_attempts + 1:02d}",
                attempted_at,
                order.confirmed_at,
                order.confirmed_at,
            )

    while True:
        orders = [
            PaymentOrder(*row)
            for row in conn.execute(
                """
                WITH order_batch AS (
                    SELECT
                        order_id,
                        order_number,
                        ordered_at,
                        status,
                        shipping_fee,
                        tax_amount
                    FROM business.orders
                    WHERE order_id > %s
                    ORDER BY order_id
                    LIMIT %s
                )
                SELECT
                    o.order_id,
                    o.order_number,
                    o.ordered_at,
                    o.status::TEXT,
                    h.confirmed_at,
                    h.cancelled_at,
                    t.subtotal + o.shipping_fee + o.tax_amount
                        AS total_amount
                FROM order_batch o
                CROSS JOIN LATERAL (
                    SELECT COALESCE(SUM(line_total), 0)
                        AS subtotal
                    FROM business.order_items
                    WHERE order_id = o.order_id
                ) t
                CROSS JOIN LATERAL (
                    SELECT
                        MIN(changed_at) FILTER (
                            WHERE new_status = 'confirmed'
                        ) AS confirmed_at,
                        MIN(changed_at) FILTER (
                            WHERE new_status = 'cancelled'
                        ) AS cancelled_at
                    FROM business.order_status_history
                    WHERE order_id = o.order_id
                ) h
                ORDER BY o.order_id
                """,
                (last_id, batch_size),
            )
        ]

        if not orders:
            break

        total_payments += copy_rows(
            conn,
            table="payments",
            columns=[
                "order_id",
                "payment_method",
                "amount",
                "status",
                "provider_reference",
                "attempted_at",
                "processed_at",
                "updated_at",
            ],
            rows=payment_rows(orders),
        )

        last_id = orders[-1].order_id

    return total_payments


def seed_refunds(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> int:
    rng = random.Random(config.random_seed + 7)

    batch_size = 10_000
    last_id = 0
    total_refunds = 0

    def build_refund(
        payment: RefundPayment,
        order_item_id: int | None,
        amount: Decimal,
        reason: str,
        requested_at: datetime,
        reference: str,
        allow_failure: bool = True,
    ) -> tuple[object, ...] | None:
        if requested_at >= config.as_of:
            return None

        if amount <= 0:
            return None

        completed_at = requested_at + timedelta(hours=rng.randint(1, 72))

        processed_at: datetime | None

        if completed_at >= config.as_of:
            status = "pending"
            processed_at = None
        else:
            status = "failed" if allow_failure and rng.random() < 0.03 else "succeeded"
            processed_at = completed_at

        return (
            payment.payment_id,
            order_item_id,
            amount,
            reason,
            status,
            reference,
            requested_at,
            processed_at,
            processed_at or requested_at,
        )

    while True:
        payments = [
            RefundPayment(*row)
            for row in conn.execute(
                """
                SELECT
                    p.payment_id,
                    p.order_id,
                    p.amount,
                    o.order_number,
                    o.status::TEXT,
                    o.status_changed_at
                FROM business.payments p
                JOIN business.orders o
                    ON p.order_id = o.order_id
                WHERE p.payment_id > %s
                  AND p.status = 'succeeded'
                ORDER BY p.payment_id
                LIMIT %s
                """,
                (last_id, batch_size),
            )
        ]

        if not payments:
            break

        # Select payments eligible for refund generation
        selected = [
            payment
            for payment in payments
            if payment.order_status == "cancelled"
            or (payment.order_status == "delivered" and rng.random() < 0.05)
        ]

        delivered_order_ids = [
            payment.order_id for payment in selected if payment.order_status == "delivered"
        ]

        items_by_order: dict[int, list[tuple[int, Decimal]]] = {}

        if delivered_order_ids:
            for order_id, item_id, line_total in conn.execute(
                """
                SELECT order_id, order_item_id, line_total
                FROM business.order_items
                WHERE order_id = ANY(%s)
                  AND line_total > 0
                ORDER BY order_id, order_item_id
                """,
                (delivered_order_ids,),
            ):
                items_by_order.setdefault(int(order_id), []).append((int(item_id), line_total))

        def refund_rows(
            selected_payments: list[RefundPayment],
            items_by_order: dict[int, list[tuple[int, Decimal]]],
        ) -> Iterable[Sequence[object]]:
            for payment in selected_payments:
                reference = f"REF-{payment.order_number}"

                # Full refund for cancelled orders
                if payment.order_status == "cancelled":
                    row = build_refund(
                        payment=payment,
                        order_item_id=None,
                        amount=payment.amount,
                        reason="order_cancellation",
                        requested_at=payment.status_changed_at,
                        reference=f"{reference}-01",
                        allow_failure=False,
                    )

                    if row is not None:
                        yield row

                    continue

                # Item-level refunds for delivered orders
                items = items_by_order.get(payment.order_id, [])

                if not items:
                    continue

                refund_items = min(
                    len(items),
                    2 if rng.random() < 0.15 else 1,
                )

                chosen_items = rng.sample(items, refund_items)

                for index, (item_id, line_total) in enumerate(
                    chosen_items,
                    start=1,
                ):
                    reason = rng.choices(
                        [
                            "product_return",
                            "damaged_product",
                            "price_adjustment",
                        ],
                        weights=[60, 25, 15],
                        k=1,
                    )[0]

                    if reason == "product_return":
                        amount = line_total
                    else:
                        fraction = Decimal(rng.choice([10, 20, 25, 50])) / 100

                        amount = (line_total * fraction).quantize(
                            Decimal("0.01"),
                            rounding=ROUND_HALF_UP,
                        )

                    requested_at = payment.status_changed_at + timedelta(
                        days=rng.randint(1, 30),
                        hours=rng.randint(0, 23),
                    )

                    row = build_refund(
                        payment=payment,
                        order_item_id=item_id,
                        amount=min(amount, payment.amount),
                        reason=reason,
                        requested_at=requested_at,
                        reference=f"{reference}-{index:02d}",
                    )

                    if row is not None:
                        yield row

        total_refunds += copy_rows(
            conn,
            table="refunds",
            columns=[
                "payment_id",
                "order_item_id",
                "amount",
                "reason",
                "status",
                "provider_reference",
                "requested_at",
                "processed_at",
                "updated_at",
            ],
            rows=refund_rows(selected, items_by_order),
        )

        last_id = payments[-1].payment_id

    return total_refunds
