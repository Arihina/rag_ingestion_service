from __future__ import annotations

"""Классификация чанков в chunk_kind."""

import unittest

from app.docling import DoclingChunk, classify_chunk


class ClassifyChunkTests(unittest.TestCase):
    def test_references_по_заголовку(self):
        self.assertEqual(classify_chunk("text", ("References",)), "references")

    def test_список_литературы(self):
        self.assertEqual(
            classify_chunk("text", ("Список литературы",)), "references"
        )

    def test_abstract(self):
        self.assertEqual(classify_chunk("text", ("Abstract",)), "abstract")

    def test_формула(self):
        self.assertEqual(classify_chunk(r"E = mc^2 \frac{a}{b}", ()), "formula")

    def test_таблица_по_вертикалям(self):
        self.assertEqual(classify_chunk("a | b | c\n1 | 2 | 3", ()), "table")

    def test_таблица_по_табам(self):
        self.assertEqual(classify_chunk("a\tb\tc", ()), "table")

    def test_дефолт_text(self):
        self.assertEqual(classify_chunk("Обычный абзац текста.", ()), "text")


class ChunkKindToSourceTests(unittest.TestCase):
    def test_chunk_kind_попадает_в_source(self):
        chunk = DoclingChunk(
            rag_id="R",
            document_id="D",
            index=0,
            text="x",
            embed_text="x",
            kind="references",
        )
        self.assertEqual(chunk.to_source()["chunk_kind"], "references")
