from __future__ import annotations


"""Параметры конверсии и чанкинга."""

from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class ConversionOptions:
    """Параметры конверсии. Точные имена полей сверяй с /docs живого сервера."""

    do_ocr: bool = True
    force_ocr: bool = False

    ocr_engine: str | None = "easyocr"
    ocr_lang: Sequence[str] = ("ru", "en")

    ocr_preset: str | None = None
    table_mode: str = "accurate"
    pdf_backend: str | None = None

    # Статьи: сохранить иерархию заголовков PDF и распознать формулы (LaTeX).
    do_pdf_heading_hierarchy: bool = True
    do_formula_enrichment: bool = True

    def as_form_data(self) -> dict[str, Any]:
        """httpx проверяет data на Mapping. Список кортежей он принимает
        за сырое тело запроса и молча игнорирует files."""
        data: dict[str, Any] = {
            "do_ocr": str(self.do_ocr).lower(),
            "force_ocr": str(self.force_ocr).lower(),
            "table_mode": self.table_mode,
            "ocr_lang": list(self.ocr_lang),
            "do_pdf_heading_hierarchy": str(self.do_pdf_heading_hierarchy).lower(),
            "do_formula_enrichment": str(self.do_formula_enrichment).lower(),
        }
        if self.ocr_engine:
            data["ocr_engine"] = self.ocr_engine
        if self.ocr_preset:
            data["ocr_preset"] = self.ocr_preset
        if self.pdf_backend:
            data["pdf_backend"] = self.pdf_backend
        return data

    def as_json_options(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "do_ocr": self.do_ocr,
            "force_ocr": self.force_ocr,
            "ocr_lang": list(self.ocr_lang),
            "table_mode": self.table_mode,
            "do_pdf_heading_hierarchy": self.do_pdf_heading_hierarchy,
            "do_formula_enrichment": self.do_formula_enrichment,
        }
        if self.ocr_engine:
            out["ocr_engine"] = self.ocr_engine
        if self.ocr_preset:
            out["ocr_preset"] = self.ocr_preset
        if self.pdf_backend:
            out["pdf_backend"] = self.pdf_backend
        return out


@dataclass(frozen=True)
class ChunkingOptions:
    """Параметры встроенного HybridChunker. Уходят с префиксом chunking_."""

    tokenizer: str = "BAAI/bge-m3"

    max_tokens: int = 768

    merge_peers: bool = True

    # Сырой текст без заголовков (для BM25/выдачи) и markdown-таблицы.
    include_raw_text: bool = True
    use_markdown_tables: bool = True

    _PREFIX = "chunking_"

    def as_form_data(self) -> dict[str, Any]:
        return {
            f"{self._PREFIX}tokenizer": self.tokenizer,
            f"{self._PREFIX}max_tokens": str(self.max_tokens),
            f"{self._PREFIX}merge_peers": str(self.merge_peers).lower(),
            f"{self._PREFIX}include_raw_text": str(self.include_raw_text).lower(),
            f"{self._PREFIX}use_markdown_tables": str(self.use_markdown_tables).lower(),
        }

    def as_json_options(self) -> dict[str, Any]:
        """Для JSON-тела префикса НЕТ: поля лежат внутри chunking_options.

        Префикс chunking_ нужен только form-варианту на /file/async, где
        всё плоское и разделять объекты нечем.
        """
        return {
            "tokenizer": self.tokenizer,
            "max_tokens": self.max_tokens,
            "merge_peers": self.merge_peers,
            "include_raw_text": self.include_raw_text,
            "use_markdown_tables": self.use_markdown_tables,
        }
