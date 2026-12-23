"""Small, testable helpers for production security configuration."""

from ipaddress import ip_address
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured


TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}
DEVELOPMENT_HOSTS = {"localhost", "127.0.0.1", "::1"}
ENVIRONMENTS = {"development", "qa", "production"}


def resolve_environment(value):
    """Require an explicit local, QA, or production environment selection."""
    environment = (value or "").strip().lower()
    if environment not in ENVIRONMENTS:
        raise ImproperlyConfigured("DJANGO_ENV must be explicitly set to development, qa, or production.")
    return environment


def validate_qa_database_selection(database_name, qa_database_name, protected_database_name):
    if (
        not qa_database_name
        or not protected_database_name
        or database_name != qa_database_name
        or qa_database_name == protected_database_name
    ):
        raise ImproperlyConfigured("The QA environment must explicitly select its isolated QA database.")


def parse_bool(value, *, setting_name):
    """Parse an explicitly supplied boolean instead of silently guessing."""
    normalized = str(value).strip().lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    raise ImproperlyConfigured(f"{setting_name} must be set to true or false.")


def _is_development_host(host):
    candidate = host.lstrip(".").strip("[]").lower().rstrip(".")
    if candidate in DEVELOPMENT_HOSTS or candidate.endswith(".localhost"):
        return True
    try:
        return ip_address(candidate).is_loopback
    except ValueError:
        return False


def validate_production_configuration(
    *, raw_debug, secret_key, raw_allowed_hosts, env_file, qa_database_configured=False
):
    """Reject incomplete or local-only production settings without echoing secrets."""
    errors = []
    if raw_debug is None or str(raw_debug).strip().lower() not in FALSE_VALUES:
        errors.append("DJANGO_DEBUG must be explicitly set to false")

    key = (secret_key or "").strip()
    if (
        len(key) < 50
        or len(set(key)) < 5
        or key.lower().startswith(("replace-with-", "change-me", "changeme", "django-insecure-"))
    ):
        errors.append("DJANGO_SECRET_KEY must be an explicit strong key of at least 50 characters")

    if Path(env_file).name.casefold() == ".env.qa":
        errors.append("the disposable QA environment file cannot be used for production")
    if qa_database_configured:
        errors.append("QA database configuration cannot be present in production")

    hosts = [host.strip() for host in (raw_allowed_hosts or "").split(",") if host.strip()]
    if not hosts:
        errors.append("DJANGO_ALLOWED_HOSTS must be explicitly configured")
    for host in hosts:
        if (
            "*" in host
            or host.startswith(".")
            or "://" in host
            or "/" in host
            or any(char.isspace() for char in host)
        ):
            errors.append("DJANGO_ALLOWED_HOSTS must contain exact hostnames without wildcards or URLs")
            break
        if ":" in host:
            try:
                ip_address(host.strip("[]"))
            except ValueError:
                errors.append("DJANGO_ALLOWED_HOSTS must not contain ports or malformed hostnames")
                break
        if _is_development_host(host):
            errors.append("DJANGO_ALLOWED_HOSTS cannot contain localhost or loopback hosts in production")
            break

    if errors:
        raise ImproperlyConfigured("Invalid production configuration: " + "; ".join(errors) + ".")
