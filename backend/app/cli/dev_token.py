"""Local development only: print an organiser token for a synthetic identity."""

import argparse
from datetime import timedelta

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.core.orm import now
from app.modules.auth.tokens import BACKEND, DEV_CLIENT_ID, DEV_ISSUER

KEY_DIR = BACKEND / ".dev-keys"


def private_key() -> bytes:
    private, public = KEY_DIR / "private.pem", KEY_DIR / "public.pem"
    if not private.exists():
        KEY_DIR.mkdir(exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private.touch(mode=0o600)
        private.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        public.write_bytes(
            key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )
    return private.read_bytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", required=True, help="synthetic identity, e.g. alice")
    parser.add_argument("--ttl-min", type=int, default=480)
    args = parser.parse_args()
    settings = Settings()
    if settings.is_production or not settings.dev_auth_enabled:
        raise SystemExit("Needs DEV_AUTH_ENABLED=true outside production.")
    moment = now()
    claims = {
        "sub": args.user,
        "iss": DEV_ISSUER,
        "client_id": DEV_CLIENT_ID,
        "token_use": "access",
        "iat": moment,
        "exp": moment + timedelta(minutes=args.ttl_min),
    }
    print(jwt.encode(claims, private_key(), algorithm="RS256"))


if __name__ == "__main__":
    main()
