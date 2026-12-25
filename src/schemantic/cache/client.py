from redis import Redis

from schemantic.core.config import Settings


def create_redis_client(settings: Settings) -> Redis:
    """Create a Redis client with connection pooling."""

    return Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        password=settings.redis_password.get_secret_value(),
        max_connections=settings.redis_max_connections,
        socket_timeout=settings.redis_socket_timeout,
        socket_connect_timeout=settings.redis_connect_timeout,
        decode_responses=True,
        health_check_interval=30,
    )
