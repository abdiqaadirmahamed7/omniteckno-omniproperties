"""Create a private local environment file for the disposable auth QA database."""

import secrets
import subprocess
from pathlib import Path

from dotenv import dotenv_values
from accounts.qa_security import protect_private_file


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / ".env"
TARGET = ROOT / ".env.qa"
QA_DATABASE = "omniteckno_auth_qa_1221"


def main():
    if not SOURCE.is_file():
        raise SystemExit("Expected the existing local .env file; no QA file was written.")
    if TARGET.exists():
        raise SystemExit(".env.qa already exists; refusing to overwrite its private values.")
    current = dotenv_values(SOURCE)
    required = ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT")
    missing = [key for key in required if not current.get(key)]
    if missing:
        raise SystemExit("The local .env is missing required database settings; no QA file was written.")
    if current["DB_NAME"] == QA_DATABASE:
        raise SystemExit("The current database name matches the QA target; refusing to continue.")

    values = {
        "DJANGO_DEBUG": "True",
        "DJANGO_ENV": "qa",
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
        "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1",
        "DB_NAME": QA_DATABASE,
        "DB_USER": current["DB_USER"],
        "DB_PASSWORD": current["DB_PASSWORD"],
        "DB_HOST": current["DB_HOST"],
        "DB_PORT": current["DB_PORT"],
        "CORS_ALLOWED_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173",
        "CSRF_TRUSTED_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173",
        "LOGIN_RATE_LIMIT": "5/minute",
        "AUTH_COOKIE_SECURE": "False",
        "AUTH_COOKIE_SAMESITE": "Lax",
        "QA_DATABASE_NAME": QA_DATABASE,
        "QA_PROTECTED_DATABASE_NAME": current["DB_NAME"],
    }
    TARGET.write_text("\n".join(f"{key}={value}" for key, value in values.items()) + "\n", encoding="utf-8")
    try:
        protect_private_file(TARGET)
    except (OSError, subprocess.CalledProcessError) as exc:
        TARGET.unlink(missing_ok=True)
        raise SystemExit("Could not securely protect .env.qa; the newly created file was removed.") from exc
    print("Created ignored .env.qa for the separate authorization QA database; values were not displayed.")


if __name__ == "__main__":
    main()
