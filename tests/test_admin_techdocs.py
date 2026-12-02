from __future__ import annotations

"""Admin-роутер технического корпуса: маршруты и write-семантика."""

import asyncio
import uuid
import unittest
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.dialects import postgresql

from app.db import repo


def _literal_sql(stmt) -> str:
    return str(stmt.compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
    )).lower()


class AdminTechdocsRoutingTests(unittest.TestCase):
    @staticmethod
    def _paths(application) -> set[str]:
        return set(application.openapi()["paths"])

    def test_ручки_есть_на_внутреннем_порту(self):
        from app.main import internal_app

        paths = self._paths(internal_app)
        for route in (
            "/admin/techdocs/init",
            "/admin/techdocs/documents",
            "/admin/techdocs/imports/archive",
            "/admin/techdocs/documents/from-bucket",
            "/admin/techdocs/reindex",
            "/admin/techdocs/documents/{document_id}/reindex",
            "/admin/techdocs/status",
            "/admin/techdocs/config",
            "/admin/techdocs/sync",
        ):
            self.assertIn(route, paths, route)

    def test_ручек_нет_на_платформенном_порту(self):
        from app.main import app

        paths = self._paths(app)
        self.assertFalse(
            any(p.startswith("/admin/techdocs") for p in paths)
        )

    def test_не_под_v1(self):
        """Catch-all мастера форвардит v1/ наружу; /admin/techdocs — нет."""
        from app.api import admin_techdocs

        for route in admin_techdocs.router.routes:
            self.assertFalse(route.path.startswith("/v1"), route.path)


class GetRagForWriteTests(unittest.TestCase):
    def _sql(self, is_admin: bool) -> str:
        session = MagicMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        captured = {}

        async def run():
            await repo.get_rag_for_write(
                session, uuid.uuid4(), uuid.uuid4(), is_admin
            )
            captured["sql"] = _literal_sql(session.execute.await_args.args[0])

        asyncio.run(run())
        return captured["sql"]

    def test_админ_может_писать_в_технический_набор(self):
        sql = self._sql(True)
        self.assertIn("owner_id", sql)
        self.assertIn("'technical'", sql)

    def test_не_админ_пишет_только_свой(self):
        sql = self._sql(False)
        self.assertIn("owner_id", sql)
        self.assertNotIn("'technical'", sql)


class GetTechnicalRagTests(unittest.TestCase):
    def test_фильтрует_по_kind_technical(self):
        session = MagicMock()
        result = MagicMock()
        result.scalars.return_value.first.return_value = None
        session.execute = AsyncMock(return_value=result)
        captured = {}

        async def run():
            await repo.get_technical_rag(session)
            captured["sql"] = _literal_sql(session.execute.await_args.args[0])

        asyncio.run(run())
        sql = captured["sql"]
        self.assertIn("kind", sql)
        self.assertIn("'technical'", sql)
        self.assertIn("deleted_at is null", sql)


class DiffSyncTests(unittest.TestCase):
    def test_add_update_skip_delete(self):
        from app.api.admin_techdocs import diff_sync

        remote = {"a": "h1", "b": "h2-new", "c": "h3"}
        current = {"b": "h2-old", "c": "h3", "d": "h4"}
        added, updated, deleted, skipped = diff_sync(remote, current, True)
        self.assertEqual(added, ["a"])
        self.assertEqual(updated, ["b"])
        self.assertEqual(skipped, ["c"])
        self.assertEqual(deleted, ["d"])

    def test_delete_missing_выключен(self):
        from app.api.admin_techdocs import diff_sync

        added, updated, deleted, skipped = diff_sync(
            {"a": "h1"}, {"d": "h4"}, False
        )
        self.assertEqual(added, ["a"])
        self.assertEqual(deleted, [])
        self.assertEqual(skipped, [])


class DocumentsByLogicalKeyTests(unittest.TestCase):
    def test_фильтрует_по_rag_id_и_not_null(self):
        session = MagicMock()
        result = MagicMock()
        result.scalars.return_value = iter(())
        session.execute = AsyncMock(return_value=result)
        captured = {}

        async def run():
            await repo.documents_by_logical_key(session, uuid.uuid4())
            captured["sql"] = _literal_sql(session.execute.await_args.args[0])

        asyncio.run(run())
        sql = captured["sql"]
        self.assertIn("logical_key", sql)
        self.assertIn("is not null", sql)
        self.assertIn("rag_id", sql)


class TechdocsMappingTests(unittest.TestCase):
    def test_маппинг_содержит_поля_статьи(self):
        from app.search import INDEX_BODY, TECHDOCS_INDEX_BODY

        base = INDEX_BODY["mappings"]["properties"]
        props = TECHDOCS_INDEX_BODY["mappings"]["properties"]
        # База наследуется (knn/sparse/ru_en).
        for key in ("rag_id", "content_vector", "content_sparse"):
            self.assertIn(key, props)
        # Статейные поля для exact/фильтров.
        for key in ("doc_type", "title", "authors", "year", "doi",
                    "abstract", "filename", "chunk_kind"):
            self.assertIn(key, props)
        self.assertEqual(
            props["content_vector"], base["content_vector"]
        )
