import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from faker import Faker
from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig


@dataclass(frozen=True)
class CategorySpec:
    product_types: tuple[str, ...]
    price_range: tuple[int, int]


# Price ranges are expressed in cents
CATALOG = {
    "Electronics": {
        "Computers": CategorySpec(("Laptop", "Desktop", "Monitor"), (10000, 250000)),
        "Mobile Phones": CategorySpec(("Smartphone", "Tablet"), (10000, 150000)),
        "Accessories": CategorySpec(("Keyboard", "Mouse", "Headphones", "Charger"), (500, 30000)),
    },
    "Clothing": {
        "Men": CategorySpec(("Shirt", "Jeans", "Jacket"), (1500, 15000)),
        "Women": CategorySpec(("Dress", "Blouse", "Sweater"), (1500, 15000)),
        "Footwear": CategorySpec(("Sneakers", "Boots", "Sandals"), (2000, 20000)),
    },
    "Home and Kitchen": {
        "Appliances": CategorySpec(("Blender", "Toaster", "Coffee Maker"), (2000, 50000)),
        "Furniture": CategorySpec(("Chair", "Desk", "Bookshelf"), (5000, 100000)),
        "Kitchenware": CategorySpec(("Cookware Set", "Cutting Board", "Knife Set"), (1000, 20000)),
    },
    "Sports and Outdoors": {
        "Fitness": CategorySpec(("Dumbbell Set", "Yoga Mat", "Resistance Band"), (1000, 30000)),
        "Outdoor Equipment": CategorySpec(("Tent", "Sleeping Bag", "Backpack"), (2000, 50000)),
        "Team Sports": CategorySpec(("Basketball", "Football", "Volleyball"), (1000, 10000)),
    },
    "Beauty and Personal Care": {
        "Skincare": CategorySpec(("Moisturizer", "Cleanser", "Sunscreen"), (500, 10000)),
        "Haircare": CategorySpec(("Shampoo", "Conditioner", "Hair Dryer"), (500, 20000)),
        "Fragrance": CategorySpec(("Perfume", "Cologne", "Body Mist"), (1500, 25000)),
    },
}


def seed_catalog(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed)

    fake = Faker("en_US")
    fake.seed_instance(config.random_seed)

    # Prevent accidental duplicate catalog generation
    existing = conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM business.categories
            UNION ALL
            SELECT 1 FROM business.brands
            UNION ALL
            SELECT 1 FROM business.suppliers
            UNION ALL
            SELECT 1 FROM business.products
        )
        """
    ).fetchone()

    if existing and existing[0]:
        raise RuntimeError("Catalog already contains data")

    # Root categories
    root_count = copy_rows(
        conn,
        table="categories",
        columns=[
            "category_name",
            "created_at",
            "updated_at",
        ],
        rows=((name, config.start_at, config.start_at) for name in CATALOG),
    )

    root_ids = {
        str(name): int(category_id)
        for category_id, name in conn.execute(
            """
            SELECT category_id, category_name
            FROM business.categories
            WHERE parent_category_id IS NULL
            """
        )
    }

    # Child categories
    child_count = copy_rows(
        conn,
        table="categories",
        columns=[
            "parent_category_id",
            "category_name",
            "created_at",
            "updated_at",
        ],
        rows=(
            (
                root_ids[parent],
                child,
                config.start_at,
                config.start_at,
            )
            for parent, children in CATALOG.items()
            for child in children
        ),
    )

    # Retrieve generated category IDs
    category_ids = {
        (str(parent), str(child)): int(category_id)
        for category_id, parent, child in conn.execute(
            """
            SELECT c.category_id,
                   p.category_name,
                   c.category_name
            FROM business.categories c
            JOIN business.categories p
                ON c.parent_category_id = p.category_id
            """
        )
    }

    # Brands
    brand_count = copy_rows(
        conn,
        table="brands",
        columns=[
            "brand_name",
            "website",
            "created_at",
            "updated_at",
        ],
        rows=(
            (
                str(fake.unique.company()),
                f"https://brand-{i:03d}.example",
                config.start_at,
                config.start_at,
            )
            for i in range(1, config.brand_count + 1)
        ),
    )

    brands = [
        (int(brand_id), str(name))
        for brand_id, name in conn.execute(
            """
            SELECT brand_id, brand_name
            FROM business.brands
            ORDER BY brand_id
            """
        )
    ]

    # Suppliers
    countries = ["US", "CA", "MX", "CN", "DE", "IN", "JP", "KR"]

    supplier_count = copy_rows(
        conn,
        table="suppliers",
        columns=[
            "supplier_name",
            "contact_email",
            "phone",
            "country_code",
            "created_at",
            "updated_at",
        ],
        rows=(
            (
                f"{fake.unique.company()} Supply",
                f"contact@supplier-{i:03d}.example",
                fake.phone_number()[:25],
                rng.choice(countries),
                config.start_at,
                config.start_at,
            )
            for i in range(1, config.supplier_count + 1)
        ),
    )

    supplier_ids = [
        int(row[0])
        for row in conn.execute(
            """
            SELECT supplier_id
            FROM business.suppliers
            ORDER BY supplier_id
            """
        )
    ]

    # Assign brands to product families
    roots = list(CATALOG)

    if len(brands) < len(roots):
        raise ValueError("At least one brand per root category is required")

    brands_by_root = {root: brands[index :: len(roots)] for index, root in enumerate(roots)}

    # Generate products lazily
    def product_rows() -> Iterable[Sequence[object]]:
        for i in range(1, config.product_count + 1):
            parent = rng.choice(roots)
            child = rng.choice(list(CATALOG[parent]))
            spec = CATALOG[parent][child]

            brand_id, brand_name = rng.choice(brands_by_root[parent])

            price_cents = rng.randint(*spec.price_range)
            cost_cents = price_cents * rng.randint(45, 80) // 100

            product_type = rng.choice(spec.product_types)

            yield (
                category_ids[(parent, child)],
                brand_id,
                rng.choice(supplier_ids),
                f"SKU-{i:06d}",
                f"{brand_name} {product_type} {i:05d}",
                Decimal(price_cents) / 100,
                Decimal(cost_cents) / 100,
                config.start_at,
                config.start_at,
            )

    product_count = copy_rows(
        conn,
        table="products",
        columns=[
            "category_id",
            "brand_id",
            "supplier_id",
            "sku",
            "product_name",
            "unit_price",
            "unit_cost",
            "created_at",
            "updated_at",
        ],
        rows=product_rows(),
    )

    return {
        "categories": root_count + child_count,
        "brands": brand_count,
        "suppliers": supplier_count,
        "products": product_count,
    }
