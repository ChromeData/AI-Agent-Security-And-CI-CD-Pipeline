"""Sign and check tokens. Every token names one audience and lives for minutes."""

import json
import time
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat


class TokenError(Exception):
    pass


class Signer:
    def __init__(self, issuer: str, pem: bytes | None = None, kid: str | None = None):
        if pem:
            from cryptography.hazmat.primitives.serialization import load_pem_private_key

            self.key = load_pem_private_key(pem, None)
        else:
            self.key = ec.generate_private_key(ec.SECP256R1())
        self.issuer = issuer
        self.kid = kid or uuid.uuid4().hex[:12]

    def pem(self) -> bytes:
        return self.key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())

    def jwks(self) -> dict:
        jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(self.key.public_key()))
        return {"keys": [{**jwk, "kid": self.kid, "alg": "ES256", "use": "sig"}]}

    def sign(self, audience: str, ttl: int, **claims) -> str:
        now = int(time.time())
        body = {"iss": self.issuer, "aud": audience, "iat": now, "nbf": now, "exp": now + ttl}
        return jwt.encode(
            {**body, "jti": uuid.uuid4().hex, **claims},
            self.key,
            algorithm="ES256",
            headers={"kid": self.kid},
        )


class Verifier:
    """Checks signature, issuer, audience and expiry. Any problem is a refusal."""

    def __init__(self, issuer: str, audience: str, fetch_jwks):
        self.issuer, self.audience, self.fetch_jwks = issuer, audience, fetch_jwks
        self._keys: dict = {}

    def _key(self, kid: str):
        if kid not in self._keys:
            try:
                self._keys = {k["kid"]: jwt.PyJWK(k).key for k in self.fetch_jwks()["keys"]}
            except Exception as e:
                raise TokenError("signing keys unavailable") from e
        if kid not in self._keys:
            raise TokenError("unknown signing key")
        return self._keys[kid]

    def check(self, token: str) -> dict:
        try:
            kid = jwt.get_unverified_header(token).get("kid", "")
            return jwt.decode(
                token,
                self._key(kid),
                algorithms=["ES256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "aud", "iss", "jti"]},
            )
        except jwt.PyJWTError as e:
            raise TokenError(type(e).__name__) from e


def bearer(header: str | None) -> str:
    if not header or not header.startswith("Bearer "):
        raise TokenError("no token")
    return header[7:]
