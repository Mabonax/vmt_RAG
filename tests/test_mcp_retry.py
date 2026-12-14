import asyncio
import unittest
from unittest.mock import patch

from vmt_intelligence.mcp_governance import _safe_mcp_read


class MCPSafeReadRetryTests(unittest.TestCase):
    def test_transient_read_failure_is_retried_and_recovers(self):
        attempts = 0

        async def operation():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise TimeoutError("temporary read timeout")
            return {"tools": []}

        with patch.dict("os.environ", {"VMT_MCP_SAFE_READ_RETRY_ATTEMPTS": "2"}):
            result = asyncio.run(_safe_mcp_read(operation))
        self.assertEqual(result, {"tools": []})
        self.assertEqual(attempts, 2)

    def test_read_retries_are_bounded_to_three_attempts(self):
        attempts = 0

        async def operation():
            nonlocal attempts
            attempts += 1
            raise ConnectionError("unavailable")

        with patch.dict("os.environ", {"VMT_MCP_SAFE_READ_RETRY_ATTEMPTS": "3"}):
            with self.assertRaises(ConnectionError):
                asyncio.run(_safe_mcp_read(operation))
        self.assertEqual(attempts, 3)

    def test_non_transient_errors_are_not_retried(self):
        attempts = 0

        async def operation():
            nonlocal attempts
            attempts += 1
            raise ValueError("invalid response")

        with patch.dict("os.environ", {"VMT_MCP_SAFE_READ_RETRY_ATTEMPTS": "3"}):
            with self.assertRaises(ValueError):
                asyncio.run(_safe_mcp_read(operation))
        self.assertEqual(attempts, 1)

    def test_invalid_retry_configuration_fails_closed(self):
        async def operation():
            self.fail("operation must not run")

        with patch.dict("os.environ", {"VMT_MCP_SAFE_READ_RETRY_ATTEMPTS": "9"}):
            with self.assertRaises(ValueError):
                asyncio.run(_safe_mcp_read(operation))


if __name__ == "__main__":
    unittest.main()
