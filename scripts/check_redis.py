from schemantic.cache.client import create_redis_client
from schemantic.core.config import get_settings


def main() -> None:
    settings = get_settings()

    with create_redis_client(settings) as client:
        if not client.ping():
            raise RuntimeError("Redis connection failed")

        print("Redis connected successfully")

        key = "schemantic:test:connection"
        value = "Hello from Schemantic"

        try:
            client.set(key, value, ex=settings.redis_default_ttl)

            print("Cache entry created")

            cached_value = client.get(key)

            if cached_value != value:
                raise RuntimeError("Cached value mismatch")

            print(f"Cached value: {cached_value}")
            print(f"TTL: {client.ttl(key)} seconds")

        finally:
            client.delete(key)

        if client.exists(key):
            raise RuntimeError("Cache entry deletion failed")

        print("Cache entry deleted successfully")

    print("Redis client closed successfully")


if __name__ == "__main__":
    main()
