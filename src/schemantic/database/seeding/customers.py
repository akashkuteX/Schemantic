import random
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from faker import Faker
from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.database.seeding.bulk import copy_rows
from schemantic.database.seeding.config import SeedConfig

LOCATIONS = [
    ("New York", "NY", "10001"),
    ("Syracuse", "NY", "13202"),
    ("Boston", "MA", "02108"),
    ("Chicago", "IL", "60601"),
    ("Los Angeles", "CA", "90012"),
    ("San Francisco", "CA", "94103"),
    ("Dallas", "TX", "75201"),
    ("Austin", "TX", "78701"),
    ("Seattle", "WA", "98101"),
    ("Miami", "FL", "33131"),
    ("Denver", "CO", "80202"),
    ("Atlanta", "GA", "30303"),
    ("Phoenix", "AZ", "85004"),
    ("Philadelphia", "PA", "19103"),
    ("Minneapolis", "MN", "55401"),
]

LOCATION_WEIGHTS = [
    15,
    2,
    5,
    10,
    12,
    6,
    8,
    5,
    6,
    5,
    5,
    5,
    5,
    7,
    4,
]

SEGMENT_WEIGHTS = {
    "Regular": 68,
    "Premium": 20,
    "VIP": 8,
    "Enterprise": 4,
}


def random_timestamp(
    rng: random.Random,
    start: datetime,
    end: datetime,
) -> datetime:
    """Generate a timestamp within a fixed date range."""

    seconds = int((end - start).total_seconds())

    if seconds <= 0:
        raise ValueError("Invalid timestamp range")

    return start + timedelta(seconds=rng.randrange(seconds))


def seed_customers(
    conn: Connection[TupleRow],
    config: SeedConfig,
) -> dict[str, int]:
    rng = random.Random(config.random_seed + 1)

    fake = Faker("en_US")
    fake.seed_instance(config.random_seed + 1)

    # Prevent duplicate generation
    existing = conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM business.customers
            UNION ALL
            SELECT 1 FROM business.addresses
        )
        """
    ).fetchone()

    if existing and existing[0]:
        raise RuntimeError("Customer tables already contain data")

    # Retrieve existing customer segments
    segment_ids = {
        str(name): int(segment_id)
        for segment_id, name in conn.execute(
            """
            SELECT segment_id, segment_name
            FROM business.customer_segments
            """
        )
    }

    if not SEGMENT_WEIGHTS.keys() <= segment_ids.keys():
        raise RuntimeError("Required customer segments are missing")

    segments = list(SEGMENT_WEIGHTS)
    weights = list(SEGMENT_WEIGHTS.values())

    # Generate customers
    def customer_rows() -> Iterable[Sequence[object]]:
        for i in range(1, config.customer_count + 1):
            segment = rng.choices(
                segments,
                weights=weights,
                k=1,
            )[0]

            # Established customers and new customer acquisitions
            if rng.random() < 0.65:
                created_at = random_timestamp(
                    rng,
                    config.start_at - timedelta(days=365),
                    config.start_at,
                )
            else:
                created_at = random_timestamp(
                    rng,
                    config.start_at,
                    config.as_of,
                )

            is_active = rng.random() < 0.93

            date_of_birth = config.start_at.date() - timedelta(days=rng.randint(18 * 366, 80 * 365))

            updated_at = (
                created_at if is_active else random_timestamp(rng, created_at, config.as_of)
            )

            yield (
                segment_ids[segment],
                fake.first_name(),
                fake.last_name(),
                f"customer-{i:06d}@example.com",
                fake.phone_number()[:25],
                date_of_birth,
                is_active,
                created_at,
                updated_at,
            )

    customer_count = copy_rows(
        conn,
        table="customers",
        columns=[
            "segment_id",
            "first_name",
            "last_name",
            "email",
            "phone",
            "date_of_birth",
            "is_active",
            "created_at",
            "updated_at",
        ],
        rows=customer_rows(),
    )

    # Retrieve customer identities before starting another COPY
    customers = conn.execute(
        """
        SELECT customer_id, created_at
        FROM business.customers
        ORDER BY customer_id
        """
    ).fetchall()

    # Generate addresses
    def address_rows() -> Iterable[Sequence[object]]:
        for customer_id, created_at in customers:
            if not isinstance(created_at, datetime):
                raise RuntimeError("Invalid customer creation timestamp")

            address_count = rng.choices(
                [1, 2, 3],
                weights=[60, 30, 10],
                k=1,
            )[0]

            primary_location = rng.choices(
                LOCATIONS,
                weights=LOCATION_WEIGHTS,
                k=1,
            )[0]

            for index in range(address_count):
                if index == 0 or rng.random() < 0.6:
                    city, state, postal_code = primary_location
                else:
                    city, state, postal_code = rng.choices(
                        LOCATIONS,
                        weights=LOCATION_WEIGHTS,
                        k=1,
                    )[0]

                address_created_at = (
                    created_at
                    if index == 0
                    else random_timestamp(
                        rng,
                        created_at,
                        config.as_of,
                    )
                )

                yield (
                    customer_id,
                    f"{fake.building_number()} {fake.street_name()}",
                    fake.secondary_address() if rng.random() < 0.25 else None,
                    city,
                    state,
                    postal_code,
                    "US",
                    index == 0,
                    address_created_at,
                    address_created_at,
                )

    address_count = copy_rows(
        conn,
        table="addresses",
        columns=[
            "customer_id",
            "address_line_1",
            "address_line_2",
            "city",
            "state",
            "postal_code",
            "country_code",
            "is_default_shipping",
            "created_at",
            "updated_at",
        ],
        rows=address_rows(),
    )

    # Verify that every customer has a default shipping address
    missing_defaults = conn.execute(
        """
        SELECT COUNT(*)
        FROM business.customers c
        WHERE NOT EXISTS (
            SELECT 1
            FROM business.addresses a
            WHERE a.customer_id = c.customer_id
              AND a.is_default_shipping = TRUE
        )
        """
    ).fetchone()

    if missing_defaults != (0,):
        raise RuntimeError("Customers without default shipping addresses")

    return {
        "customers": customer_count,
        "addresses": address_count,
    }
