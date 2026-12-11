"""Settings loaded from the `.env` file (see `.env.example`)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    credentials_path: Path
    token_path: Path
    since_date: str


def load_settings() -> Settings:
    load_dotenv()  # reads .env in the current folder, if it exists
    return Settings(
        credentials_path=Path(os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")),
        token_path=Path(os.getenv("GOOGLE_TOKEN_PATH", "token.json")),
        since_date=os.getenv("SINCE_DATE", "2026-09-01"),
    )
