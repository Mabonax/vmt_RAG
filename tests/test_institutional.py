import io
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from vmt_intelligence.institutional import InstitutionalIdentityProvider, VaultCredentialResolver
from vmt_intelligence.mcp_governance import MCPServerRegistry


class VaultCredentialResolverTests(unittest.TestCase):
    def test_resolves_kv_v2_secret_field_without_logging_token(self):
        response = io.BytesIO(b'{"data":{"data":{"token":"remote-secret"}}}')
        resolver = VaultCredentialResolver(
            address="https://vault.example.org", token="vault-access-token",
        )
        with patch("vmt_intelligence.institutional.build_opener") as opener_factory:
            opener_factory.return_value.open.return_value.__enter__.return_value = response
            value = resolver("vault:kv/data/mcp/research#token")
        self.assertEqual(value, "remote-secret")
        request = opener_factory.return_value.open.call_args.args[0]
        self.assertIn("/v1/kv/data/mcp/research", request.full_url)
        self.assertEqual(request.get_header("X-vault-token"), "vault-access-token")
        self.assertNotIn("remote-secret", repr(resolver))

    def test_rejects_invalid_reference_before_network_access(self):
        resolver = VaultCredentialResolver(address="https://vault.example.org", token="token")
        with patch("vmt_intelligence.institutional.build_opener") as request:
            with self.assertRaises(ValueError):
                resolver("vault:../../secret#token")
            request.assert_not_called()

    def test_vault_reference_can_be_registered_as_mcp_credential(self):
        with tempfile.TemporaryDirectory() as folder:
            registry = MCPServerRegistry(
                Path(folder) / "vault-ref.sqlite3",
                allowed_hosts={"approved.example.org"},
            )
            server = registry.register_server(
                server_id="secure", name="secure",
                endpoint="https://approved.example.org/mcp",
                created_by="admin", auth_mode="bearer",
                credential_ref="vault:kv/data/mcp/research#token",
            )
        self.assertEqual(server.credential_ref, "vault:kv/data/mcp/research#token")


class InstitutionalJWTTests(unittest.TestCase):
    def test_jwks_jwt_signature_issuer_audience_and_roles(self):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()

        class FakeJwks:
            def __init__(self, *_args, **_kwargs):
                pass
            def get_signing_key_from_jwt(self, _token):
                return SimpleNamespace(key=public_key)

        now = int(time.time())
        claims = {
            "sub": "finance.analyst", "roles": ["vmt-user", "vmt-admin"],
            "iss": "https://identity.example.org/", "aud": "vmt-intelligence",
            "iat": now, "exp": now + 300,
        }
        token = jwt.encode(claims, private_key, algorithm="RS256")
        with patch("jwt.PyJWKClient", FakeJwks):
            provider = InstitutionalIdentityProvider(
                jwks_url="https://identity.example.org/.well-known/jwks.json",
                issuer="https://identity.example.org/", audience="vmt-intelligence",
            )
            principal, roles = provider.authenticate(token)
        self.assertEqual(principal, "finance.analyst")
        self.assertTrue(provider.is_admin(roles))

    def test_jwt_wrong_audience_is_rejected(self):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()

        class FakeJwks:
            def __init__(self, *_args, **_kwargs):
                pass
            def get_signing_key_from_jwt(self, _token):
                return SimpleNamespace(key=public_key)

        now = int(time.time())
        token = jwt.encode({
            "sub": "finance.analyst", "iss": "https://identity.example.org/",
            "aud": "another-service", "iat": now, "exp": now + 300,
        }, private_key, algorithm="RS256")
        with patch("jwt.PyJWKClient", FakeJwks):
            provider = InstitutionalIdentityProvider(
                jwks_url="https://identity.example.org/jwks",
                issuer="https://identity.example.org/", audience="vmt-intelligence",
            )
            with self.assertRaises(PermissionError):
                provider.authenticate(token)


    def test_reads_rotating_vault_agent_token_file(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            token_file = Path(folder) / "vault-token"
            token_file.write_text("agent-token-one", encoding="utf-8")
            resolver = VaultCredentialResolver(
                address="https://vault.example.org", token_file=str(token_file),
            )
            response = io.BytesIO(b'{"data":{"data":{"token":"secret"}}}')
            with patch.dict(os.environ, {"VAULT_TOKEN_FILE": str(token_file)}), \
                 patch("vmt_intelligence.institutional.build_opener") as request:
                request.return_value.open.return_value.__enter__.return_value = response
                resolver("vault:kv/data/mcp/research#token")
                self.assertEqual(request.return_value.open.call_args.args[0].get_header("X-vault-token"), "agent-token-one")


if __name__ == "__main__":
    unittest.main()
