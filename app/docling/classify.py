from __future__ import annotations

"""Классификация чанка в ``chunk_kind``.

docling-serve в текущей версии не отдаёт явный тип чанка, поэтому раздел
определяем по breadcrumb-заголовкам (references/abstract), а формулу и
таблицу — по тексту. Всё остальное — ``text``. Эвристика намеренно
консервативная: лучше «text», чем неверный «formula».
"""

import re

_REFERENCES_HEADINGS = (
    "references",
    "список литературы",
    "литература",
    "библиография",
    "bibliography",
    "источники",
)
_ABSTRACT_HEADINGS = ("abstract", "аннотация", "реферат", "summary")
_MATH_MARKERS = (
    "\\frac", "\\sqrt", "\\sum", "\\int",
    "√", "∑", "∫", "≤", "≥", "≈", "±",
)
_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё]{2,}")


def _looks_like_formula(text: str) -> bool:
    stripped = text.strip()
    if not stripped or len(stripped) > 200:
        return False
    if not any(m in stripped for m in _MATH_MARKERS):
        return False
    # Математический маркер есть, а обычных слов мало — похоже на формулу.
    return len(_WORD_RE.findall(stripped)) <= 4


def _looks_like_table(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if "\t" in stripped:
        return True
    return stripped.count("|") >= 3


def classify_chunk(text: str, headings: tuple[str, ...] = ()) -> str:
    heading_text = " ".join(h.lower() for h in headings)
    if any(h in heading_text for h in _REFERENCES_HEADINGS):
        return "references"
    if any(h in heading_text for h in _ABSTRACT_HEADINGS):
        return "abstract"
    if _looks_like_formula(text):
        return "formula"
    if _looks_like_table(text):
        return "table"
    return "text"
