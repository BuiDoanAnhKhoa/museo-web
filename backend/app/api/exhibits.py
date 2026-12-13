from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import unquote, urlsplit

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.catalog import Limit, Offset, get_or_404
from app.core.security import require_admin
from app.db.session import get_session
from app.models.catalog import AdminAuditLog, Asset, Exhibit, ExhibitAsset, Topic
from app.schemas.catalog import (
    AuditLogOut,
    ExhibitCreate,
    ExhibitOut,
    ExhibitPatch,
    Page,
    QrResult,
    TopicAdminPatch,
    TopicOut,
)
from app.services.exhibits import exhibit_output, write_exhibit
from app.services.navigation import find_checkpoint
from app.services.rag.health import cached_rag_index_integrity

router = APIRouter()
admin_router = APIRouter(prefix="/admin", tags=["Admin"], dependencies=[Depends(require_admin)])
DB = Annotated[Session, Depends(get_session)]


def _clean_header(val: str | None, fallback: str, max_len: int = 120) -> str:
    cleaned = unquote(val or "").strip()
    return cleaned[:max_len] if cleaned else fallback


def record_audit(
    db: Session,
    *,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    source: str,
    summary: str,
) -> AdminAuditLog:
    latest_ver = db.scalar(
        select(func.max(AdminAuditLog.version)).where(
            AdminAuditLog.entity_type == entity_type,
            AdminAuditLog.entity_id == entity_id,
        )
    )
    entry = AdminAuditLog(
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        version=(latest_ver or 0) + 1,
        source=source,
        summary=summary,
        created_at=datetime.now(timezone.utc),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def exhibit_page(db, statement, limit, offset):
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = db.scalars(statement.order_by(Exhibit.id).limit(limit).offset(offset)).all()
    return {"items": [exhibit_output(db, row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/exhibits", response_model=Page[ExhibitOut], tags=["Exhibits"])
def list_exhibits(db: DB, topic_id: str | None = None, q: Annotated[str | None, Query(max_length=200)] = None,
                  limit: Limit = 20, offset: Offset = 0):
    statement = select(Exhibit).where(Exhibit.is_published.is_(True))
    if topic_id:
        statement = statement.where(Exhibit.topic_id == topic_id)
    if q:
        statement = statement.where(Exhibit.name.ilike(f"%{q}%"))
    return exhibit_page(db, statement, limit, offset)


@router.get("/exhibits/{exhibit_id}", response_model=ExhibitOut, tags=["Exhibits"])
def get_exhibit(exhibit_id: str, db: DB):
    exhibit = get_or_404(db, Exhibit, exhibit_id)
    if not exhibit.is_published:
        raise HTTPException(404, "Not found")
    return exhibit_output(db, exhibit)


@router.get("/qr/resolve", response_model=QrResult, tags=["QR"])
def resolve_qr(db: DB, value: Annotated[str, Query(min_length=1, max_length=2048)]):
    try:
        parsed = urlsplit(value.strip())
    except ValueError:
        raise HTTPException(400, "Invalid QR payload")

    kind: str | None = None
    raw_id: str | None = None
    if parsed.scheme in {"museum", "museum-demo"}:
        parts = parsed.path.split("/")
        if (parsed.netloc in {"topic", "exhibit", "checkpoint"} and not parsed.query and not parsed.fragment
                and len(parts) == 2 and not parts[0] and parts[1]):
            kind, raw_id = parsed.netloc, parts[1]
    elif parsed.scheme in {"http", "https"} and parsed.netloc:
        segments = [seg for seg in parsed.path.split("/") if seg]
        if len(segments) == 2 and segments[0].lower() in {"topic", "topics", "exhibit", "exhibits", "checkpoint", "checkpoints"}:
            seg0 = segments[0].lower()
            if seg0.startswith("topic"):
                kind = "topic"
            elif seg0.startswith("exhibit"):
                kind = "exhibit"
            else:
                kind = "checkpoint"
            raw_id = segments[1]

    if (not kind or not raw_id
            or not all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-" for c in raw_id)):
        raise HTTPException(400, "Expected museum://topic/ID, museum://exhibit/ID, museum://checkpoint/ID, or https://<host>/topics/ID")

    identifier = raw_id.upper()
    if kind == "topic":
        get_or_404(db, Topic, identifier)
        detail_url = f"/api/v1/topics/{identifier}"
    elif kind == "checkpoint":
        if find_checkpoint(identifier) is None:
            raise HTTPException(404, "Not found")
        detail_url = f"/api/v1/navigation/route?from_id={identifier}&to_id=CP03"
    else:
        exhibit = get_or_404(db, Exhibit, identifier)
        if not exhibit.is_published:
            raise HTTPException(404, "Not found")
        detail_url = f"/api/v1/exhibits/{identifier}"
    return {"kind": kind, "id": identifier, "detail_url": detail_url}


@admin_router.get("/overview")
def admin_overview(db: DB, request: Request):
    def count_by_status(model):
        rows = db.execute(select(model.review_status, func.count()).group_by(model.review_status)).all()
        counts = {status: count for status, count in rows}
        return {"total": sum(counts.values()), "by_status": counts}

    exhibits_published = db.scalar(select(func.count()).select_from(Exhibit).where(Exhibit.is_published.is_(True))) or 0
    audit_total = db.scalar(select(func.count()).select_from(AdminAuditLog)) or 0
    rag_status = cached_rag_index_integrity(str(request.app.state.settings.dataset_dir))
    return {
        "topics": count_by_status(Topic),
        "assets": count_by_status(Asset),
        "exhibits": {**count_by_status(Exhibit), "published": exhibits_published},
        "audit_logs_total": audit_total,
        "rag_index": rag_status,
    }


@admin_router.get("/topics", response_model=Page[TopicOut])
def admin_list_topics(
    db: DB,
    review_status: str | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    stmt = select(Topic)
    if review_status:
        stmt = stmt.where(Topic.review_status == review_status)
    if q:
        stmt = stmt.where(Topic.title.ilike(f"%{q}%") | Topic.id.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = db.scalars(stmt.order_by(Topic.catalog_number).limit(limit).offset(offset)).all()
    return {"items": [TopicOut.model_validate(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@admin_router.patch("/topics/{topic_id}", response_model=TopicOut)
def admin_update_topic(
    topic_id: str,
    data: TopicAdminPatch,
    db: DB,
    x_admin_actor: Annotated[str | None, Header(alias="X-Admin-Actor")] = None,
    x_admin_source: Annotated[str | None, Header(alias="X-Admin-Source")] = None,
):
    topic = get_or_404(db, Topic, topic_id)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Không có trường nào cần cập nhật")
    changed_fields = []
    for key, val in changes.items():
        if getattr(topic, key) != val:
            setattr(topic, key, val)
            changed_fields.append(f"{key}={val if key == 'review_status' else 'updated'}")
    db.commit()
    db.refresh(topic)
    record_audit(
        db,
        actor=_clean_header(x_admin_actor, "admin"),
        action="update",
        entity_type="topic",
        entity_id=topic.id,
        source=_clean_header(x_admin_source, "admin_console"),
        summary=", ".join(changed_fields) or "no-op",
    )
    return TopicOut.model_validate(topic)


@admin_router.get("/exhibits", response_model=Page[ExhibitOut])
def admin_list(db: DB, limit: Limit = 20, offset: Offset = 0):
    return exhibit_page(db, select(Exhibit), limit, offset)


@admin_router.post("/exhibits", response_model=ExhibitOut, status_code=201)
def create_exhibit(
    data: ExhibitCreate,
    db: DB,
    x_admin_actor: Annotated[str | None, Header(alias="X-Admin-Actor")] = None,
    x_admin_source: Annotated[str | None, Header(alias="X-Admin-Source")] = None,
):
    exhibit = write_exhibit(db, data)
    record_audit(
        db,
        actor=_clean_header(x_admin_actor, "admin"),
        action="create",
        entity_type="exhibit",
        entity_id=exhibit.id,
        source=_clean_header(x_admin_source, "admin_api"),
        summary=f"Created exhibit '{exhibit.name}' (topic={exhibit.topic_id}, status={exhibit.review_status}, published={exhibit.is_published})",
    )
    return exhibit_output(db, exhibit)


@admin_router.patch("/exhibits/{exhibit_id}", response_model=ExhibitOut)
def update_exhibit(
    exhibit_id: str,
    data: ExhibitPatch,
    db: DB,
    x_admin_actor: Annotated[str | None, Header(alias="X-Admin-Actor")] = None,
    x_admin_source: Annotated[str | None, Header(alias="X-Admin-Source")] = None,
):
    exhibit = get_or_404(db, Exhibit, exhibit_id)
    current = {column.name: getattr(exhibit, column.name) for column in Exhibit.__table__.columns if column.name != "updated_at"}
    current["asset_ids"] = list(db.scalars(select(ExhibitAsset.asset_id).where(ExhibitAsset.exhibit_id == exhibit_id)
                                          .order_by(ExhibitAsset.sort_order)))
    patch_dict = data.model_dump(exclude_unset=True)
    current.update(patch_dict)
    try:
        merged = ExhibitCreate.model_validate(current)
    except ValidationError as error:
        raise HTTPException(422, error.errors(include_context=False))
    updated = write_exhibit(db, merged, exhibit)
    record_audit(
        db,
        actor=_clean_header(x_admin_actor, "admin"),
        action="update",
        entity_type="exhibit",
        entity_id=updated.id,
        source=_clean_header(x_admin_source, "admin_api"),
        summary=f"Updated fields [{', '.join(sorted(patch_dict.keys()))}] (status={updated.review_status}, published={updated.is_published})",
    )
    return exhibit_output(db, updated)


@admin_router.get("/audit-logs", response_model=Page[AuditLogOut])
def admin_audit_logs(db: DB, entity_type: str | None = None, limit: Limit = 30, offset: Offset = 0):
    stmt = select(AdminAuditLog)
    if entity_type:
        stmt = stmt.where(AdminAuditLog.entity_type == entity_type)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = db.scalars(stmt.order_by(AdminAuditLog.id.desc()).limit(limit).offset(offset)).all()
    return {"items": [AuditLogOut.model_validate(r) for r in rows], "total": total, "limit": limit, "offset": offset}
