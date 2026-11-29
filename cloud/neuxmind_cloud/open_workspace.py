"""The records applications share with the open platform (issue #94, docs/OPEN_PLATFORM.md).

Tasks, applications, runs, simulations, models, training data and usage live in the desktop
application, on its owner's computer. An owner who wants third parties to read them switches sharing
on there; the application then sends a summary of each record here, and third parties read them
with an API key that carries ``workspace:read``. Nothing here is ever sent back to an application and
nothing here changes what a robot does: it is a copy to read.

* ``PUT /workspace/records/{kind}`` ``{installation, reset?, records: [{id, title?, status?, task_id?,
  updated_at?, data?}]}`` -- a login session (or a key) with ``workspace:write`` and a verified e-mail
  address. ``reset: true`` first forgets what this installation sent of that kind before, so that a
  list longer than one request goes up as ``reset`` + further parts and a deleted record disappears.
* ``GET /workspace/records`` -- what the organisation shares: kinds, counts, last sync.
* ``DELETE /workspace/records?installation=`` -- forget what the caller's installation(s) sent.
* ``GET /open/workspace[/{kind}[/{record_id}]]`` -- for third parties, API key only.
"""
from __future__ import annotations

import json
import re

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import audit
from .auth import Principal
from .db import advisory_lock
from .errors import bad_request, conflict, forbidden, not_found
from .models import now as _now
from .open_catalog import WORKSPACE_KINDS
from .open_models import WorkspaceRecord

READ, WRITE = "workspace:read", "workspace:write"
KINDS = tuple(kind for kind, _ in WORKSPACE_KINDS)
TITLES = dict(WORKSPACE_KINDS)
MAX_RECORDS_PER_REQUEST = 500
MAX_RECORDS_PER_KIND = 5000          # per organisation and kind, over all installations
MAX_DATA_BYTES = 16 * 1024
MAX_DEPTH = 8
DEFAULT_PAGE, MAX_PAGE = 50, 200
_INSTALLATION = re.compile(r"[A-Za-z0-9_-]{8,64}")
_RECORD_ID = re.compile(r"[A-Za-z0-9_.:@-]{1,100}")
_CURSOR = re.compile(r"(\d{1,12}(?:\.\d{1,9})?)~(wsr_[0-9a-f]{20})")
clock = _now


def now() -> float:
    return clock()


# ---------------------------------------------------------------- who
def reader(p: Principal, scope: str) -> Principal:
    """A third party: an API key that carries ``scope``. A login session is not a third party."""
    p.require(scope)
    if p.kind != "api_key":
        raise forbidden(f"开放平台只接受带 {scope} 的 API Key，不接受登录会话", code="api_key_required")
    return p


def _writer(p: Principal) -> Principal:
    p.require(WRITE)
    if not p.user.email_verified:
        raise forbidden("请先验证邮箱（POST /auth/verify-email）", code="email_unverified")
    return p


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise not_found(f"没有这个种类；可用的有 {' / '.join(KINDS)}", code="workspace_kind_unknown")
    return kind


# ---------------------------------------------------------------- what one record may be
def _depth(value, level: int = 1) -> int:
    if level > MAX_DEPTH + 1:
        return level
    if isinstance(value, dict):
        return max([level, *(_depth(item, level + 1) for item in value.values())])
    if isinstance(value, list):
        return max([level, *(_depth(item, level + 1) for item in value)])
    return level


def _text(value, limit: int, name: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"{name} 须为文字")
    return value.strip()[:limit]


def _record(item) -> dict:
    """One record of a request, checked; raises ``ValueError`` with what is wrong."""
    if not isinstance(item, dict):
        raise ValueError("每条记录须为对象 {id, title?, status?, task_id?, updated_at?, data?}")
    record_id = item.get("id")
    if not isinstance(record_id, str) or not _RECORD_ID.fullmatch(record_id):
        raise ValueError("id 须为 1–100 个字母、数字或 _ . : @ -")
    task_id = _text(item.get("task_id"), 100, "task_id")
    if task_id and not _RECORD_ID.fullmatch(task_id):
        raise ValueError("task_id 须为 1–100 个字母、数字或 _ . : @ -")
    updated_at = item.get("updated_at")
    if updated_at is not None and (isinstance(updated_at, bool) or not isinstance(updated_at, (int, float))
                                   or not 0 <= updated_at < 1e11):
        raise ValueError("updated_at 须为以秒计的时间")
    data = item.get("data", {})
    if not isinstance(data, dict):
        raise ValueError("data 须为对象")
    try:
        text = json.dumps(data, ensure_ascii=False, allow_nan=False)
        text.encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise ValueError("data 须为可以保存的 JSON") from None
    if len(text.encode("utf-8")) > MAX_DATA_BYTES or "\\u0000" in text or _depth(data) > MAX_DEPTH:
        raise ValueError(f"data 过大（上限 {MAX_DATA_BYTES} 字节、{MAX_DEPTH} 层）或含有空字符")
    return {"record_id": record_id, "title": _text(item.get("title"), 200, "title"),
            "status": _text(item.get("status"), 40, "status"), "task_id": task_id,
            "updated_at": None if updated_at is None else float(updated_at), "data": data}


