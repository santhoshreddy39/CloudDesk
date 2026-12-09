from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum
from typing import Annotated, Any

import jwt
from app.core.config import get_settings
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

JWT_AUDIENCE = "authenticated"
JWT_ALGORITHM = "HS256"
_bearer_scheme = HTTPBearer(auto_error=False)


class UserRole(str, Enum):
    VIEWER = "viewer"
    AGENT = "agent"
    ADMIN = "admin"


ROLE_LEVELS = {
    UserRole.VIEWER: 1,
    UserRole.AGENT: 2,
    UserRole.ADMIN: 3,
}


@dataclass(frozen=True)
class AuthenticatedUser:
    subject: str
    role: UserRole


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_access_token(token: str) -> AuthenticatedUser:
    secret = get_settings().effective_jwt_secret
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="JWT authentication is not configured",
        )

    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            audience=JWT_AUDIENCE,
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError as error:
        raise _unauthorized() from error

    subject = claims.get("sub")
    app_metadata = claims.get("app_metadata")
    if not isinstance(subject, str) or not subject or not isinstance(
        app_metadata, dict
    ):
        raise _unauthorized()

    # Supabase's top-level "role" is its PostgreSQL role, not the app role.
    try:
        role = UserRole(app_metadata.get("role"))
    except (TypeError, ValueError) as error:
        raise _unauthorized() from error

    return AuthenticatedUser(subject=subject, role=role)


def require_role(
    minimum_role: UserRole | str = UserRole.VIEWER,
) -> Callable[..., Awaitable[AuthenticatedUser]]:
    try:
        required_role = UserRole(minimum_role)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Unknown application role: {minimum_role}") from error

    async def dependency(
        request: Request,
        credentials: Annotated[
            HTTPAuthorizationCredentials | None,
            Depends(_bearer_scheme),
        ],
    ) -> AuthenticatedUser:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise _unauthorized()

        user = decode_access_token(credentials.credentials)
        request.state.authenticated_user = user
        if ROLE_LEVELS[user.role] < ROLE_LEVELS[required_role]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user

    return dependency
