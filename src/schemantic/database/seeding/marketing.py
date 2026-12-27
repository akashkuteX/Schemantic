import random
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from decimal import Decimal

from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig

CAMPAIGN_THEMES = {
    1: "New Year Sale",
    2: "Valentine's Sale",
    3: "Spring Kickoff",
    4: "Spring Savings",
    5: "Mother's Day Sale",
    6: "Summer Kickoff",
    7: "Summer Sale",
    8: "Back to School",
    9: "Fall Savings",
    10: "Halloween Sale",
    11: "Black Friday",
    12: "Holiday Sale",
}


CHANNELS = [
    "email",
    "paid_search",
    "social_media",
    "affiliate",
    "display",
    "organic",
]

CHANNEL_WEIGHTS = [25, 25, 25, 10, 10, 5]


def seed_marketing(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed + 2)

    existing = conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM business.campaigns
            UNION ALL
            SELECT 1 FROM business.discounts
        )
        """
    ).fetchone()

    if existing and existing[0]:
        raise RuntimeError("Marketing tables already contain data")

    total_seconds = int((config.as_of - config.start_at).total_seconds())

    if not 0 < config.campaign_count <= total_seconds:
        raise ValueError("Invalid campaign count or date range")

    # Generate marketing campaigns
    def campaign_rows() -> Iterable[Sequence[object]]:
        for i in range(config.campaign_count):
            offset = total_seconds * i // config.campaign_count
            next_offset = total_seconds * (i + 1) // config.campaign_count

            starts_at = config.start_at + timedelta(seconds=offset)

            duration = min(
                next_offset - offset,
                rng.randint(14, 28) * 86400,
            )

            ends_at = starts_at + timedelta(seconds=duration)

            theme = CAMPAIGN_THEMES[starts_at.month]

            channel = rng.choices(
                CHANNELS,
                weights=CHANNEL_WEIGHTS,
                k=1,
            )[0]

            # Higher campaign budgets during the holiday season
            multiplier = 2 if starts_at.month in (11, 12) else 1

            if channel == "organic":
                budget_cents = 0
                spend_cents = 0
            else:
                budget_cents = rng.randint(100_000, 2_500_000) * multiplier

                spend_cents = budget_cents * rng.randint(70, 115) // 100

            yield (
                f"CAMPAIGN-{i + 1:04d}",
                f"{theme} {starts_at.year}",
                channel,
                Decimal(budget_cents) / 100,
                Decimal(spend_cents) / 100,
                starts_at,
                ends_at,
                starts_at - timedelta(days=14),
                ends_at,
            )

    campaign_count = copy_rows(
        conn,
        table="campaigns",
        columns=[
            "campaign_code",
            "campaign_name",
            "channel",
            "budget",
            "actual_spend",
            "starts_at",
            "ends_at",
            "created_at",
            "updated_at",
        ],
        rows=campaign_rows(),
    )

    campaigns: list[tuple[int, str, datetime, datetime]] = [
        (
            int(campaign_id),
            str(name),
            starts_at,
            ends_at,
        )
        for campaign_id, name, starts_at, ends_at in conn.execute(
            """
            SELECT campaign_id,
                   campaign_name,
                   starts_at,
                   ends_at
            FROM business.campaigns
            ORDER BY campaign_id
            """
        )
    ]

    # Generate promotional discounts
    def discount_rows() -> Iterable[Sequence[object]]:
        for i in range(config.discount_count):
            campaign_id: int | None

            # Ensure each campaign receives a promotional discount
            if i < len(campaigns):
                (
                    campaign_id,
                    campaign_name,
                    starts_at,
                    ends_at,
                ) = campaigns[i]

            elif rng.random() < 0.8:
                (
                    campaign_id,
                    campaign_name,
                    starts_at,
                    ends_at,
                ) = rng.choice(campaigns)

            else:
                # Independent promotion
                campaign_id = None
                campaign_name = "Special Offer"

                starts_at = config.start_at + timedelta(seconds=rng.randrange(total_seconds))

                ends_at = min(
                    starts_at + timedelta(days=rng.randint(7, 30)),
                    config.as_of,
                )

            if rng.random() < 0.75:
                discount_type = "percentage"
                discount_value = Decimal(rng.choice([5, 10, 15, 20, 25, 30]))
                label = f"{discount_value}% Off"

            else:
                discount_type = "fixed_amount"
                discount_value = Decimal(rng.choice([5, 10, 15, 25, 50]))
                label = f"${discount_value} Off"

            created_at = starts_at - timedelta(days=7)

            yield (
                campaign_id,
                f"PROMO-{i + 1:04d}",
                f"{campaign_name} - {label}",
                discount_type,
                discount_value,
                starts_at,
                ends_at,
                True,
                created_at,
                created_at,
            )

    discount_count = copy_rows(
        conn,
        table="discounts",
        columns=[
            "campaign_id",
            "discount_code",
            "discount_name",
            "discount_type",
            "discount_value",
            "starts_at",
            "ends_at",
            "is_active",
            "created_at",
            "updated_at",
        ],
        rows=discount_rows(),
    )

    return {
        "campaigns": campaign_count,
        "discounts": discount_count,
    }
