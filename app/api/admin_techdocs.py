from __future__ import annotations

"""Админский роутер технического корпуса (PDF-статьи).

Отдельный контур от пользовательского `/v1/platform/rags/*`:
- порт 8012, токен `X-Internal-Admin-Token` (require_internal_admin);
- один системный набор `kind='technical'`, `visibility='shared'`;
- целевой индекс `techdocs-v1` (алиас `techdocs`), не `kb-v2`;
- запись — только здесь; пользовательские ручки этот набор не видят и не
  могут менять (get_rag_for_write ограничивает админа техническим корпусом).
"""

import uuid

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bucket_import import Rejected, Selection, content_hash_for, drop_known, select
from app.config import settings
from app.db import Document, ImportBatch, RagSet, get_session, repo
from app.deps import require_internal_admin
from app.schemas.rags import (
    AcceptedDocument,
    BatchOut,
    DocumentAccepted,
    DocumentOut,
    DocumentsFromBucketIn,
    DocumentsFromBucketOut,
    RejectedDocument,
    UploadAccepted,
)
from app.search import TECHDOCS_INDEX_BODY, OpenSearchLoader
from app.state import state
from app.storage import ObjectStorage, RemoteObject, document_key, stream_upload
from app.tasks.conn import ingest_queue, maintenance_queue
from app.tasks.jobs import expand_archive, ingest_document, purge_document

router = APIRouter(
    prefix="/admin/techdocs", tags=["admin-techdocs"],
    dependencies=[Depends(require_internal_admin)],
)


class TechCorpusInfo(BaseModel):
    rag_id: uuid.UUID
    index_name: str
    alias: str


class TechConfigPatch(BaseModel):
    prompt: str | None = Field(
        default=None, max_length=settings.rag_prompt_max_chars)
    temperature: float | None = Field(default=None, ge=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=1, le=settings.rag_top_k_max)
    score_threshold: float | None = Field(default=None, ge=0.0, le=1.0)


class TechStatus(BaseModel):
    initialized: bool
    rag_id: uuid.UUID | None = None
    index_name: str | None = None
    status: str | None = None
    total: int = 0
    ready: int = 0
    failed: int = 0
    empty: int = 0
    pending: int = 0
    chunks: int = 0
    has_pending: bool = False


class ReindexAccepted(BaseModel):
    rag_id: uuid.UUID
    queued: int


class SyncRequest(BaseModel):
    bucket: str = Field(min_length=1, max_length=255)
    prefix: str = Field(default="", max_length=1024)
    recursive: bool = True
    delete_missing: bool = False
    dry_run: bool = False
    extensions: list[str] = Field(default_factory=list, max_length=32)


class SyncReport(BaseModel):
    rag_id: uuid.UUID
    dry_run: bool
    added: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)
    deleted: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    duplicates: list[str] = Field(default_factory=list)
    rejected: list[RejectedDocument] = Field(default_factory=list)


async def _tech_rag(session: AsyncSession) -> RagSet:
    rag = await repo.get_technical_rag(session)
    if rag is None:
        raise HTTPException(
            status_code=409,
            detail="Технический корпус не инициализирован — "
                   "вызовите POST /admin/techdocs/init",
        )
    return rag


async def _ensure_index() -> None:
    """Создать индекс techdocs-v1 и алиас techdocs (идемпотентно)."""
    loader = OpenSearchLoader(state.os_client, settings.techdocs_index_name)
    await loader.ensure_index(TECHDOCS_INDEX_BODY)
    if not await state.os_client.indices.exists_alias(
        name=settings.techdocs_alias
    ):
        await state.os_client.indices.put_alias(
            index=settings.techdocs_index_name, name=settings.techdocs_alias
        )


