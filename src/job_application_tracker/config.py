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
    llm_provider: str
    llm_model: str
    llm_base_url: str
    llm_api_key: str
    my_email: str  # your own address: your replies are told apart from companies'


def load_settings() -> Settings:
    load_dotenv()  # reads .env in the current folder, if it exists
    return Settings(
        credentials_path=Path(os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")),
        token_path=Path(os.getenv("GOOGLE_TOKEN_PATH", "token.json")),
        since_date=os.getenv("SINCE_DATE", "2026-09-01"),
        llm_provider=os.getenv("LLM_PROVIDER", "anthropic"),
        llm_model=os.getenv("LLM_MODEL", ""),  # empty = the provider's default (see llm.py)
        llm_base_url=os.getenv("LLM_BASE_URL", ""),
        llm_api_key=os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY", ""),
        my_email=os.getenv("MY_EMAIL", "").strip().lower(),
    )
