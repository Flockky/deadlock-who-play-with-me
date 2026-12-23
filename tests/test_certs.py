"""Tests for the self-signed local HTTPS bridge (app/certs.py + SSL BridgeServer)."""
from __future__ import annotations

import json
import os
import ssl
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tests.test_core import Clock, FakeService

from app import certs
from app.core import Core
from app.server import BridgeServer


class CertsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("DT_CERT_DIR")
        os.environ["DT_CERT_DIR"] = self._tmp.name

    def tearDown(self) -> None:
        if self._old is None:
            os.environ.pop("DT_CERT_DIR", None)
        else:
            os.environ["DT_CERT_DIR"] = self._old
        self._tmp.cleanup()

    def test_generates_and_reuses_ca_and_server_cert(self) -> None:
        first = certs.ensure_certs()
        for key in ("ca_cert", "ca_cer", "ca_key", "server_cert", "server_key"):
            self.assertTrue(first[key].exists(), key)
        fp1 = certs.ca_thumbprint(first["ca_cert"])
        self.assertEqual(len(fp1), 40)

        server_pem_1 = first["server_cert"].read_bytes()
        second = certs.ensure_certs()
        self.assertEqual(certs.ca_thumbprint(second["ca_cert"]), fp1, "CA must be reused")
        self.assertEqual(second["server_cert"].read_bytes(), server_pem_1, "valid server cert must be reused")

    def test_missing_server_cert_is_renewed_with_same_ca(self) -> None:
        first = certs.ensure_certs()
        fp1 = certs.ca_thumbprint(first["ca_cert"])
        first["server_cert"].unlink()
        second = certs.ensure_certs()
        self.assertEqual(certs.ca_thumbprint(second["ca_cert"]), fp1)
        self.assertTrue(second["server_cert"].exists())

    def test_https_bridge_serves_api_with_ca_trust(self) -> None:
        paths = certs.ensure_certs()
        core = Core(FakeService(), clock=Clock(0.0), wall=Clock(1_800_000_000.0))
        server = BridgeServer(
            core,
            host="127.0.0.1",
            port=0,
            ssl_context=certs.ssl_context(paths),
        )
        server.start()
        try:
            ctx = ssl.create_default_context(cafile=str(paths["ca_cert"]))
            base = f"https://127.0.0.1:{server.port}"
            with urllib.request.urlopen(base + "/health", context=ctx, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read())["ok"], True)
            req = urllib.request.Request(base + "/api/hello", data=b"{}", method="POST")
            with urllib.request.urlopen(req, context=ctx, timeout=5) as resp:
                self.assertEqual(json.loads(resp.read())["ok"], True)
            with urllib.request.urlopen(base + "/bridge?s=1", context=ctx, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
            self.assertGreater(core.bridge_hits, 0)
            self.assertEqual(core.hello_hits, 1)
            # localhost SAN also matches the certificate.
            alt = f"https://localhost:{server.port}/health"
            with urllib.request.urlopen(alt, context=ctx, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
        finally:
            server.stop()

        # A client that does not trust our CA must be rejected.
        with self.assertRaises(Exception):
            urllib.request.urlopen(f"https://127.0.0.1:{server.port}/health", timeout=3)


if __name__ == "__main__":
    unittest.main()
