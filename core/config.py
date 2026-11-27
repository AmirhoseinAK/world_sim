"""Load settings from config.yaml + .env"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    temperature: float = 0.8
    max_tokens: int = 2000
    timeout: int = 60


@dataclass
class SearchConfig:
    enabled: bool = False
    provider: str = "duckduckgo"
    max_results: int = 4
    region: str = "wt-wt"


@dataclass
class GameConfig:
    language: str = "en"
    save_dir: str = "saves"
    max_history: int = 20


@dataclass
class AppConfig:
    llm: LLMConfig
    search: SearchConfig
    game: GameConfig


def _resolve_api_key(raw: dict) -> str:
    env_name = raw.get("api_key_env", "AVALAI_API_KEY")
    key = os.getenv(env_name, "").strip()
    if not key:
        raise ValueError(
            f"API key not found. Set env var '{env_name}' in your .env file."
        )
    return key


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    cfg_path = PROJECT_ROOT / path
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config file not found: {cfg_path}")

    with open(cfg_path, encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f) or {}

    llm_raw = raw.get("llm", {})
    search_raw = raw.get("web_search", {})
    game_raw = raw.get("game", {})

    return AppConfig(
        llm=LLMConfig(
            base_url=llm_raw.get("base_url", "https://api.avalai.ir/v1"),
            api_key=_resolve_api_key(llm_raw),
            model=llm_raw.get("model", "gpt-5.4-mini"),
            temperature=llm_raw.get("temperature", 0.8),
            max_tokens=llm_raw.get("max_tokens", 2000),
            timeout=llm_raw.get("timeout", 60),
        ),
        search=SearchConfig(
            enabled=search_raw.get("enabled", False),
            provider=search_raw.get("provider", "duckduckgo"),
            max_results=search_raw.get("max_results", 4),
            region=search_raw.get("region", "wt-wt"),
        ),
        game=GameConfig(
            language=game_raw.get("language", "en"),
            save_dir=game_raw.get("save_dir", "saves"),
            max_history=game_raw.get("max_history", 20),
        ),
    )