def _request(payload) -> tuple[str, bool, list[dict]]:
    if not isinstance(payload, dict):
        raise bad_request("请求须为对象 {installation, reset?, records}")
    installation, reset, records = payload.get("installation"), payload.get("reset", False), payload.get("records")
    if not isinstance(installation, str) or not _INSTALLATION.fullmatch(installation):
        raise bad_request("installation 须为 8–64 个字母、数字或 _ -")
    if not isinstance(reset, bool):
        raise bad_request("reset 须为 true 或 false")
    if not isinstance(records, list) or len(records) > MAX_RECORDS_PER_REQUEST:
        raise bad_request(f"records 须为列表，一次最多 {MAX_RECORDS_PER_REQUEST} 条")
    cleaned, seen = [], set()
    for index, item in enumerate(records):
        try:
            record = _record(item)
        except ValueError as problem:
            raise bad_request(f"第 {index + 1} 条记录：{problem}", code="invalid_record") from None
        if record["record_id"] in seen:
            raise bad_request(f"第 {index + 1} 条记录：id 重复", code="invalid_record")
        seen.add(record["record_id"])
        cleaned.append(record)
    return installation, reset, cleaned


# ---------------------------------------------------------------- an application shares
def _source(p: Principal, installation: str) -> str:
    return f"{p.user.id}:{installation}"


def sync(session: Session, p: Principal, kind: str, payload, ip: str = "") -> dict:
    """``PUT /workspace/records/{kind}``: keep what the installation sent, replacing what it sent before."""
    _writer(p)
    kind = _kind(kind)
    installation, reset, records = _request(payload)
    source, at = _source(p, installation), now()
    advisory_lock(session, f"workspace:{p.org_id}:{kind}")
    mine = (WorkspaceRecord.org_id == p.org_id, WorkspaceRecord.source == source, WorkspaceRecord.kind == kind)
    removed = 0
    if reset:
        removed = session.execute(delete(WorkspaceRecord).where(*mine)).rowcount or 0
        existing = {}
    else:
        ids = [record["record_id"] for record in records]
        existing = {row.record_id: row for row in session.execute(
            select(WorkspaceRecord).where(*mine, WorkspaceRecord.record_id.in_(ids))).scalars()} if ids else {}
    held = session.execute(select(func.count()).select_from(WorkspaceRecord).where(
        WorkspaceRecord.org_id == p.org_id, WorkspaceRecord.kind == kind)).scalar_one()
    added = sum(1 for record in records if record["record_id"] not in existing)
    if held + added > MAX_RECORDS_PER_KIND:
        raise conflict(f"这个种类最多保存 {MAX_RECORDS_PER_KIND} 条记录", code="workspace_full")
    for record in records:
        # Six decimals: a time that reads back from a page cursor exactly as it was stored.
        fields = {**record, "updated_at": round(at if record["updated_at"] is None else record["updated_at"], 6), "synced_at": at}
        row = existing.get(record["record_id"])
        if row is None:
            session.add(WorkspaceRecord(org_id=p.org_id, source=source, kind=kind, **fields))
        else:
            for name, value in fields.items():
                setattr(row, name, value)
    if reset:        # one entry per replaced list, not per part: what was shared, never the records themselves
        audit.record(session, "workspace.sync", p.actor, org_id=p.org_id, target=kind, ip=ip,
                     detail={"installation": installation, "records": len(records), "replaced": removed})
    return {"kind": kind, "received": len(records), "replaced": removed, "synced_at": at}


def forget(session: Session, p: Principal, installation: str | None = None, ip: str = "") -> dict:
    """``DELETE /workspace/records``: forget what the caller's installations (or the one named) sent."""
    _writer(p)
    if installation is not None and not _INSTALLATION.fullmatch(installation):
        raise bad_request("installation 须为 8–64 个字母、数字或 _ -")
    mine = WorkspaceRecord.source == _source(p, installation) if installation is not None \
        else WorkspaceRecord.source.startswith(f"{p.user.id}:", autoescape=True)
    removed = session.execute(delete(WorkspaceRecord).where(WorkspaceRecord.org_id == p.org_id, mine)).rowcount or 0
    audit.record(session, "workspace.forget", p.actor, org_id=p.org_id, ip=ip,
                 detail={"installation": installation or "", "records": removed})
    return {"removed": removed}


