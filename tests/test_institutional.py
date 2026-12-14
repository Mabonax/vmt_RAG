import io
import unittest
from unittest.mock import patch

from vmt_intelligence.institutional import VaultCredentialResolver


class VaultCredentialResolverTests(unittest.TestCase):
    def test_resolves_kv_v2_secret_field_without_logging_token(self):
        response = io.BytesIO(b'{"data":{"data":{"token":"remote-secret"}}}')
        resolver = VaultCredentialResolver(
            address="https://vault.example.org", token="vault-access-token",
        )
        with patch("vmt_intelligence.institutional.urlopen", return_value=response) as request:
            value = resolver("vault:kv/data/mcp/research#token")
        self.assertEqual(value, "remote-secret")
        args, kwargs = request.call_args
        self.assertIn("/v1/kv/data/mcp/research", args[0].full_url)
        self.assertEqual(args[0].get_header("X-vault-token"), "vault-access-token")
        self.assertNotIn("remote-secret", repr(resolver))

    def test_rejects_invalid_reference_before_network_access(self):
        resolver = VaultCredentialResolver(address="https://vault.example.org", token="token")
        with patch("vmt_intelligence.institutional.urlopen") as request:
            with self.assertRaises(ValueError):
                resolver("vault:../../secret#token")
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
