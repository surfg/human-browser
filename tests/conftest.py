import pytest


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    monkeypatch.setenv('HUMAN_BROWSER_HOME', str(tmp_path / 'app-data'))
    monkeypatch.delenv('HUMAN_BROWSER_CONFIG', raising=False)
    monkeypatch.delenv('HUMAN_BROWSER_CHROME', raising=False)
