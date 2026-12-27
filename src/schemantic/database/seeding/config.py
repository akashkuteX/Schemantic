from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True)
class SeedConfig:
    random_seed: int = 42

    customer_count: int = 50_000
    product_count: int = 10_000
    order_count: int = 250_000

    warehouse_count: int = 12
    brand_count: int = 100
    supplier_count: int = 120

    campaign_count: int = 24
    discount_count: int = 60
    review_count: int = 100_000

    min_items_per_order: int = 1
    max_items_per_order: int = 5

    start_at: datetime = datetime(2025, 1, 1, tzinfo=UTC)
    as_of: datetime = datetime(2026, 12, 26, tzinfo=UTC)

    @classmethod
    def smoke(cls) -> "SeedConfig":
        return cls(
            customer_count=100,
            product_count=100,
            order_count=500,
            warehouse_count=3,
            brand_count=8,
            supplier_count=10,
            campaign_count=4,
            discount_count=10,
            review_count=100,
        )
