"""Access-token verification (Cognito in production, a local key in development) and secrets."""

import hashlib
import hmac
import secrets
from collections.abc import Callable
from pathlib import Path

import jwt

from app.core.config import Settings

DEV_ISSUER = "stallflow-dev"
DEV_CLIENT_ID = "stallflow-dev-client"
BACKEND = Path(__file__).resolve().parents[3]


class TokenVerifier:
    def __init__(self, issuer: str, client_id: str, key_for: Callable[[str], object]):
        self.issuer, self.client_id, self.key_for = issuer, client_id, key_for

    def subject(self, token: str) -> str:
        claims = jwt.decode(
            token,
            self.key_for(token),
            algorithms=["RS256"],
            issuer=self.issuer,
            options={"require": ["exp", "iss", "sub"]},
        )
        if claims.get("token_use") != "access" or claims.get("client_id") != self.client_id:
            raise jwt.InvalidTokenError("not an access token for this client")
        return claims["sub"]


def build_verifier(settings: Settings) -> TokenVerifier | None:
    if settings.dev_auth_enabled and not settings.is_production:
        if not settings.dev_auth_public_key:
            return None
        path = BACKEND / settings.dev_auth_public_key
        return TokenVerifier(DEV_ISSUER, DEV_CLIENT_ID, lambda _: path.read_bytes())
    if not (settings.cognito_region and settings.cognito_user_pool_id):
        return None
    issuer = (
        f"https://cognito-idp.{settings.cognito_region}.amazonaws.com/"
        f"{settings.cognito_user_pool_id}"
    )
    keys = jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=5)
    return TokenVerifier(
        issuer, settings.cognito_client_id, lambda token: keys.get_signing_key_from_jwt(token).key
    )


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    """Invitation and session secrets are high-entropy, so a plain hash is enough."""
    return hashlib.sha256(secret.encode()).hexdigest()


def csrf_token(key: bytes, session_id) -> str:
    return hmac.new(key, str(session_id).encode(), hashlib.sha256).hexdigest()
