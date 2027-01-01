"""The first accounts, read from environment variables. An empty value creates nothing."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class PortalSettings(BaseSettings):
    admin_email: str = ""
    admin_password: SecretStr = SecretStr("")
    bcb_officer_email: str = ""
    bcb_officer_password: SecretStr = SecretStr("")
    neon_officer_email: str = ""
    neon_officer_password: SecretStr = SecretStr("")
