from __future__ import annotations

"""Аутентификация внутреннего порта 8012.

Два раздельных токена: /admin/* — операторский, /embed и /v1/internal/* —
сервисный. Fail-closed: без токенов в env внутренний порт не стартует.
"""

import asyncio
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.deps import require_internal_admin, require_internal_service


def _run(coro):
    return asyncio.run(coro)


class ServiceTokenTests(unittest.TestCase):
    def test_верный_токен_проходит(self):
        with patch("app.deps.settings") as s:
            s.internal_service_token = "s3cret"
            _run(require_internal_service("s3cret"))  # не бросает

    def test_без_токена_401(self):
        with patch("app.deps.settings") as s:
            s.internal_service_token = "s3cret"
            with self.assertRaises(HTTPException) as e:
                _run(require_internal_service(None))
            self.assertEqual(e.exception.status_code, 401)

    def test_неверный_токен_401(self):
        with patch("app.deps.settings") as s:
            s.internal_service_token = "s3cret"
            with self.assertRaises(HTTPException) as e:
                _run(require_internal_service("wrong"))
            self.assertEqual(e.exception.status_code, 401)

    def test_токен_не_настроен_503(self):
        with patch("app.deps.settings") as s:
            s.internal_service_token = None
            with self.assertRaises(HTTPException) as e:
                _run(require_internal_service("anything"))
            self.assertEqual(e.exception.status_code, 503)


class AdminTokenTests(unittest.TestCase):
    def test_верный_токен_проходит(self):
        with patch("app.deps.settings") as s:
            s.internal_admin_token = "admin"
            _run(require_internal_admin("admin"))  # не бросает

    def test_неверный_токен_401(self):
        with patch("app.deps.settings") as s:
            s.internal_admin_token = "admin"
            with self.assertRaises(HTTPException) as e:
                _run(require_internal_admin("nope"))
            self.assertEqual(e.exception.status_code, 401)


class FailClosedTests(unittest.TestCase):
    def test_оба_токена_заданы_не_бросает(self):
        from app.main import _assert_internal_tokens

        with patch("app.main.settings") as s:
            s.internal_admin_token = "a"
            s.internal_service_token = "b"
            _assert_internal_tokens()  # не бросает

    def test_без_токенов_не_стартует(self):
        from app.main import _assert_internal_tokens

        with patch("app.main.settings") as s:
            s.internal_admin_token = None
            s.internal_service_token = None
            with self.assertRaises(RuntimeError) as e:
                _assert_internal_tokens()
        message = str(e.exception)
        self.assertIn("INGEST_INTERNAL_ADMIN_TOKEN", message)
        self.assertIn("INGEST_INTERNAL_SERVICE_TOKEN", message)

    def test_только_сервисный_токен_не_достаточен(self):
        from app.main import _assert_internal_tokens

        with patch("app.main.settings") as s:
            s.internal_admin_token = None
            s.internal_service_token = "b"
            with self.assertRaises(RuntimeError) as e:
                _assert_internal_tokens()
        self.assertIn("INGEST_INTERNAL_ADMIN_TOKEN", str(e.exception))


class EmbedderTokenTests(unittest.TestCase):
    """Воркер ходит в /embed с сервисным токеном."""

    def _call(self, token: str | None) -> str | None:
        import httpx
        from app.embeddings import HttpEmbedder

        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["token"] = request.headers.get("X-Internal-Service-Token")
            return httpx.Response(200, json={
                "model": "BAAI/bge-m3",
                "embeddings": [{"dense": [0.0] * 1024, "sparse": {}}],
            })

        embedder = HttpEmbedder("http://api:8012", token=token)
        embedder.close()
        embedder._client = httpx.Client(
            transport=httpx.MockTransport(handler), timeout=1.0
        )
        try:
            embedder.embed(["текст"])
        finally:
            embedder.close()
        return seen["token"]

    def test_токен_уходит_в_заголовок(self):
        self.assertEqual(self._call("s3cret"), "s3cret")

    def test_без_токена_заголовок_не_шлётся(self):
        self.assertIsNone(self._call(None))


class PlatformAuthStartupTests(unittest.TestCase):
    """Fail-closed правила для master-токена платформенного порта 8011."""

    def _assert(self):
        from app.main import _assert_platform_auth

        _assert_platform_auth()

    def test_token_без_мастер_токена_не_стартует(self):
        with patch("app.main.settings") as s:
            s.internal_auth_mode = "token"
            s.master_internal_token = None
            s.env = "dev"
            s.internal_port = 8012
            with self.assertRaises(RuntimeError) as e:
                self._assert()
            self.assertIn("INGEST_MASTER_INTERNAL_TOKEN", str(e.exception))

    def test_token_с_мастер_токеном_стартует(self):
        with patch("app.main.settings") as s:
            s.internal_auth_mode = "token"
            s.master_internal_token = "s" * 64
            s.env = "dev"
            s.internal_port = 8012
            self._assert()  # не бросает

    def test_off_в_prod_запрещён(self):
        with patch("app.main.settings") as s:
            s.internal_auth_mode = "off"
            s.env = "prod"
            s.internal_port = 8012
            with self.assertRaises(RuntimeError) as e:
                self._assert()
            self.assertIn("off", str(e.exception))

    def test_off_в_dev_разрешён(self):
        with patch("app.main.settings") as s:
            s.internal_auth_mode = "off"
            s.env = "dev"
            s.internal_port = 8012
            self._assert()  # не бросает (с предупреждением в лог)

    def test_assertion_ещё_не_реализован(self):
        with patch("app.main.settings") as s:
            s.internal_auth_mode = "assertion"
            s.env = "dev"
            s.internal_port = 8012
            with self.assertRaises(RuntimeError) as e:
                self._assert()
            self.assertIn("assertion", str(e.exception))

    def test_internal_port_0_в_prod_запрещён(self):
        with patch("app.main.settings") as s:
            s.internal_auth_mode = "token"
            s.master_internal_token = "s" * 64
            s.env = "prod"
            s.internal_port = 0
            s.allow_internal_on_public = False
            with self.assertRaises(RuntimeError) as e:
                self._assert()
            self.assertIn("INGEST_INTERNAL_PORT=0", str(e.exception))

    def test_internal_port_0_в_prod_с_флагом_разрешён(self):
        with patch("app.main.settings") as s:
            s.internal_auth_mode = "token"
            s.master_internal_token = "s" * 64
            s.env = "prod"
            s.internal_port = 0
            s.allow_internal_on_public = True
            self._assert()  # не бросает (с громким предупреждением)
