"""Backward-compatible launcher for the documented desktop and CLI commands."""
from cli_main import main

if __name__ == "__main__":
    raise SystemExit(main())
