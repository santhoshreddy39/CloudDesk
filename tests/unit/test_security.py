import unittest
from datetime import UTC, datetime, timedelta
from typing import Annotated
from unittest.mock import patch
from uuid import uuid4

import jwt
from app.core.config import Settings
from app.core.security import (
    JWT_AUDIENCE,
    AuthenticatedUser,
    UserRole,
    require_role,
)
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request

TEST_SECRET = "unit-test-secret-that-is-at-least-thirty-two-bytes"


class RequireRoleTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _claims(
        *,
        role: str = "agent",
        subject: str | None = None,
    ) -> dict[str, object]:
        return {
            "sub": subject or str(uuid4()),
            "aud": JWT_AUDIENCE,
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "app_metadata": {"role": role},
            "role": "authenticated",
        }

    @classmethod
    def _token(
        cls,
        *,
        role: str = "agent",
        subject: str | None = None,
        secret: str = TEST_SECRET,
        algorithm: str = "HS256",
        claims: dict[str, object] | None = None,
    ) -> str:
        payload = cls._claims(role=role, subject=subject)
        if claims is not None:
            payload = claims
        return jwt.encode(payload, secret, algorithm=algorithm)

    async def _authorize(
        self,
        token: str,
        minimum_role: UserRole | str = UserRole.VIEWER,
        *,
        settings: Settings | None = None,
    ) -> AuthenticatedUser:
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=token,
        )
        chosen_settings = settings or Settings(
            _env_file=None,
            jwt_secret=TEST_SECRET,
        )
        request = Request({"type": "http", "headers": []})
        with patch("app.core.security.get_settings", return_value=chosen_settings):
            user = await require_role(minimum_role)(request, credentials)
        self.assertEqual(request.state.authenticated_user, user)
        return user

    async def test_valid_supabase_compatible_token_returns_app_principal(self) -> None:
        subject = str(uuid4())
        user = await self._authorize(
            self._token(subject=subject),
            UserRole.AGENT,
        )

        self.assertEqual(user, AuthenticatedUser(subject, UserRole.AGENT))

    async def test_supabase_jwt_secret_is_used_when_configured(self) -> None:
        settings = Settings(
            _env_file=None,
            jwt_secret="different-secret",
            supabase_jwt_secret=TEST_SECRET,
        )

        user = await self._authorize(
            self._token(role="admin"),
            UserRole.ADMIN,
            settings=settings,
        )

        self.assertEqual(user.role, UserRole.ADMIN)

    async def test_role_hierarchy_grants_only_the_required_minimum(self) -> None:
        for role, allowed_minimum in (
            (UserRole.VIEWER, UserRole.VIEWER),
            (UserRole.AGENT, UserRole.AGENT),
            (UserRole.ADMIN, UserRole.ADMIN),
        ):
            with self.subTest(role=role):
                user = await self._authorize(
                    self._token(role=role.value),
                    allowed_minimum,
                )
                self.assertEqual(user.role, role)

        with self.assertRaises(HTTPException) as raised:
            await self._authorize(self._token(role="viewer"), UserRole.AGENT)
        self.assertEqual(raised.exception.status_code, 403)

        with self.assertRaises(HTTPException) as raised:
            await self._authorize(self._token(role="agent"), UserRole.ADMIN)
        self.assertEqual(raised.exception.status_code, 403)

    async def test_missing_bearer_credentials_return_401(self) -> None:
        dependency = require_role(UserRole.VIEWER)
        request = Request({"type": "http", "headers": []})

        with self.assertRaises(HTTPException) as raised:
            await dependency(request, None)

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(
            raised.exception.headers,
            {"WWW-Authenticate": "Bearer"},
        )

    async def test_invalid_or_expired_tokens_return_generic_401(self) -> None:
        expired_claims = self._claims()
        expired_claims["exp"] = datetime.now(UTC) - timedelta(minutes=1)
        missing_exp_claims = self._claims()
        del missing_exp_claims["exp"]
        missing_subject_claims = self._claims()
        del missing_subject_claims["sub"]
        invalid_role_claims = self._claims()
        invalid_role_claims["app_metadata"] = {"role": "owner"}
        invalid_audience_claims = self._claims()
        invalid_audience_claims["aud"] = "another-service"
        invalid_metadata_claims = self._claims()
        invalid_metadata_claims["app_metadata"] = []

        invalid_tokens = (
            "not-a-jwt",
            self._token(secret="wrong-secret-is-long-enough-for-hs256-testing"),
            self._token(claims=expired_claims),
            self._token(claims=missing_exp_claims),
            self._token(claims=missing_subject_claims),
            self._token(claims=invalid_role_claims),
            self._token(claims=invalid_audience_claims),
            self._token(claims=invalid_metadata_claims),
            self._token(algorithm="HS512", secret="h" * 64),
        )
        for token in invalid_tokens:
            with self.subTest(token=token[:12]):
                with self.assertRaises(HTTPException) as raised:
                    await self._authorize(token)
                self.assertEqual(raised.exception.status_code, 401)
                self.assertEqual(
                    raised.exception.detail,
                    "Invalid authentication credentials",
                )

    async def test_empty_signing_secret_is_reported_as_server_configuration_error(
        self,
    ) -> None:
        settings = Settings(
            _env_file=None,
            jwt_secret="",
            supabase_jwt_secret=None,
        )

        with self.assertRaises(HTTPException) as raised:
            await self._authorize(
                self._token(),
                settings=settings,
            )

        self.assertEqual(raised.exception.status_code, 500)
        self.assertEqual(
            raised.exception.detail,
            "JWT authentication is not configured",
        )

    def test_unknown_required_role_is_rejected_at_dependency_creation(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown application role"):
            require_role("owner")

    def test_require_role_registers_as_a_fastapi_bearer_dependency(self) -> None:
        app = FastAPI()

        @app.get("/protected")
        async def protected(
            user: Annotated[
                AuthenticatedUser,
                Depends(require_role(UserRole.AGENT)),
            ],
        ) -> dict[str, str]:
            return {"subject": user.subject}

        operation = app.openapi()["paths"]["/protected"]["get"]
        self.assertEqual(operation["security"], [{"HTTPBearer": []}])
