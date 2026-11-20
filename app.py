"""WSGI entry point, also compatible with python app.py."""
from web_app.app import app

if __name__ == "__main__":
    from run_webapp import main
    main()
