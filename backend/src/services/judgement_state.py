"""现用试闪判定版本的持久化状态。"""

from sqlalchemy import select

from src.business.judgement.registry import DEFAULT_ACTIVE_VERSION, get_version
from src.config.settings import Session
from src.models.base import utcnow
from src.models.judgement import JudgementState

STATE_ID = "default"


def get_state(db, lock=False):
    query = select(JudgementState).where(JudgementState.id == STATE_ID)
    if lock:
        query = query.with_for_update()
    state = db.scalar(query)
    if state is None:
        state = JudgementState(id=STATE_ID, active_version=DEFAULT_ACTIVE_VERSION, epoch=0)
        db.add(state)
        db.flush()
    return state


def active_version(db):
    return get_state(db).active_version


def ensure_default_state():
    with Session.begin() as db:
        get_state(db)


def state_view(db):
    state = get_state(db)
    return {
        "active_version": state.active_version,
        "active_title": get_version(state.active_version).title,
        "epoch": state.epoch,
        "updated_by": state.updated_by,
        "updated_at": state.updated_at.replace(tzinfo=None).isoformat() if state.updated_at else None,
    }


def activate(db, version_id, actor):
    """在已持有状态行锁的事务内切换现用版本；调用方负责事务边界。"""
    spec = get_version(version_id)
    state = get_state(db, lock=True)
    state.active_version = spec.id
    state.epoch += 1
    state.updated_by = actor
    state.updated_at = utcnow()
    return state
