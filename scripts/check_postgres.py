from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool


def main() -> None:
    settings = get_settings()

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        print("Connection pool initialized successfully")

        with pool.connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT current_database(), current_user;")
                result = cursor.fetchone()

                if result is None:
                    raise RuntimeError("Database query returned no result")

                print(f"Database: {result[0]}")
                print(f"User: {result[1]}")

                cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector';")
                extension = cursor.fetchone()

                if extension is None:
                    raise RuntimeError("pgvector extension is missing")

                print(f"pgvector version: {extension[0]}")

        print(f"Pool statistics: {pool.get_stats()}")

    print("Connection pool closed successfully")


if __name__ == "__main__":
    main()
