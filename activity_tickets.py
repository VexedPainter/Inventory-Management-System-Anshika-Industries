"""
activity_tickets.py
===================
Shared helper for linked operational activity tickets across Storekeeper (SK),
Manager (MG), and Admin (AD), with monotonic daily ticket numbering and
real-time WebSocket event formatting.
"""

import json
import datetime
import threading
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from database import ActivityTicket, AppSetting

_ticket_lock = threading.Lock()

ROLE_PREFIX = {
    "storekeeper": "SK",
    "manager": "MG",
    "admin": "AD",
}


def _next_ticket_no(db: Session, actor_role: str) -> str:
    """
    Generate a unique, never-reused ticket number:
    <ROLE>-<YYMMDD>-<4-digit sequence per day>
    e.g. SK-261209-0007, MG-261209-0003, AD-261209-0001
    """
    prefix = ROLE_PREFIX.get((actor_role or "storekeeper").lower(), "SK")
    yymmdd = datetime.datetime.now().strftime("%y%m%d")
    pattern = f"{prefix}-{yymmdd}-%"
    setting_key = f"ticket_seq_{prefix}_{yymmdd}"

    with _ticket_lock:
        # 1. Check highest existing ticket_no in activity_tickets
        existing_max = (
            db.query(ActivityTicket.ticket_no)
            .filter(ActivityTicket.ticket_no.like(pattern))
            .order_by(ActivityTicket.ticket_no.desc())
            .first()
        )
        db_seq = 0
        if existing_max and existing_max[0]:
            try:
                db_seq = int(existing_max[0].rsplit("-", 1)[-1])
            except (ValueError, IndexError):
                db_seq = 0

        # 2. Check monotonic counter in app_settings so deleted tickets are never reused
        seq_row = db.query(AppSetting).filter(AppSetting.key == setting_key).first()
        setting_seq = 0
        if seq_row and seq_row.value:
            try:
                setting_seq = int(seq_row.value)
            except ValueError:
                setting_seq = 0

        next_seq = max(db_seq, setting_seq) + 1
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if seq_row:
            seq_row.value = str(next_seq)
            seq_row.updated_at = now_str
        else:
            db.add(AppSetting(
                key=setting_key,
                value=str(next_seq),
                updated_by="system",
                updated_at=now_str,
            ))
        db.flush()
        return f"{prefix}-{yymmdd}-{next_seq:04d}"


def ticket_to_dict(t: ActivityTicket) -> Dict[str, Any]:
    """Serialize an ActivityTicket ORM row to a JSON-safe dictionary."""
    meta = None
    if t.meta_json:
        try:
            meta = json.loads(t.meta_json)
        except Exception:
            meta = {"raw": t.meta_json}
    return {
        "id": t.id,
        "ticket_no": t.ticket_no,
        "created_at": t.created_at,
        "actor_username": t.actor_username,
        "actor_role": t.actor_role,
        "action_type": t.action_type,
        "entity_type": t.entity_type,
        "entity_ref": t.entity_ref,
        "summary": t.summary,
        "status": t.status,
        "parent_ticket_no": t.parent_ticket_no,
        "approver_username": t.approver_username,
        "approved_at": t.approved_at,
        "meta": meta,
    }


def find_parent_ticket_no(
    db: Session,
    entity_type: str,
    entity_ref: Optional[str],
    action_types: Optional[List[str]] = None,
) -> Optional[str]:
    """Find the most recent ticket for an entity (optionally filtered by action_types) to link as parent_ticket_no."""
    if not entity_ref:
        return None
    q = db.query(ActivityTicket).filter(
        ActivityTicket.entity_type == entity_type,
        ActivityTicket.entity_ref == str(entity_ref),
    )
    if action_types:
        q = q.filter(ActivityTicket.action_type.in_(action_types))
    row = q.order_by(ActivityTicket.id.desc()).first()
    return row.ticket_no if row else None


def create_activity_ticket(
    db: Session,
    *,
    actor_username: str,
    actor_role: str,
    action_type: str,
    entity_type: str,
    entity_ref: Optional[str],
    summary: str,
    status: str = "DONE",
    parent_ticket_no: Optional[str] = None,
    approver_username: Optional[str] = None,
    approved_at: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
    commit: bool = False,
) -> ActivityTicket:
    """Create and persist an ActivityTicket in one shared helper."""
    clean_role = (actor_role or "storekeeper").lower()
    if clean_role not in ROLE_PREFIX:
        clean_role = "storekeeper"
    clean_actor = (actor_username or clean_role).strip()
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")

    ticket_no = _next_ticket_no(db, clean_role)
    ticket = ActivityTicket(
        ticket_no=ticket_no,
        created_at=now_iso,
        actor_username=clean_actor,
        actor_role=clean_role,
        action_type=action_type,
        entity_type=entity_type,
        entity_ref=str(entity_ref) if entity_ref is not None else None,
        summary=summary,
        status=status,
        parent_ticket_no=parent_ticket_no,
        approver_username=approver_username,
        approved_at=approved_at,
        meta_json=json.dumps(meta) if meta is not None else None,
    )
    db.add(ticket)
    if commit:
        db.commit()
        db.refresh(ticket)
    else:
        db.flush()
    return ticket


def get_ticket_chain(db: Session, ticket_no: str) -> List[ActivityTicket]:
    """
    Return the full linked chain containing `ticket_no` ordered chronologically:
    walk up via parent_ticket_no to the root, then walk down all descendants.
    """
    target = db.query(ActivityTicket).filter(ActivityTicket.ticket_no == ticket_no).first()
    if not target:
        return []

    # Walk up to root (with cycle guard)
    visited = {target.ticket_no}
    root = target
    while root.parent_ticket_no and root.parent_ticket_no not in visited:
        parent = db.query(ActivityTicket).filter(
            ActivityTicket.ticket_no == root.parent_ticket_no
        ).first()
        if not parent:
            break
        visited.add(parent.ticket_no)
        root = parent

    # BFS down from root to collect all linked tickets in the chain
    chain: List[ActivityTicket] = []
    queue = [root]
    seen = {root.ticket_no}
    while queue:
        curr = queue.pop(0)
        chain.append(curr)
        children = (
            db.query(ActivityTicket)
            .filter(ActivityTicket.parent_ticket_no == curr.ticket_no)
            .order_by(ActivityTicket.id.asc())
            .all()
        )
        for ch in children:
            if ch.ticket_no not in seen:
                seen.add(ch.ticket_no)
                queue.append(ch)

    chain.sort(key=lambda t: t.id)
    return chain


async def broadcast_ticket_event(ws_manager, event: str, ticket: ActivityTicket) -> None:
    """Push a real-time WebSocket event for new or updated activity tickets."""
    if ws_manager is None:
        return
    payload = ticket_to_dict(ticket)
    await ws_manager.broadcast({
        "type": "activity_ticket",
        "event": event,
        "data": payload,
        "toast": f"{payload['ticket_no']}: {payload['summary']}",
    })
