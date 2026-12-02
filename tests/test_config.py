import json

import pytest

from monitor.config import Settings, load_settings


def test_load_config_from_environment(tmp_path, monkeypatch):
    config = tmp_path / "settings.json"
    config.write_text(json.dumps({"urls": ["https://example.com"], "interval_seconds": 12}), encoding="utf-8")
    monkeypatch.setenv("MONITOR_CONFIG", str(config))
    settings = load_settings()
    assert settings.urls == ("https://example.com",)
    assert settings.interval_seconds == 12
    assert settings.timeout_seconds == 5


@pytest.mark.parametrize("overrides", [
    {"urls": []}, {"urls": ["ftp://example.com"]}, {"urls": ["http://"]},
    {"urls": ["https://example.com", "https://example.com"]},
    {"urls": ["https://user:password@example.com"]}, {"urls": ["https://example.com:99999"]},
    {"interval_seconds": 0}, {"timeout_seconds": float("nan")},
    {"max_concurrency": True}, {"database_path": ":memory:"},
])
def test_reject_invalid_settings(overrides):
    values = {"urls": ("https://example.com",), **overrides}
    with pytest.raises(ValueError):
        Settings(**values)
