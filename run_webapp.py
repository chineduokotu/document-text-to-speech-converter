"""Run AudioDoc with a production WSGI server on Windows or Linux."""
import os
import sys


def main():
    if sys.version_info < (3, 11):
        raise SystemExit(
            "AudioDoc requires Python 3.11 or newer. "
            "For Docker deployments, rebuild the latest commit with FROM python:3.11-slim."
        )
    from waitress import serve
    from web_app.app import app
    port = int(os.environ.get("PORT", "5000"))
    print(f"AudioDoc Studio: http://localhost:{port}")
    serve(app, host=os.environ.get("HOST", "0.0.0.0"), port=port, threads=8)


if __name__ == "__main__":
    main()
