"""HTTP-клиент docling-serve: parse + structure + chunk на стороне сервиса."""

from .chunk import DoclingChunk
from .classify import classify_chunk
from .client import (
    BaseDoclingClient,
    DoclingError,
    DoclingFileClient,
    DoclingTimeoutError,
    DoclingUrlClient,
)
from .metadata import (
    extract_abstract,
    extract_doi,
    extract_pdf_metadata,
    extract_year,
)
from .options import ChunkingOptions, ConversionOptions

__all__ = [
    "BaseDoclingClient",
    "ChunkingOptions",
    "ConversionOptions",
    "DoclingChunk",
    "DoclingError",
    "DoclingFileClient",
    "DoclingTimeoutError",
    "DoclingUrlClient",
    "classify_chunk",
    "extract_abstract",
    "extract_doi",
    "extract_pdf_metadata",
    "extract_year",
]
