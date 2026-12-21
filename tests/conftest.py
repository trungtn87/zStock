import pytest


@pytest.fixture(autouse=True)
def moi_truong(tmp_path, monkeypatch):
    monkeypatch.setenv("ZSTOCK_HOME", str(tmp_path))
    monkeypatch.setenv("ZSTOCK_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("ZSTOCK_PROVIDER", "fake")
    monkeypatch.setenv("PATH", str(tmp_path))  # không có zdesk
    monkeypatch.delenv("ZSTOCK_DISCORD_WEBHOOK", raising=False)
    from zstock import data
    data.get_provider.cache_clear()
