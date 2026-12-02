from __future__ import annotations

"""Пайплайн: пустой результат чанкинга — не успех, а NoTextExtractedError."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from app.pipeline import IngestPipeline, NoTextExtractedError


class NoTextExtractedTests(unittest.TestCase):
    def test_пустой_чанкер_поднимает_исключение(self):
        chunker = MagicMock()
        chunker.chunk = AsyncMock(return_value=[])
        pipeline = IngestPipeline(chunker, MagicMock(), MagicMock())

        with self.assertRaises(NoTextExtractedError):
            asyncio.run(
                pipeline.ingest_source("x", rag_id="R", document_id="D")
            )
