from __future__ import annotations

"""PDF-метаданные статьи: title/authors/year/doi/abstract.

Источник — PDF info (PyMuPDF) и текст первой страницы. Если метаданных нет
или PyMuPDF не установлен, title берётся из имени файла, а
``metadata_source='filename'`` помечает, что поле не проверено по PDF.
PyMuPDF подключается лениво внутри функции: без него честно отдаём fallback,
а не роняем индексацию.
"""

import re
from pathlib import Path
from typing import Any

_DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_ABSTRACT_HEADINGS = ("abstract", "аннотация", "реферат", "summary")


def extract_year(value: str | None) -> int | None:
    """Первая четырёхзначная дата XX века/XXI века из строки."""
    if not value:
        return None
    # PDF-дата "D:20230514120000Z": год идёт сразу после "D:" и не отделён
    # границей слова от месяца/дня.
    pdf = re.search(r"D:(\d{4})", value)
    if pdf:
        return int(pdf.group(1))
    match = _YEAR_RE.search(value)
    return int(match.group(0)) if match else None


def extract_doi(text: str) -> str | None:
    """Первый DOI вида 10.xxxx/... в тексте."""
    if not text:
        return None
    match = _DOI_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,;)")


def extract_abstract(text: str, limit: int = 1500) -> str | None:
    """Грубая эвристика: текст после заголовка Abstract/Аннотация/Реферат.

    До следующего нумерованного раздела или пустой строки; обрезается по
    ``limit`` символов. Лучше отдать кусок вступления, чем ничего.
    """
    if not text:
        return None
    low = text.lower()
    best = -1
    for heading in _ABSTRACT_HEADINGS:
        idx = low.find(heading)
        if idx != -1 and (best == -1 or idx < best):
            best = idx
    if best == -1:
        return None

    lines = [ln.strip() for ln in text[best:].splitlines() if ln.strip()]
    body = lines[1:] if lines else []
    out: list[str] = []
    total = 0
    for ln in body:
        if ln.lower() in _ABSTRACT_HEADINGS:
            continue
        # Следующий пронумерованный раздел/заголовок обрывает аннотацию.
        if re.match(r"^(?:\d+[\.\)]\s*)?[A-ZА-ЯЁ][A-Za-zА-Яа-яёЁ\s-]{2,60}$", ln):
            break
        out.append(ln)
        total += len(ln)
        if total >= limit:
            break
    result = " ".join(out).strip()
    return result or None


def extract_pdf_metadata(data: bytes, *, filename: str) -> dict[str, Any]:
    """Метаданные статьи для ``_source`` каждого чанка документа.

    Всегда возвращает хотя бы ``doc_type/article`` и ``title`` из имени файла;
    поля из PDF добавляются поверх, когда доступны.
    """
    stem = Path(filename).stem if filename else "untitled"
    meta: dict[str, Any] = {
        "doc_type": "article",
        "filename": filename,
        "title": stem,
        "metadata_source": "filename",
    }
    if not data:
        return meta

    try:
        import fitz  # PyMuPDF
    except ImportError:
        return meta

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        return meta

    try:
        info = doc.metadata or {}
        title = (info.get("title") or "").strip()
        author = (info.get("author") or "").strip()
        if title:
            meta["title"] = title
            meta["metadata_source"] = "pdf"
        if author:
            authors = [a.strip() for a in re.split(r"[;,]", author) if a.strip()]
            if authors:
                meta["authors"] = authors

        year = extract_year(info.get("creationDate") or info.get("modDate"))
        if year is not None:
            meta["year"] = year

        first_text = "".join(page.get_text() + "\n" for page in doc[:2])
        doi = extract_doi(first_text)
        if doi:
            meta["doi"] = doi
        abstract = extract_abstract(first_text)
        if abstract:
            meta["abstract"] = abstract
    finally:
        doc.close()

    return meta
