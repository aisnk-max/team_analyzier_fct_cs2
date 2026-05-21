from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    faceit_api_key: str = os.getenv("FACEIT_API_KEY", "")
    faceit_base_url: str = "https://open.faceit.com/data/v4"
    request_timeout_seconds: float = 15.0
    default_match_limit: int = 50
    demo_parser_command: str = os.getenv("DEMO_PARSER_COMMAND", "")


settings = Settings()
