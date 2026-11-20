import sys
from unittest.mock import Mock

import pytest


def test_desktop_cli_launcher_forwards_arguments(monkeypatch):
    import cli_main
    runner = Mock(return_value=0)
    monkeypatch.setattr(cli_main, "cli_main", runner)
    monkeypatch.setattr(sys, "argv", ["main.py", "--text", "Read this", "--rate", "180"])
    assert cli_main.main() == 0
    runner.assert_called_once_with(["--text", "Read this", "--rate", "180"])


def test_cli_entry_point_accepts_argument_list(monkeypatch):
    from src.cli import TTSCommandLine, main
    runner = Mock(return_value=0)
    monkeypatch.setattr(TTSCommandLine, "run", runner)
    assert main(["--list-voices"]) == 0
    runner.assert_called_once_with(["--list-voices"])


def test_web_launcher_uses_configured_port_and_wsgi_server(monkeypatch):
    import run_webapp
    import waitress
    runner = Mock()
    monkeypatch.setattr(waitress, "serve", runner)
    monkeypatch.setenv("PORT", "8765")
    monkeypatch.setenv("HOST", "127.0.0.1")
    run_webapp.main()
    assert runner.call_args.kwargs == {"host": "127.0.0.1", "port": 8765, "threads": 8}


def test_web_launcher_explains_unsupported_python_version(monkeypatch):
    import run_webapp
    monkeypatch.setattr(sys, "version_info", (3, 9, 16))
    with pytest.raises(SystemExit, match="requires Python 3.11 or newer"):
        run_webapp.main()