# ---------------------------------------------------------------- reading
def record_view(row: WorkspaceRecord) -> dict:
    return {"id": row.record_id, "kind": row.kind, "title": row.title, "status": row.status,
            "task_id": row.task_id or None, "updated_at": row.updated_at, "synced_at": row.synced_at, "data": row.data or {}}


def _summary(session: Session, org_id: str) -> dict:
    rows = session.execute(select(WorkspaceRecord.kind, func.count(), func.max(WorkspaceRecord.synced_at))
                           .where(WorkspaceRecord.org_id == org_id).group_by(WorkspaceRecord.kind)).all()
    found = {kind: (int(count), last) for kind, count, last in rows}
    kinds = [{"kind": kind, "title": TITLES[kind], "records": found.get(kind, (0, None))[0],
              "synced_at": found.get(kind, (0, None))[1]} for kind in KINDS]
    times = [entry["synced_at"] for entry in kinds if entry["synced_at"] is not None]
    return {"kinds": kinds, "records": sum(entry["records"] for entry in kinds),
            "synced_at": max(times) if times else None}


def shared(session: Session, p: Principal) -> dict:
    """``GET /workspace/records``: what the organisation shares (for the application's own page)."""
    p.require(READ)
    return _summary(session, p.org_id)


def summary(session: Session, p: Principal) -> dict:
    """``GET /open/workspace``."""
    reader(p, READ)
    return _summary(session, p.org_id)


def _page_size(limit: str | None) -> int:
    try:
        size = DEFAULT_PAGE if limit is None else int(limit)
    except ValueError:
        size = 0
    if not 1 <= size <= MAX_PAGE:
        raise bad_request(f"limit 须为 1–{MAX_PAGE}")
    return size


def list_records(session: Session, p: Principal, kind: str, *, task_id: str | None = None, status: str | None = None,
                 limit: str | None = None, before: str | None = None) -> dict:
    """``GET /open/workspace/{kind}``: newest change first; ``before`` is ``next_before`` of the previous page."""
    reader(p, READ)
    kind = _kind(kind)
    size = _page_size(limit)
    for name, value, pattern in (("task_id", task_id, _RECORD_ID), ("status", status, re.compile(r"[^\x00]{1,40}"))):
        if value is not None and not pattern.fullmatch(value):
            raise bad_request(f"{name} 的写法不对")
    cursor = None if before is None else _CURSOR.fullmatch(before)
    if before is not None and cursor is None:
        raise bad_request("before 须为上一页返回的 next_before")
    query = select(WorkspaceRecord).where(WorkspaceRecord.org_id == p.org_id, WorkspaceRecord.kind == kind)
    if task_id is not None:
        query = query.where(WorkspaceRecord.task_id == task_id)
    if status is not None:
        query = query.where(WorkspaceRecord.status == status)
    if cursor is not None:
        at, last_id = float(cursor.group(1)), cursor.group(2)
        query = query.where((WorkspaceRecord.updated_at < at)
                            | ((WorkspaceRecord.updated_at == at) & (WorkspaceRecord.id < last_id)))
    rows = session.execute(query.order_by(WorkspaceRecord.updated_at.desc(), WorkspaceRecord.id.desc())
                           .limit(size + 1)).scalars().all()
    page, more = rows[:size], len(rows) > size
    return {"kind": kind, "records": [record_view(row) for row in page], "more": more,
            "next_before": f"{page[-1].updated_at:.6f}~{page[-1].id}" if more else None}


def get_record(session: Session, p: Principal, kind: str, record_id: str) -> dict:
    """``GET /open/workspace/{kind}/{record_id}``; of two installations that share the same id, the newer."""
    reader(p, READ)
    kind = _kind(kind)
    row = None
    if _RECORD_ID.fullmatch(record_id):
        row = session.execute(select(WorkspaceRecord).where(
            WorkspaceRecord.org_id == p.org_id, WorkspaceRecord.kind == kind, WorkspaceRecord.record_id == record_id)
            .order_by(WorkspaceRecord.updated_at.desc(), WorkspaceRecord.id.desc()).limit(1)).scalar_one_or_none()
    if row is None:
        raise not_found("没有这条记录（它没有被共享，或不属于本组织）", code="workspace_record_not_found")
    return {"record": record_view(row)}
