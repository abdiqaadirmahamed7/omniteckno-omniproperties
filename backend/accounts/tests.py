from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from rest_framework.test import APIClient
from rest_framework import status
from rest_framework_simplejwt.tokens import AccessToken
from config.security import (
    parse_bool,
    resolve_environment,
    validate_production_configuration,
    validate_qa_database_selection,
)


class ProductionSecurityConfigurationTests(SimpleTestCase):
    valid_configuration = {
        "raw_debug": "False",
        "secret_key": "Abcdefghijk0123456789" * 3,
        "raw_allowed_hosts": "omniteckno.example,api.omniteckno.example",
        "env_file": "production.env",
    }

    def test_accepts_explicit_production_configuration(self):
        validate_production_configuration(**self.valid_configuration)

    def test_requires_explicit_debug_false(self):
        for value in (None, "True", "sometimes"):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                validate_production_configuration(**{**self.valid_configuration, "raw_debug": value})

    def test_rejects_missing_or_short_secret_key(self):
        for value in (None, "short", "replace-with-a-real-key-" + "x" * 40, "s" * 64):
            with self.subTest(value="unset" if value is None else "configured"), self.assertRaises(ImproperlyConfigured):
                validate_production_configuration(**{**self.valid_configuration, "secret_key": value})

    def test_rejects_missing_wildcard_and_development_hosts(self):
        for value in (None, "", "*", ".omniteckno.example", "localhost,omniteckno.example", "127.0.0.1", "localhost:8000"):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                validate_production_configuration(**{**self.valid_configuration, "raw_allowed_hosts": value})

    def test_rejects_disposable_qa_environment_file(self):
        with self.assertRaises(ImproperlyConfigured):
            validate_production_configuration(**{**self.valid_configuration, "env_file": ".env.qa"})

    def test_rejects_qa_database_markers_in_production(self):
        with self.assertRaises(ImproperlyConfigured):
            validate_production_configuration(
                **{**self.valid_configuration, "qa_database_configured": True}
            )

    def test_boolean_environment_values_are_strict(self):
        self.assertTrue(parse_bool("yes", setting_name="SAMPLE"))
        self.assertFalse(parse_bool("OFF", setting_name="SAMPLE"))
        with self.assertRaises(ImproperlyConfigured):
            parse_bool("typo", setting_name="SAMPLE")

    def test_environment_must_be_explicit_and_recognized(self):
        self.assertEqual(resolve_environment("development"), "development")
        self.assertEqual(resolve_environment("QA"), "qa")
        for value in (None, "", "staging"):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                resolve_environment(value)

    def test_qa_database_must_be_explicitly_isolated(self):
        validate_qa_database_selection("qa_db", "qa_db", "dev_db")
        for names in (
            ("dev_db", "qa_db", "dev_db"),
            ("qa_db", "qa_db", "qa_db"),
            ("qa_db", "qa_db", None),
            ("qa_db", None, "dev_db"),
        ):
            with self.subTest(names=names), self.assertRaises(ImproperlyConfigured):
                validate_qa_database_selection(*names)


class AuthenticationLifecycleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(
            username="auth-owner",
            email="auth-owner@example.test",
            password="Correct-Horse-42!",
        )
        self.user.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.client = APIClient(enforce_csrf_checks=True)
        self.csrf_token = self.client.get("/api/v1/auth/csrf/").cookies["csrftoken"].value
        self.csrf_headers = {"HTTP_X_CSRFTOKEN": self.csrf_token}

    def login(self):
        response = self.client.post(
            "/api/v1/auth/login/",
            {"username": "auth-owner", "password": "Correct-Horse-42!"},
            format="json",
            **self.csrf_headers,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response

    def test_csrf_bootstrap_sets_cookie_used_by_login(self):
        client = APIClient(enforce_csrf_checks=True)
        bootstrap = client.get("/api/v1/auth/csrf/")
        self.assertEqual(bootstrap.status_code, status.HTTP_200_OK)
        self.assertIn("csrftoken", bootstrap.cookies)
        csrf = bootstrap.cookies["csrftoken"].value
        response = client.post(
            "/api/v1/auth/login/",
            {"username": "auth-owner", "password": "Correct-Horse-42!"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("omni_refresh", response.cookies)

    def test_valid_login_sets_http_only_refresh_cookie_and_returns_access_only(self):
        response = self.login()
        self.assertIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        cookie = response.cookies["omni_refresh"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["path"], "/api/v1/auth/")
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_invalid_and_inactive_credentials_are_rejected_without_account_disclosure(self):
        invalid = self.client.post(
            "/api/v1/auth/login/",
            {"username": "auth-owner", "password": "wrong"}, format="json", **self.csrf_headers,
        )
        self.assertEqual(invalid.status_code, status.HTTP_401_UNAUTHORIZED)
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        inactive = self.client.post(
            "/api/v1/auth/login/",
            {"username": "auth-owner", "password": "Correct-Horse-42!"}, format="json", **self.csrf_headers,
        )
        self.assertEqual(inactive.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(invalid.data, inactive.data)

    def test_csrf_is_required_for_login_refresh_and_logout(self):
        missing_login_token = APIClient(enforce_csrf_checks=True).post(
            "/api/v1/auth/login/",
            {"username": "auth-owner", "password": "Correct-Horse-42!"}, format="json",
        )
        self.assertEqual(missing_login_token.status_code, status.HTTP_403_FORBIDDEN)

        self.login()
        self.assertEqual(self.client.post("/api/v1/auth/refresh/", {}, format="json").status_code,
                         status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post("/api/v1/auth/logout/", {}, format="json").status_code,
                         status.HTTP_403_FORBIDDEN)

    def test_current_user_and_anonymous_access(self):
        anonymous = self.client.get("/api/v1/auth/me/")
        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)
        login = self.login()
        profile = self.client.get(
            "/api/v1/auth/me/", HTTP_AUTHORIZATION=f"Bearer {login.data['access']}"
        )
        self.assertEqual(profile.status_code, status.HTTP_200_OK)
        self.assertEqual(profile.data["username"], "auth-owner")
        self.assertIn("Owner", profile.data["roles"])

    def test_expired_access_token_can_refresh_and_rotates_refresh_cookie(self):
        login = self.login()
        expired = AccessToken.for_user(self.user)
        expired.set_exp(from_time=timezone.now() - timedelta(minutes=2), lifetime=timedelta(seconds=1))
        denied = self.client.get("/api/v1/auth/me/", HTTP_AUTHORIZATION=f"Bearer {expired}")
        self.assertEqual(denied.status_code, status.HTTP_401_UNAUTHORIZED)

        old_refresh = self.client.cookies["omni_refresh"].value
        refreshed = self.client.post("/api/v1/auth/refresh/", {}, format="json", **self.csrf_headers)
        self.assertEqual(refreshed.status_code, status.HTTP_200_OK)
        self.assertIn("access", refreshed.data)
        self.assertNotIn("refresh", refreshed.data)
        self.assertNotEqual(self.client.cookies["omni_refresh"].value, old_refresh)
        self.assertEqual(
            self.client.get("/api/v1/auth/me/", HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}").status_code,
            status.HTTP_200_OK,
        )
        self.client.cookies["omni_refresh"] = old_refresh
        replayed = self.client.post("/api/v1/auth/refresh/", {}, format="json", **self.csrf_headers)
        self.assertEqual(replayed.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_blacklists_refresh_and_clears_cookie(self):
        self.login()
        refresh = self.client.cookies["omni_refresh"].value
        response = self.client.post("/api/v1/auth/logout/", {}, format="json", **self.csrf_headers)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(response.cookies["omni_refresh"].value, "")
        self.assertEqual(response.cookies["omni_refresh"]["path"], "/api/v1/auth/")
        self.client.cookies["omni_refresh"] = refresh
        denied = self.client.post("/api/v1/auth/refresh/", {}, format="json", **self.csrf_headers)
        self.assertEqual(denied.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_is_throttled_after_configured_attempt_limit(self):
        for _ in range(5):
            response = self.client.post(
                "/api/v1/auth/login/",
                {"username": "auth-owner", "password": "wrong"}, format="json", **self.csrf_headers,
            )
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        throttled = self.client.post(
            "/api/v1/auth/login/",
            {"username": "auth-owner", "password": "Correct-Horse-42!"}, format="json", **self.csrf_headers,
        )
        self.assertEqual(throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @override_settings(AUTH_COOKIE_SECURE=True, AUTH_COOKIE_SAMESITE="Strict")
    def test_refresh_cookie_uses_configured_secure_attributes(self):
        response = self.login()
        cookie = response.cookies["omni_refresh"]
        self.assertTrue(cookie["secure"])
        self.assertEqual(cookie["samesite"], "Strict")
