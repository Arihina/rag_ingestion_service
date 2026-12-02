from __future__ import annotations

"""PDF-метаданные статьи: извлечение и fallback без PyMuPDF."""

import unittest

from app.docling import (
    DoclingChunk,
    extract_abstract,
    extract_doi,
    extract_pdf_metadata,
    extract_year,
)


class ExtractYearTests(unittest.TestCase):
    def test_год_из_даты_pdf(self):
        self.assertEqual(extract_year("D:20230514120000Z"), 2023)

    def test_год_из_строки(self):
        self.assertEqual(extract_year("published 2019-03-01"), 2019)

    def test_нет_года(self):
        self.assertIsNone(extract_year(None))
        self.assertIsNone(extract_year("no date"))


class ExtractDoiTests(unittest.TestCase):
    def test_doi_вытаскивается(self):
        self.assertEqual(
            extract_doi("doi: 10.1000/xyz123. (2020)"), "10.1000/xyz123"
        )

    def test_нет_doi(self):
        self.assertIsNone(extract_doi("просто текст без DOI"))
        self.assertIsNone(extract_doi(""))


class ExtractAbstractTests(unittest.TestCase):
    def test_аннотация_после_заголовка(self):
        text = (
            "Introduction\n\n"
            "Abstract\n"
            "This paper describes a method.\n\n"
            "1. Introduction\n"
            "Details..."
        )
        self.assertIn("This paper describes a method", extract_abstract(text))

    def test_русская_аннотация(self):
        text = "Аннотация\nВ работе рассматривается метод.\n\n1. Введение"
        self.assertIn("В работе рассматривается", extract_abstract(text))

    def test_нет_аннотации(self):
        self.assertIsNone(extract_abstract("Введение\nПросто текст."))


class ExtractPdfMetadataTests(unittest.TestCase):
    def test_fallback_на_имя_файла(self):
        meta = extract_pdf_metadata(b"", filename="Статья Иванова.pdf")
        self.assertEqual(meta["title"], "Статья Иванова")
        self.assertEqual(meta["doc_type"], "article")
        self.assertEqual(meta["metadata_source"], "filename")
        self.assertEqual(meta["filename"], "Статья Иванова.pdf")

    def test_не_pdf_не_падает(self):
        meta = extract_pdf_metadata(b"not a pdf", filename="x.pdf")
        self.assertEqual(meta["title"], "x")
        self.assertEqual(meta["metadata_source"], "filename")


class DocMetaPropagationTests(unittest.TestCase):
    def test_doc_meta_попадает_в_source(self):
        chunk = DoclingChunk(
            rag_id="R",
            document_id="D",
            index=0,
            text="текст",
            embed_text="текст",
            doc_meta={"title": "Статья", "year": 2024, "authors": ["Иванов"]},
        )
        source = chunk.to_source()
        self.assertEqual(source["title"], "Статья")
        self.assertEqual(source["year"], 2024)
        self.assertEqual(source["authors"], ["Иванов"])
