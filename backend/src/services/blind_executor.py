"""盲测试跑单的后台认领与执行。"""

import logging
from datetime import timedelta

from sqlalchemy import and_, or_, select, update

from src.business.judgement.evaluation import evaluate_trial_batch
from src.config.settings import Session
from src.constants.workflow import TrialStage
from src.models.base import new_id, utcnow
from src.models.dataset import Dataset
from src.models.judgement import BlindBatch, BlindTrial
from src.services.audit import record

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=10)
MAX_ATTEMPTS = 3


def claim_trial():
    expired = utcnow() - LEASE
    stale = and_(BlindTrial.status == TrialStage.RUNNING.value, BlindTrial.started_at < expired)
    available = or_(BlindTrial.status == TrialStage.QUEUED.value, stale)
    with Session.begin() as db:
        exhausted = db.scalars(
            select(BlindTrial).where(stale, BlindTrial.attempts >= MAX_ATTEMPTS).with_for_update(skip_locked=True)
        )
        for trial in exhausted:
            trial.status = TrialStage.FAILED.value
            trial.error = "后台任务多次中断。请重新发起盲测试跑。"
            trial.finished_at = utcnow()
            record(db, "worker", "blind_trial_failed", trial.id)
        trial = db.scalar(
            select(BlindTrial).where(available, BlindTrial.attempts < MAX_ATTEMPTS)
            .order_by(BlindTrial.created_at, BlindTrial.id).limit(1)
            .with_for_update(skip_locked=True)
        )
        if trial is None:
            return None
        trial.status = TrialStage.RUNNING.value
        trial.lease = new_id()
        trial.started_at = utcnow()
        trial.attempts += 1
        batch = db.get(BlindBatch, trial.batch_id)
        dataset = db.get(Dataset, trial.model_dataset_id)
        return (
            trial.id, trial.lease, trial.parameter, batch.rows, dataset.rows,
            trial.baseline_version, trial.candidate_version,
        )


def execute_trial(job):
    (trial_id, lease, parameter, blind_rows, model_rows,
     baseline_version, candidate_version) = job
    report = None
    error = None
    try:
        report = evaluate_trial_batch(
            blind_rows, model_rows, baseline_version, candidate_version, parameter)
    except ValueError as exc:
        error = str(exc)
    except Exception:
        log.exception("Blind trial %s failed", trial_id)
        error = "盲测计算失败。请检查封存批与建模数据后重新发起。"
    stage = TrialStage.FAILED.value if error else TrialStage.SUCCEEDED.value
    with Session.begin() as db:
        values = dict(
            status=stage, error=error, finished_at=utcnow(),
            gate_passed=None if error else bool(report["gate"]["passed"]),
            report=report,
        )
        change = db.execute(
            update(BlindTrial)
            .where(BlindTrial.id == trial_id, BlindTrial.lease == lease,
                   BlindTrial.status == TrialStage.RUNNING.value)
            .values(**values)
        )
        if change.rowcount:
            record(db, "worker", f"blind_trial_{stage}", trial_id)
    # 若执行期间试跑单已被并发换版动作置为 stale，条件更新不会命中，
    # 结果不落库，由调用方按规范重新发起盲测。
