from __future__ import annotations


"""Конфигурация сервиса. Префикс INGEST_, файл ingest.env."""

import uuid
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INGEST_", env_file="ingest.env", extra="ignore"
    )

    host: str = "127.0.0.1"
    port: int = 8011
    internal_port: int = 8012
    internal_host: str = "127.0.0.1"

    env: str = "dev"

    # Аутентификация платформенного порта 8011.
    #   token     — проверять X-Internal-Token (секрет master),;
    #   off       — доверять X-User-Id (только локальная разработка/тесты);
    #   assertion — (подписанный X-Master-Assertion), ещё не реализован.
    internal_auth_mode: Literal["off", "token", "assertion"] = "token"

    # Per-agent секрет, которым master доказывает своё авторство
    # (X-Internal-Token). Выдаётся master'ом, хранится только в env/secret.
    # Никогда не попадает в agents.yaml/config/git/логи.
    master_internal_token: str | None = None

    # Пути без внутренней аутентификации. Только liveness, без данных.
    # Точное совпадение (не startswith). ENV-значение — JSON-массив строк.
    public_paths: tuple[str, ...] = ("/health",)

    # Идентификатор агента — для логов и будущего aud в assertion.
    agent_id: str = "rag_ingestion"

    # Аварийный рубильник: разрешить internal_port=0 в prod. Штатно не
    # использовать — тогда /embed и /v1/internal/* просто некому обслуживать.
    allow_internal_on_public: bool = False

    # Токены внутреннего порта 8012. Раздельные намеренно: /admin/* —
    # операторский контур, /embed и /v1/internal/* — сервисный (agentic_rag,
    # собственный воркер). Один общий токен на всё — нельзя.
    internal_admin_token: str | None = None
    internal_service_token: str | None = None

    # Технический корпус PDF-статей (отдельный индекс, общий на отдел).
    # id набора фиксируется в конфиге — его же знает tech_rag (TECH_RAG_ID).
    # Если tech_rag_id не задан, /admin/techdocs/init сгенерирует id и вернёт
    # его в ответе — зафиксируйте его в INGEST_TECH_RAG_ID.
    tech_rag_id: uuid.UUID | None = None
    # Системный владелец набора. Если не задан — all-zero UUID.
    tech_owner_id: uuid.UUID | None = None
    techdocs_index_name: str = "techdocs-v1"
    techdocs_alias: str = "techdocs"

    reload: bool = False
    log_level: str = "info"
    timeout_keep_alive: int = 300

    docling_url: str = "http://localhost:5001"
    docling_api_key: str | None = None

    opensearch_url: str = "http://localhost:9200"
    opensearch_user: str | None = None
    opensearch_password: str | None = None
    index_name: str = "kb-v2"
    opensearch_timeout: float = 60.0
    refresh_after_load: bool = True

    embed_model: str = "BAAI/bge-m3"
    embed_batch_size: int = 16
    embed_max_length: int = 1024
    embed_device: str | None = None

    chunk_max_tokens: int = 768
    ocr_engine: str = "easyocr"
    ocr_lang: str = "ru,en"
    # OCR только для сканов: принудительное распознавание портит текстовые
    # PDF с формулами/таблицами. do_ocr=true + force_ocr=false — docling сам
    # решает по наличию текстового слоя.
    force_ocr: bool = False

    max_upload_mb: int = 200

    database_url: str = "postgresql+asyncpg://rag:rag@localhost:5437/rag_ingest"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    redis_url: str = "redis://localhost:6379/1"
    rq_queue_ingest: str = "ingest"
    rq_queue_maintenance: str = "maintenance"
    rq_job_timeout: int = 3600

    self_url: str = "http://localhost:8012"

    s3_endpoint_url: str = "http://localhost:8333"
    s3_presign_endpoint_url: str | None = None

    docling_transfer: str = "url"
    s3_access_key: str = "rag"
    s3_secret_key: str = "rag"
    s3_region: str = "us-east-1"
    s3_bucket_docs: str = "rag-docs"
    s3_bucket_icons: str = "rag-icons"
    s3_bucket_staging: str = "rag-staging"
    presign_ttl_seconds: int = 3600

    archive_max_entries: int = 2000
    archive_max_uncompressed: int = 5 * 1024**3
    archive_max_ratio: float = 120.0
    archive_max_file_size: int = 200 * 1024**2

    icon_max_bytes: int = 512 * 1024
    icon_size_px: int = 256
    icon_allowed_types: tuple[str, ...] = ("image/png", "image/jpeg", "image/webp")

    rag_default_temperature: float = 0.3
    rag_default_top_k: int = 5
    rag_default_score_threshold: float = 0.0
    rag_top_k_max: int = 10
    rag_prompt_max_chars: int = 4000
    rag_max_sets_per_owner: int = 50

    bucket_import_max_file_size: int = 50 * 1024**2
    bucket_import_max_files: int = 500
    rag_max_bytes_per_set: int = 20 * 1024**3

    embed_concurrency: int = 1
    embed_query_concurrency: int = 2
    embed_query_batch_size: int = 8
    separate_query_embedder: bool = True

    max_pending_jobs: int = 50

    allowed_suffixes: tuple[str, ...] = (
        ".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm",
        ".md", ".txt", ".csv", ".png", ".jpg", ".jpeg", ".tiff",
    )


settings = Settings()