"""Supabase JWT (JWKS) authentication and server-side RBAC enforcement."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from services.api.config import get_settings

_bearer_scheme = HTTPBearer(auto_error=False)
_jwks_clients: dict[str, PyJWKClient] = {}


def _get_jwks_client(supabase_url: str) -> PyJWKClient:
    jwks_url = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    if jwks_url not in _jwks_clients:
        _jwks_clients[jwks_url] = PyJWKClient(jwks_url, cache_keys=True)
    return _jwks_clients[jwks_url]


@dataclass(frozen=True)
class AuthenticatedMember:
    user_id: str
    email: str | None
    org_id: str
    role: str


def verify_supabase_jwt(token: str) -> dict[str, Any]:
    """Verify Supabase access JWT via official JWKS endpoint, issuer, audience, and expiration."""
    settings = get_settings()
    if not settings.supabase_url.strip():
        raise HTTPException(status_code=503, detail="Supabase authentication is not configured.")

    issuer = settings.supabase_jwt_issuer.strip() or f"{settings.supabase_url.rstrip('/')}/auth/v1"
    audience = settings.supabase_jwt_audience.strip() or "authenticated"

    try:
        jwks_client = _get_jwks_client(settings.supabase_url)
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256", "RS256", "EdDSA"],
            issuer=issuer,
            audience=audience,
            leeway=10,
            options={"require": ["exp", "sub", "iss", "aud"]},
        )
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Authentication token has expired.") from exc
    except jwt.InvalidIssuerError as exc:
        raise HTTPException(status_code=401, detail="Invalid token issuer.") from exc
    except jwt.InvalidAudienceError as exc:
        raise HTTPException(status_code=401, detail="Invalid token audience.") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid authentication token: {exc}") from exc


def get_current_user_claims(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=401, detail="Missing Bearer authentication token.")
    return verify_supabase_jwt(creds.credentials)


def require_member(allowed_roles: set[str] | None = None) -> Callable[..., AuthenticatedMember]:
    """FastAPI dependency enforcing server-derived membership and role checks."""

    def _dependency(claims: dict[str, Any] = Depends(get_current_user_claims)) -> AuthenticatedMember:
        from services.api.supabase_store import get_supabase_store

        user_id = str(claims["sub"])
        email = claims.get("email")
        store = get_supabase_store()
        membership = store.get_active_membership(user_id)
        if membership is None:
            raise HTTPException(
                status_code=403,
                detail="Authenticated user has no active organization membership.",
            )
        role = str(membership["role"])
        if allowed_roles is not None and role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{role}' is not authorized for this operation.",
            )
        return AuthenticatedMember(
            user_id=user_id,
            email=str(email) if email else None,
            org_id=str(membership["org_id"]),
            role=role,
        )

    return _dependency
