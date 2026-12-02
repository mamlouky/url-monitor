"""Load and validate the operator-owned JSON configuration."""

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class Settings:
    urls: tuple[str, ...]
    interval_seconds: float = 60.0
    timeout_seconds: float = 5.0
    max_concurrency: int = 5
    database_path: Path = Path("data/checks.sqlite3")

    def __post_init__(self) -> None:
        if not isinstance(self.urls, (tuple, list)) or not self.urls:
            raise ValueError("urls must be a non-empty list of HTTP(S) URLs")
        for url in self.urls:
            if not isinstance(url, str) or not url or any(c.isspace() for c in url):
                raise ValueError("Each URL must be a non-empty string without whitespace")
            try:
                parsed = urlsplit(url)
                _ = parsed.port  # Reject invalid or out-of-range ports.
                normalized = httpx.URL(url)
                if (
                    parsed.scheme not in {"http", "https"}
                    or not parsed.hostname
                    or not normalized.host
                    or parsed.username is not None
                    or parsed.password is not None
                    or "#" in url
                ):
                    raise ValueError("Expected an HTTP(S) URL without credentials or fragments")
            except (ValueError, httpx.InvalidURL) as exc:
                raise ValueError(f"Invalid configured URL: {url!r}") from exc
        if len(set(self.urls)) != len(self.urls):
            raise ValueError("Duplicate URLs are not allowed")
        object.__setattr__(self, "urls", tuple(self.urls))
        for name in ("interval_seconds", "timeout_seconds"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"{name} must be a finite positive number")
        if type(self.max_concurrency) is not int or self.max_concurrency < 1:
            raise ValueError("max_concurrency must be a positive integer")
        if not isinstance(self.database_path, (str, Path)) or str(self.database_path) in {"", ":memory:"}:
            raise ValueError("database_path must be a non-empty filesystem path")
        object.__setattr__(self, "database_path", Path(self.database_path))


def load_settings(path: str | Path | None = None) -> Settings:
    """MONITOR_CONFIG selects the file; paths are relative to the working directory."""
    config_path = Path(path if path is not None else os.getenv("MONITOR_CONFIG", "config.json"))
    with config_path.open(encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError("Configuration must be a JSON object")
    if "urls" not in data:
        raise ValueError("Configuration must contain urls")
    try:
        return Settings(**data)
    except TypeError as exc:
        raise ValueError(f"Invalid configuration fields: {exc}") from exc
