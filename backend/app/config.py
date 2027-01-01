"""Settings, read from environment variables."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    city_url: str = "http://localhost:12027"
    city_key: SecretStr
    database_url: str = "postgresql+asyncpg://golden:golden@localhost:5433/golden_hour"
    frontend_dist: str = "../frontend/dist"

    anthropic_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    # Small: reading messages and writing replies. Strong: scans, rules, unclear judgements.
    anthropic_small_model: str = "claude-haiku-5-5"
    anthropic_strong_model: str = "claude-sonnet-5-6"
    openai_small_model: str = "gpt-6-luna"
    openai_strong_model: str = "gpt-6.2-sol"