def diff_sync(
    remote: dict[str, str],
    current: dict[str, str],
    delete_missing: bool,
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Сравнить S3-объекты (logical_key -> content_hash) с корпусом.

    Возвращает (added, updated, deleted, skipped) как списки logical_key.
    """
    added: list[str] = []
    updated: list[str] = []
    skipped: list[str] = []
    for key, new_hash in remote.items():
        if key not in current:
            added.append(key)
        elif current[key] == new_hash:
            skipped.append(key)
        else:
            updated.append(key)
    deleted = [k for k in current if k not in remote] if delete_missing else []
    return added, updated, deleted, skipped


async def ensure_tech_corpus(session: AsyncSession) -> RagSet:
    """Создать/проверить системный набор и индекс технического корпуса.

    Идемпотентно. UUID берётся из конфига (INGEST_TECH_RAG_ID) и должен
    совпадать с TECH_RAG_ID в tech_rag. Вызывается и при старте (lifespan),
    и ручкой POST /admin/techdocs/init.
    """
    rag = await repo.get_technical_rag(session)
    if rag is None:
        rag_id = settings.tech_rag_id
        if rag_id is None:
            raise RuntimeError(
                "INGEST_TECH_RAG_ID не задан: технический корпус нельзя "
                "инициализировать. Сгенерируйте UUID (uuidgen) и зафиксируйте "
                "его в конфиге.")
        owner_id = settings.tech_owner_id or uuid.UUID(int=0)
        rag = RagSet(
            id=rag_id,
            owner_id=owner_id,
            name="Технические статьи",
            kind="technical",
            visibility="shared",
            index_name=settings.techdocs_index_name,
        )
        session.add(rag)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            rag = await repo.get_technical_rag(session)
            if rag is None:
                raise HTTPException(
                    status_code=500, detail="Не удалось создать технический набор"
                )
        await session.refresh(rag)

    await _ensure_index()
    return rag


@router.post("/init", response_model=TechCorpusInfo, status_code=status.HTTP_200_OK)
async def init(session: AsyncSession = Depends(get_session)) -> TechCorpusInfo:
    """Идемпотентная инициализация технического корпуса (обычно уже выполнена
    при старте — см. ensure_tech_corpus)."""
    rag = await ensure_tech_corpus(session)
    return TechCorpusInfo(
        rag_id=rag.id,
        index_name=settings.techdocs_index_name,
        alias=settings.techdocs_alias,
    )


@router.post(
    "/documents",
    response_model=UploadAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_documents(
    files: list[UploadFile] = File(...),
    session: AsyncSession = Depends(get_session),
) -> UploadAccepted:
    """Загрузить PDF-статьи. Объект -> строка -> задача, порядок фиксирован."""
    rag = await _tech_rag(session)
    storage = ObjectStorage()
    limit = settings.max_upload_mb * 1024 * 1024
    used = await repo.total_bytes(session, rag.id)

    accepted: list[DocumentAccepted] = []
    for file in files:
        if not file.filename:
            raise HTTPException(status_code=400, detail="Файл без имени")
        suffix = "." + \
            file.filename.rsplit(
                ".", 1)[-1].lower() if "." in file.filename else ""
        if suffix not in settings.allowed_suffixes:
            raise HTTPException(
                status_code=415,
                detail=f"Расширение {suffix or '<нет>'} не поддерживается",
            )

        document_id = uuid.uuid4()
        key = document_key(str(rag.id), str(document_id), file.filename)

        async def _chunks(upload: UploadFile = file):
            while chunk := await upload.read(1024 * 1024):
                yield chunk

        try:
            stored = await stream_upload(
                storage, settings.s3_bucket_docs, key, _chunks(), limit_bytes=limit
            )
        except ValueError as exc:
            raise HTTPException(status_code=413, detail=str(exc))

        used += stored.size_bytes
        if used > settings.rag_max_bytes_per_set:
            storage.delete(settings.s3_bucket_docs, key)
            raise HTTPException(status_code=413, detail="Превышен размер набора")

        existing = await repo.find_by_hash(session, rag.id, stored.content_hash)
        if existing is not None:
            storage.delete(settings.s3_bucket_docs, key)
            accepted.append(
                DocumentAccepted(
                    id=existing.id,
                    filename=existing.filename,
                    status=existing.status,
                    duplicate_of=existing.id,
                )
            )
            continue

        session.add(
            Document(
                id=document_id,
                rag_id=rag.id,
                filename=file.filename,
                size_bytes=stored.size_bytes,
                content_hash=stored.content_hash,
                storage_key=key,
                origin="upload",
            )
        )
        await session.commit()

        job = ingest_queue().enqueue(ingest_document, str(document_id))
        await repo.record_job(session, document_id, job.id)
        await session.commit()

        accepted.append(
            DocumentAccepted(
                id=document_id, filename=file.filename, status="pending"
            )
        )

    return UploadAccepted(documents=accepted)


@router.post(
    "/imports/archive",
    response_model=BatchOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def import_archive(
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> ImportBatch:
    """Bulk-zip с PDF: кладётся в staging и разворачивается воркером."""
    rag = await _tech_rag(session)
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=415, detail="Поддерживается только zip")

    batch = ImportBatch(rag_id=rag.id, kind="archive")
    session.add(batch)
    await session.commit()
    await session.refresh(batch)

    staging_key = f"archives/{rag.id}/{batch.id}.zip"

    async def _chunks():
        while chunk := await file.read(1024 * 1024):
            yield chunk

    try:
        await stream_upload(
            ObjectStorage(),
            settings.s3_bucket_staging,
            staging_key,
            _chunks(),
            limit_bytes=settings.archive_max_uncompressed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc))

    maintenance_queue().enqueue(expand_archive, str(batch.id), staging_key)
    return batch


@router.post(
    "/documents/from-bucket",
    response_model=DocumentsFromBucketOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def add_documents_from_bucket(
    payload: DocumentsFromBucketIn,
    session: AsyncSession = Depends(get_session),
) -> DocumentsFromBucketOut:
    """Импорт PDF из существующего бакета (source_bucket, без копирования)."""
    rag = await _tech_rag(session)
    storage = ObjectStorage()
    if not storage.bucket_exists(payload.bucket):
        raise HTTPException(status_code=404, detail=f"Бакет {payload.bucket} не найден")

    if payload.keys:
        objects, missing = [], []
        for key in dict.fromkeys(payload.keys):
            obj = storage.head_object(payload.bucket, key)
            if obj is None:
                missing.append(Rejected(key, "объект не найден"))
            else:
                objects.append(obj)
    else:
        objects = storage.list_objects(
            payload.bucket,
            payload.prefix or "",
            recursive=payload.recursive,
            limit=settings.bucket_import_max_files * 2,
        )
        missing = []

    if not objects and not missing:
        raise HTTPException(
            status_code=400,
            detail=f"По запросу в {payload.bucket} нет объектов",
        )

    selection = select(payload.bucket, objects, payload.extensions)
    selection = Selection(
        accepted=selection.accepted, rejected=selection.rejected + missing
    )
    selection = drop_known(
        payload.bucket, selection, await repo.existing_hashes(session, rag.id)
    )

    used = await repo.total_bytes(session, rag.id)
    fitting, oversized = [], []
    for obj in selection.accepted:
        used += obj.size
        if used > settings.rag_max_bytes_per_set:
            oversized.append(Rejected(obj.key, "превышен размер набора"))
        else:
            fitting.append(obj)

    accepted = []
    for obj in fitting:
        document_id = uuid.uuid4()
        session.add(
            Document(
                id=document_id,
                rag_id=rag.id,
                filename=obj.filename,
                size_bytes=obj.size,
                content_hash=content_hash_for(payload.bucket, obj),
                storage_key=obj.key,
                source_bucket=payload.bucket,
                origin="bucket",
            )
        )
        accepted.append(
            AcceptedDocument(document_id=document_id, source_key=obj.key)
        )
    await session.commit()

    for item in accepted:
        job = ingest_queue().enqueue(ingest_document, str(item.document_id))
        await repo.record_job(session, item.document_id, job.id)
    await session.commit()

    counts = await repo.counts_for(session, rag.id)
    return DocumentsFromBucketOut(
        rag_id=rag.id,
        name=rag.name,
        status=counts.status,
        accepted_documents=accepted,
        rejected_documents=[
            RejectedDocument(source_key=r.source_key, reason=r.reason)
            for r in selection.rejected + oversized
        ],
    )


@router.get("/documents", response_model=list[DocumentOut])
async def list_documents(
    session: AsyncSession = Depends(get_session),
) -> list[Document]:
    rag = await _tech_rag(session)
    return await repo.list_documents(session, rag.id)


@router.delete(
    "/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_document(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Response:
    rag = await _tech_rag(session)
    document = await repo.get_document(session, rag.id, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Документ не найден")
    storage_key = document.storage_key
    source_bucket = document.source_bucket
    await session.delete(document)
    await session.commit()
    maintenance_queue().enqueue(
        purge_document, str(rag.id), str(document_id), storage_key, source_bucket
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/config", response_model=TechCorpusInfo)
async def patch_config(
    payload: TechConfigPatch,
    session: AsyncSession = Depends(get_session),
) -> TechCorpusInfo:
    rag = await _tech_rag(session)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(rag, field, value)
    await session.commit()
    await session.refresh(rag)
    return TechCorpusInfo(
        rag_id=rag.id,
        index_name=rag.index_name,
        alias=settings.techdocs_alias,
    )


@router.get("/status", response_model=TechStatus)
async def get_status(session: AsyncSession = Depends(get_session)) -> TechStatus:
    rag = await repo.get_technical_rag(session)
    if rag is None:
        return TechStatus(initialized=False)
    counts = await repo.counts_for(session, rag.id)
    return TechStatus(
        initialized=True,
        rag_id=rag.id,
        index_name=rag.index_name,
        status=counts.status,
        total=counts.total,
        ready=counts.ready,
        failed=counts.failed,
        empty=counts.empty,
        pending=counts.pending,
        chunks=counts.chunks,
        has_pending=counts.has_pending,
    )


@router.post("/reindex", response_model=ReindexAccepted, status_code=status.HTTP_202_ACCEPTED)
async def reindex_all(
    session: AsyncSession = Depends(get_session),
) -> ReindexAccepted:
    """Переиндексировать весь корпус (детерминированные _id перезапишут чанки)."""
    rag = await _tech_rag(session)
    documents = await repo.list_documents(session, rag.id)
    for doc in documents:
        await repo.mark_document(session, doc.id, "pending", chunks_count=0)
    await session.commit()

    for doc in documents:
        job = ingest_queue().enqueue(ingest_document, str(doc.id))
        await repo.record_job(session, doc.id, job.id)
    await session.commit()
    return ReindexAccepted(rag_id=rag.id, queued=len(documents))


@router.post(
    "/documents/{document_id}/reindex",
    status_code=status.HTTP_202_ACCEPTED,
)
async def reindex_document(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Переиндексировать одну статью."""
    rag = await _tech_rag(session)
    document = await repo.get_document(session, rag.id, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Документ не найден")

    await repo.mark_document(session, document_id, "pending", chunks_count=0)
    await session.commit()

    job = ingest_queue().enqueue(ingest_document, str(document_id))
    await repo.record_job(session, document_id, job.id)
    await session.commit()
    return {"document_id": str(document_id), "status": "pending"}


@router.post("/sync", response_model=SyncReport, status_code=status.HTTP_200_OK)
async def sync_corpus(
    payload: SyncRequest,
    session: AsyncSession = Depends(get_session),
) -> SyncReport:
    """Синхронизировать корпус с S3-префиксом по logical_key (объектному ключу).

    add — новый ключ; update — ключ есть, но content_hash изменился (старая
    версия удаляется и заменяется новой); delete — ключа нет в бакете и
    delete_missing=true; skipped — без изменений. dry_run=true ничего не
    меняет, только считает.
    """
    rag = await _tech_rag(session)
    storage = ObjectStorage()
    if not storage.bucket_exists(payload.bucket):
        raise HTTPException(
            status_code=404, detail=f"Бакет {payload.bucket} не найден"
        )

    objects = storage.list_objects(
        payload.bucket, payload.prefix or "",
        recursive=payload.recursive,
        limit=settings.bucket_import_max_files * 2,
    )
    selection = select(payload.bucket, objects, payload.extensions or [".pdf"])

    remote: dict[str, str] = {}
    remote_objects: dict[str, RemoteObject] = {}
    for obj in selection.accepted:
        remote[obj.key] = content_hash_for(payload.bucket, obj)
        remote_objects[obj.key] = obj

    current_docs = await repo.documents_by_logical_key(session, rag.id)
    current = {k: d.content_hash for k, d in current_docs.items()}

    added, updated, deleted, skipped = diff_sync(
        remote, current, payload.delete_missing
    )

    report = SyncReport(rag_id=rag.id, dry_run=payload.dry_run)

    def _rejected() -> list[RejectedDocument]:
        return [
            RejectedDocument(source_key=r.source_key, reason=r.reason)
            for r in selection.rejected
        ]

    if payload.dry_run:
        report.added = added
        report.updated = updated
        report.deleted = deleted
        report.skipped = skipped
        report.rejected = _rejected()
        return report

    new_docs: list[Document] = []
    purge_specs: list[tuple[str, str, str | None]] = []
    duplicates: list[str] = []

    def _new_doc(key: str) -> Document:
        obj = remote_objects[key]
        return Document(
            id=uuid.uuid4(),
            rag_id=rag.id,
            filename=obj.filename,
            size_bytes=obj.size,
            content_hash=remote[key],
            storage_key=obj.key,
            source_bucket=payload.bucket,
            origin="bucket",
            logical_key=key,
        )

    for key in added:
        doc = _new_doc(key)
        dup = await repo.find_by_hash(session, rag.id, doc.content_hash)
        if dup is not None:
            duplicates.append(key)
            continue
        new_docs.append(doc)

    for key in updated:
        old = current_docs[key]
        doc = _new_doc(key)
        dup = await repo.find_by_hash(session, rag.id, doc.content_hash)
        if dup is not None and dup.id != old.id:
            duplicates.append(key)
            continue
        purge_specs.append((str(old.id), old.storage_key, old.source_bucket))
        await session.delete(old)
        new_docs.append(doc)

    for key in deleted:
        old = current_docs[key]
        purge_specs.append((str(old.id), old.storage_key, old.source_bucket))
        await session.delete(old)

    for doc in new_docs:
        session.add(doc)
    await session.commit()

    for doc in new_docs:
        job = ingest_queue().enqueue(ingest_document, str(doc.id))
        await repo.record_job(session, doc.id, job.id)
    await session.commit()

    for doc_id, storage_key, source_bucket in purge_specs:
        maintenance_queue().enqueue(
            purge_document, str(rag.id), doc_id, storage_key, source_bucket
        )

    report.added = [k for k in added if k not in duplicates]
    report.updated = [k for k in updated if k not in duplicates]
    report.deleted = deleted
    report.skipped = skipped
    report.duplicates = duplicates
    report.rejected = _rejected()
    return report
