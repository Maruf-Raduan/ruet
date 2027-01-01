"""Settings, read from environment variables."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    city_url: str = "http://localhost:12027"
    city_key: SecretStr
    database_url: str = "postgresql+asyncpg://golden:golden@localhost:5433/golden_hour"
    frontend_dist: str = "../frontend/dist"
