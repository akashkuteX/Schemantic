import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig

REVIEW_TEMPLATES = {
    1: [
        ("Very disappointing", "The product did not meet my expectations."),
        ("Poor quality", "I experienced several issues with this purchase."),
        ("Would not recommend", "I was dissatisfied with the overall quality."),
    ],
    2: [
        ("Below expectations", "The product needs significant improvement."),
        ("Not worth the price", "I expected better quality for the price."),
        ("Could be better", "The experience was disappointing overall."),
    ],
    3: [
        ("Average product", "The product is acceptable but nothing special."),
        ("It's okay", "It meets my basic requirements."),
        ("Mixed experience", "Some aspects were good, others could improve."),
    ],
    4: [
        ("Good purchase", "The product works well and meets my expectations."),
        ("Satisfied", "Good quality and reasonable value for money."),
        ("Would recommend", "Overall, I am happy with this purchase."),
    ],
    5: [
        ("Excellent product", "The quality exceeded my expectations."),
        ("Highly recommended", "Very satisfied with the overall experience."),
        ("Great value", "Excellent quality and a worthwhile purchase."),
        ("Love it", "The product performed exactly as I hoped."),
    ],
}


@dataclass(frozen=True, slots=True)
class ReviewCandidate:
    order_item_id: int
    delivered_at: datetime
    promised_delivery_at: datetime
    refunded_at: datetime | None


def seed_reviews(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed + 10)

    existing = conn.execute("SELECT EXISTS (SELECT 1 FROM business.product_reviews)").fetchone()

    if existing and existing[0]:
        raise RuntimeError("Product reviews already exist")

    # Select a reproducible sample of delivered order items
    candidates = [
        ReviewCandidate(*row)
        for row in conn.execute(
            """
            WITH sampled_items AS (
                SELECT
                    oi.order_item_id,
                    s.delivered_at,
                    s.promised_delivery_at
                FROM business.order_items oi
                JOIN business.orders o
                    ON oi.order_id = o.order_id
                JOIN business.products p
                    ON oi.product_id = p.product_id
                JOIN business.shipments s
                    ON o.order_id = s.order_id
                WHERE o.status = 'delivered'
                  AND s.status = 'delivered'
                  AND s.delivered_at < %s - INTERVAL '1 hour'
                ORDER BY MD5(
                    o.order_number || ':' || p.sku || ':' || %s
                ),
                o.order_number,
                p.sku
                LIMIT %s
            )
            SELECT
                i.order_item_id,
                i.delivered_at,
                i.promised_delivery_at,
                r.refunded_at
            FROM sampled_items i
            LEFT JOIN LATERAL (
                SELECT MIN(processed_at) AS refunded_at
                FROM business.refunds
                WHERE order_item_id = i.order_item_id
                  AND status = 'succeeded'
                  AND reason IN (
                      'product_return',
                      'damaged_product'
                  )
            ) r ON TRUE
            ORDER BY i.order_item_id
            """,
            (
                config.as_of,
                str(config.random_seed + 10),
                config.review_count,
            ),
        )
    ]

    if len(candidates) != config.review_count:
        raise RuntimeError(
            f"Expected {config.review_count} review candidates, found {len(candidates)}"
        )

    def review_rows() -> Iterable[Sequence[object]]:
        for candidate in candidates:
            # Generate review timestamps after delivery
            max_seconds = min(
                30 * 86400,
                int((config.as_of - candidate.delivered_at).total_seconds()) - 1,
            )

            created_at = candidate.delivered_at + timedelta(seconds=rng.randint(3600, max_seconds))

            late_delivery = candidate.delivered_at > candidate.promised_delivery_at

            product_refunded = (
                candidate.refunded_at is not None and candidate.refunded_at <= created_at
            )

            # Refunds and delivery delays influence satisfaction
            if product_refunded:
                weights = [40, 30, 15, 10, 5]

            elif late_delivery:
                weights = [8, 12, 20, 30, 30]

            else:
                weights = [3, 4, 10, 28, 55]

            rating = rng.choices(
                [1, 2, 3, 4, 5],
                weights=weights,
                k=1,
            )[0]

            review_title, review_text = rng.choice(REVIEW_TEMPLATES[rating])

            if late_delivery:
                review_text += " Delivery took longer than expected."

            if product_refunded:
                review_text += " I received a refund for this purchase."

            is_published = rng.random() < 0.98

            yield (
                candidate.order_item_id,
                rating,
                review_title,
                review_text,
                is_published,
                created_at,
                created_at,
            )

    review_count = copy_rows(
        conn,
        table="product_reviews",
        columns=[
            "order_item_id",
            "rating",
            "review_title",
            "review_text",
            "is_published",
            "created_at",
            "updated_at",
        ],
        rows=review_rows(),
    )

    return {
        "product_reviews": review_count,
    }
