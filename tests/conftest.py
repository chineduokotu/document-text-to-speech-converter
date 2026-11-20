"""All regression tests use isolated storage and never call paid providers."""
import importlib
import os
import tempfile
from pathlib import Path

import pytest

TEST_DATA = Path(tempfile.mkdtemp(prefix="audiodoc-tests-"))
os.environ["TTS_DATA_DIR"] = str(TEST_DATA)
os.environ["TTS_CONFIG_DIR"] = str(TEST_DATA / "config")
for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ELEVENLABS_API_KEY"):
    os.environ[name] = ""


@pytest.fixture
def web(monkeypatch, tmp_path):
    module = importlib.import_module("web_app.app")
    from src.runtime_store import RuntimeStore
    monkeypatch.setattr(module, "store", RuntimeStore(tmp_path / "test.sqlite3"))
    monkeypatch.setattr(module, "AUDIO_DIR", tmp_path)
    module.app.config.update(TESTING=True, UPLOAD_FOLDER=tmp_path)
    # Exercise the full worker function deterministically, without thread races.
    monkeypatch.setattr(module.executor, "submit", lambda function: function())
    return module


@pytest.fixture
def client(web):
    return web.app.test_client()
