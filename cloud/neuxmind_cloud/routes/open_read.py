"""The open platform, part two (issue #94, docs/OPEN_PLATFORM.md): third parties read every feature.

``router`` adds to ``/open/*`` (the calls of issue #43 stay in :mod:`.open_platform`): the catalogue,
one robot, the skill store, the material library, the records applications share, alerts, usage and
credits -- each for an API key that carries the scope of what it reads, never for a login session,
and only ever of the key's own organisation. The one addition that changes something is publishing a
skill package, which is the skill store's own route under the open platform's address.

``console`` is for the owner's application: what the organisation shares (``/workspace/records``)
and the calls third parties placed (``/skill-calls``), with a login session.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from .. import alerts, ledger, library, library_product, material_parse, open_catalog, open_workspace, skill_calls, skill_store
from ..auth import _throttle
from ..gateway import usage_view
from ..models import UsageRecord
from . import client_ip, ctx, principal

router = APIRouter(prefix="/open")
console = APIRouter()
RATE_WINDOW_SECONDS = 60
CONSOLE_CALL_FIELDS = ("id", "device_id", "skill_id", "version", "status", "progress", "created_by", "created_at",
                       "dispatched_at", "started_at", "finished_at", "cancel_requested")
SKILLS_READ, LIBRARY_READ, ROBOTS, USAGE_READ, WALLET_READ = "skills:read", library.READ, "robots", "usage:read", "wallet:read"


def _count(request: Request, scope: str) -> None:
    """The per-key bound on reading, in a transaction of its own: a read that is then refused (404) counts too."""
    context = ctx(request)
    with context.db.transaction() as s:
        p = open_workspace.reader(principal(request, s), scope)
        _throttle(s, "open_read", p.actor, context.settings.open_read_rate_per_minute, RATE_WINDOW_SECONDS,
                  "读取过于频繁，请稍后再试")


def _reader(request: Request, s, scope: str):
    """The third party behind the request: an API key with ``scope``."""
    return open_workspace.reader(principal(request, s), scope)


@router.get("")
def catalogue():
    """Public: what the open platform offers. No key, nothing of any organisation."""
    return open_catalog.catalog()


# ---------------------------------------------------------------- one robot
@router.get("/robots/{device_id}")
def get_robot(request: Request, device_id: str):
    _count(request, skill_calls.SKILL_INVOKE_SCOPE)
    context = ctx(request)
    with context.db.transaction() as s:
        return skill_calls.get_robot(s, _reader(request, s, skill_calls.SKILL_INVOKE_SCOPE), device_id, context.settings)


# ---------------------------------------------------------------- the skill store
@router.get("/skills")
def list_skills(request: Request):
    _count(request, SKILLS_READ)
    with ctx(request).db.transaction() as s:
        return skill_store.list_skills(s, _reader(request, s, SKILLS_READ))


@router.post("/skills/releases")
def publish_skill(request: Request, payload=Body(...)):
    """``{package, notes?, vendor?, model?}`` → 201 the release, exactly as ``POST /skills/releases``."""
    _count(request, skill_store.WRITE)
    context = ctx(request)
    with context.db.transaction() as s:
        p = _reader(request, s, skill_store.WRITE)
        view, created = skill_store.create_release(s, p, payload, context.settings, ip=client_ip(request))
    return JSONResponse(view, status_code=201 if created else 200)


@router.get("/skills/{skill_id}")
def get_skill(request: Request, skill_id: str):
    _count(request, SKILLS_READ)
    with ctx(request).db.transaction() as s:
        return skill_store.get_skill(s, _reader(request, s, SKILLS_READ), skill_id)


@router.get("/skills/{skill_id}/releases/{version}")
def get_release(request: Request, skill_id: str, version: str):
    _count(request, SKILLS_READ)
    with ctx(request).db.transaction() as s:
        return skill_store.get_release(s, _reader(request, s, SKILLS_READ), skill_id, version)


# ---------------------------------------------------------------- the material library
@router.get("/library/products")
def library_products(request: Request):
    _count(request, LIBRARY_READ)
    with ctx(request).db.transaction() as s:
        return library_product.products(s, _reader(request, s, LIBRARY_READ))


@router.get("/library/materials")
def library_materials(request: Request, body_type: str | None = None, vendor: str | None = None,
                      model: str | None = None, version: str | None = None, kind: str | None = None,
                      format: str | None = None, status: str | None = None, q: str | None = None,
                      limit: int = library.DEFAULT_LIST, offset: int = 0):
    _count(request, LIBRARY_READ)
    filters = {"body_type": body_type, "vendor": vendor, "model": model, "version": version, "kind": kind,
               "format": format, "status": status, "q": q, "limit": limit, "offset": offset}
    with ctx(request).db.transaction() as s:
        return library.list_materials(s, _reader(request, s, LIBRARY_READ), filters)


@router.get("/library/materials/{material_id}")
def library_material(request: Request, material_id: str):
    _count(request, LIBRARY_READ)
    with ctx(request).db.transaction() as s:
        return library.get_material(s, _reader(request, s, LIBRARY_READ), material_id)


@router.get("/library/materials/{material_id}/parse")
def library_material_parse(request: Request, material_id: str):
    _count(request, LIBRARY_READ)
    with ctx(request).db.transaction() as s:
        return material_parse.get_result(s, _reader(request, s, LIBRARY_READ), material_id)


# ---------------------------------------------------------------- what applications share
@router.get("/workspace")
def workspace_summary(request: Request):
    _count(request, open_workspace.READ)
    with ctx(request).db.transaction() as s:
        return open_workspace.summary(s, _reader(request, s, open_workspace.READ))


@router.get("/workspace/{kind}")
def workspace_records(request: Request, kind: str, task_id: str | None = None, status: str | None = None,
                      limit: str | None = None, before: str | None = None):
    _count(request, open_workspace.READ)
    with ctx(request).db.transaction() as s:
        return open_workspace.list_records(s, _reader(request, s, open_workspace.READ), kind, task_id=task_id,
                                           status=status, limit=limit, before=before)


@router.get("/workspace/{kind}/{record_id}")
def workspace_record(request: Request, kind: str, record_id: str):
    _count(request, open_workspace.READ)
    with ctx(request).db.transaction() as s:
        return open_workspace.get_record(s, _reader(request, s, open_workspace.READ), kind, record_id)


# ---------------------------------------------------------------- alerts, usage, credits
@router.get("/alerts")
def list_alerts(request: Request, instance_id: str | None = None, level: str | None = None,
                handled: str | None = None, limit: str | None = None, before: str | None = None):
    _count(request, ROBOTS)
    context = ctx(request)
    with context.db.transaction() as s:
        return alerts.list_alerts(s, _reader(request, s, ROBOTS), context.settings, instance_id=instance_id,
                                  level=level, handled=handled, limit=limit, before=before)


@router.get("/usage")
def usage(request: Request, limit: int = 200, model: str | None = None):
    _count(request, USAGE_READ)
    with ctx(request).db.transaction() as s:
        p = _reader(request, s, USAGE_READ)
        query = select(UsageRecord).where(UsageRecord.org_id == p.org_id)
        if model:
            query = query.where(UsageRecord.model_id == model)
        rows = list(s.execute(query.order_by(UsageRecord.created_at.desc()).limit(min(max(limit, 1), 1000))).scalars())
        return {"usage": [usage_view(r) for r in rows],
                "totals": {"credits": sum(r.credits or 0 for r in rows),
                           "total_tokens": sum(r.total_tokens or 0 for r in rows)}}


@router.get("/wallet")
def wallet(request: Request):
    _count(request, WALLET_READ)
    with ctx(request).db.transaction() as s:
        p = _reader(request, s, WALLET_READ)
        return {"org_id": p.org_id, "unit": "credits", **ledger.balance(s, p.org_id)}


# ---------------------------------------------------------------- for the owner's application
@console.put("/workspace/records/{kind}")
def share_records(request: Request, kind: str, payload=Body(...)):
    with ctx(request).db.transaction() as s:
        return open_workspace.sync(s, principal(request, s), kind, payload, ip=client_ip(request))


@console.get("/workspace/records")
def shared_records(request: Request):
    with ctx(request).db.transaction() as s:
        return open_workspace.shared(s, principal(request, s))


@console.delete("/workspace/records")
def forget_records(request: Request, installation: str | None = None):
    with ctx(request).db.transaction() as s:
        return open_workspace.forget(s, principal(request, s), installation, ip=client_ip(request))


@console.get("/skill-calls")
def console_calls(request: Request, device_id: str | None = None, status: str | None = None, limit: str | None = None,
                  before: str | None = None):
    """The calls third parties placed on the organisation's robots, for a login session with ``skills:read``."""
    context = ctx(request)
    with context.db.transaction() as s:
        answer = skill_calls.list_calls(s, principal(request, s), context.settings, device_id=device_id, status=status,
                                        limit=limit, before=before,
                                        who=lambda p: p.require(SKILLS_READ).require_session())
    # Every role reads this list, a field operator too: what was asked and what came back stays with the third party.
    return {**answer, "calls": [{**{key: call[key] for key in CONSOLE_CALL_FIELDS},
                                 "error": (call["error"] or {}).get("code")} for call in answer["calls"]]}
