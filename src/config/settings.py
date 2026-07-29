import os
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy import URL


load_dotenv()


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg2",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


def load_settings() -> Settings:
    return Settings(
        db_host=os.getenv("DB_HOST", "localhost"),
        db_port=_get_int_environment_value("DB_PORT", 5432),
        db_name=_get_required_environment_value("DB_NAME"),
        db_user=_get_required_environment_value("DB_USER"),
        db_password=_get_required_environment_value("DB_PASSWORD"),
    )


def _get_int_environment_value(name: str, default: int) -> int:
    value = os.getenv(name)

    if value is None or value.strip() == "":
        return default

    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer. Current value: {value}") from exc


def _get_required_environment_value(name: str) -> str:
    value = os.getenv(name)

    if not value:
        raise RuntimeError(f"{name} environment variable is required.")

    return value


settings = load_settings()
