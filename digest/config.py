"""Настройки из переменных окружения (в GitHub Actions — секреты и переменные репозитория)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name, "").strip()
    return value or default


@dataclass
class Settings:
    # Модель и поиск
    model: str = "claude-sonnet-5-5"
    search_tool: str = "web_search_20250305"
    max_searches: int = 25
    max_tokens: int = 32000

    # Выпуск
    timezone: str = "Europe/Moscow"
    window_hours: int = 26          # окно новостей, с небольшим запасом на сутки
    start_number: int = 1           # номер первого выпуска
    site_title: str = "AI дайджест"
    site_url: str = ""              # https://user.github.io/repo/ — для ссылок в RSS и Telegram

    # Медиа
    fetch_media: bool = True
    check_images: bool = True       # проверять, что картинка реально открывается

    # Telegram (необязательно)
    telegram_token: str = ""
    telegram_chat_id: str = ""

    # SOC-дайджест
    soc_title: str = "SOC-дайджест"
    soc_start_number: int = 1

    # Пути
    data_dir: Path = field(default_factory=lambda: ROOT / "data" / "issues")
    soc_data_dir: Path = field(default_factory=lambda: ROOT / "data" / "soc")
    site_dir: Path = field(default_factory=lambda: ROOT / "site")
    prompt_path: Path = field(default_factory=lambda: ROOT / "prompts" / "editor.md")

    def channel_dir(self, channel: str) -> Path:
        return self.soc_data_dir if channel == "soc" else self.data_dir


def load_settings() -> Settings:
    s = Settings()
    s.model = _env("DIGEST_MODEL", s.model)
    s.search_tool = _env("DIGEST_SEARCH_TOOL", s.search_tool)
    s.max_searches = int(_env("DIGEST_MAX_SEARCHES", str(s.max_searches)))
    s.max_tokens = int(_env("DIGEST_MAX_TOKENS", str(s.max_tokens)))
    s.timezone = _env("DIGEST_TZ", s.timezone)
    s.window_hours = int(_env("DIGEST_WINDOW_HOURS", str(s.window_hours)))
    s.start_number = int(_env("DIGEST_START_NUMBER", str(s.start_number)))
    s.site_title = _env("DIGEST_TITLE", s.site_title)
    s.site_url = _env("DIGEST_SITE_URL", s.site_url)
    if s.site_url and not s.site_url.endswith("/"):
        s.site_url += "/"
    s.fetch_media = _env("DIGEST_FETCH_MEDIA", "1") != "0"
    s.check_images = _env("DIGEST_CHECK_IMAGES", "1") != "0"
    s.telegram_token = _env("TELEGRAM_BOT_TOKEN")
    s.telegram_chat_id = _env("TELEGRAM_CHAT_ID")
    s.soc_title = _env("DIGEST_SOC_TITLE", s.soc_title)
    s.soc_start_number = int(_env("DIGEST_SOC_START_NUMBER", str(s.soc_start_number)))
    if _env("DIGEST_DATA_DIR"):
        s.data_dir = Path(_env("DIGEST_DATA_DIR"))
    if _env("DIGEST_SOC_DATA_DIR"):
        s.soc_data_dir = Path(_env("DIGEST_SOC_DATA_DIR"))
    if _env("DIGEST_SITE_DIR"):
        s.site_dir = Path(_env("DIGEST_SITE_DIR"))
    return s
