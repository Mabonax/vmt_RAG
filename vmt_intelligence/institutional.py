"""Institutional security adapters for VMT Intelligence.

Optional JWT/JWKS identity and HashiCorp Vault KV v2 credential resolution.
All integrations fail closed when enabled but misconfigured.
"""
from __future__ import annotations

import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


_PRINCIPAL = re.compile(r"^[A-Za-z0-9._:-]{1,80}$")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class InstitutionalIdentityProvider:
    """Verify institutional JWTs against a remote JWKS endpoint."""

    def __init__(self, *, jwks_url: str, issuer: str, audience: str,
                 principal_claim: str = "sub", roles_claim: str = "roles",
                 admin_role: str = "vmt-admin", algorithms: tuple[str, ...] = ("RS256", "ES256")):
        if not jwks_url.startswith("https://") or not issuer or not audience:
            raise ValueError("JWT identity requires HTTPS JWKS, issuer and audience.")
        try:
            import jwt
        except ImportError as exc:
            raise RuntimeError("Install requirements-institutional.txt for JWT/JWKS identity.") from exc
        self.jwt = jwt
        self.jwks_url = jwks_url
        self.issuer = issuer
        self.audience = audience
        self.principal_claim = principal_claim
        self.roles_claim = roles_claim
        self.admin_role = admin_role
        allowed_algorithms = {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"}
        if not algorithms or any(item not in allowed_algorithms for item in algorithms):
            raise ValueError("JWT algorithms must be approved asymmetric signing algorithms.")
        self.algorithms = list(algorithms)
        self._client = jwt.PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=300)

    def authenticate(self, token: str) -> tuple[str, set[str]]:
        if not token or len(token) > 16384:
            raise PermissionError("Invalid institutional bearer token.")
        try:
            signing_key = self._client.get_signing_key_from_jwt(token)
            claims = self.jwt.decode(
                token, signing_key.key, algorithms=self.algorithms,
                issuer=self.issuer, audience=self.audience,
                options={"require": ["exp", "iat", "iss", "aud", self.principal_claim]},
                leeway=30,
            )
        except Exception as exc:
            raise PermissionError("Institutional token validation failed.") from exc
        principal = claims.get(self.principal_claim)
        if not isinstance(principal, str) or not _PRINCIPAL.fullmatch(principal):
            raise PermissionError("Institutional token has no valid principal identifier.")
        raw_roles = claims.get(self.roles_claim, [])
        if isinstance(raw_roles, str):
            roles = {raw_roles}
        elif isinstance(raw_roles, list) and all(isinstance(x, str) for x in raw_roles):
            roles = set(raw_roles)
        else:
            roles = set()
        return principal, roles

    def is_admin(self, roles: set[str]) -> bool:
        return self.admin_role in roles


class VaultCredentialResolver:
    """Resolve references of the form vault:kv/data/path#field from Vault KV v2."""

    def __init__(self, *, address: str | None = None, token: str | None = None,
                 namespace: str | None = None, token_file: str | None = None, timeout: float = 3.0):
        self.address = (address or os.getenv("VAULT_ADDR", "")).rstrip("/")
        if self.address:
            parsed = urlsplit(self.address)
            if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                    or (parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"})):
                raise ValueError("Vault address must use HTTPS and contain no embedded credentials, query or fragment.")
        self.token = token or os.getenv("VAULT_TOKEN")
        self.token_file = token_file or os.getenv("VAULT_TOKEN_FILE", "").strip() or None
        self.namespace = namespace or os.getenv("VAULT_NAMESPACE")
        self.timeout = max(1.0, min(float(timeout), 10.0))

    def __call__(self, reference: str | None) -> str | None:
        if not self.address or (not self.token and not self.token_file):
            raise RuntimeError("Vault address and token or token file are required for credential resolution.")
        if not isinstance(reference, str) or not reference.startswith("vault:") or "#" not in reference:
            raise ValueError("Vault credential references must use vault:<mount>/data/<path>#<field>.")
        path, field = reference[6:].split("#", 1)
        if not re.fullmatch(r"[A-Za-z0-9_./-]{1,512}", path) or ".." in path.split("/") or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", field):
            raise ValueError("Invalid Vault credential reference.")
        if not path.split("/")[0] or "/data/" not in path:
            raise ValueError("Vault credential path must target a KV v2 data endpoint.")
        vault_token = self.token
        if self.token_file:
            try:
                vault_token = __import__("pathlib").Path(self.token_file).read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise RuntimeError("Vault token file could not be read.") from exc
        if not vault_token:
            raise RuntimeError("Vault token is empty.")
        headers = {"X-Vault-Token": vault_token, "Accept": "application/json"}
        if self.namespace:
            headers["X-Vault-Namespace"] = self.namespace
        request = Request(f"{self.address}/v1/{quote(path, safe='/')}", headers=headers)
        try:
            with build_opener(_NoRedirect).open(request, timeout=self.timeout) as response:
                raw = response.read(1_000_001)
                if len(raw) > 1_000_000:
                    raise RuntimeError("Vault response exceeded the configured size limit.")
                payload = json.loads(raw)
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            raise RuntimeError("Vault credential lookup failed.") from exc
        value = payload.get("data", {}).get("data", {}).get(field)
        if not isinstance(value, str) or not value:
            raise RuntimeError("Vault credential field is missing or is not a non-empty string.")
        return value


def bearer_value(authorization: str | None) -> str:
    scheme, separator, credentials = (authorization or "").partition(" ")
    if not separator or scheme.casefold() != "bearer":
        return ""
    return credentials.strip()
