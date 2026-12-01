"""盲测试跑单：提交、查询、按判据启用、并发换版后的重测与导出。"""

import logging

from fastapi import HTTPException
from fastapi.responses import Response
from redis.exceptions import RedisError
from sqlalchemy import select

from src.business.profile import PROFILE
from src.business.judgement.registry import get_version
from src.config.settings import Session, redis
from src.constants.workflow import TrialStage
from src.models.base import utcnow
from src.models.judgement import BlindTrial
from src.schemas.resources import blind_trial_view
from src.services import blind_batches, datasets, judgement_state
from src.services.audit import record
from src.utils.csv_data import render_csv

BLIND_WAKE_KEY = "workbench:blind-wake"
logger = logging.getLogger(__name__)


def require_trial(db, trial_id):
    trial = db.get(BlindTrial, trial_id)
    if trial is None:
        raise HTTPException(404, "盲测试跑单不存在。")
    return trial


def _validate_parameter(parameter):
    control = PROFILE["parameter"]
    if not control["min"] <= parameter <= control["max"]:
        raise HTTPException(422, f"「{control['label']}」超出允许范围。")


def _wake(trial_id):
    try:
        with redis.pipeline() as commands:
            commands.lpush(BLIND_WAKE_KEY, trial_id)
            commands.ltrim(BLIND_WAKE_KEY, 0, 99)
            commands.execute()
    except RedisError:
        logger.warning("Redis wake signal failed for blind trial %s. Worker will poll the database.", trial_id)


def _create_trial(db, *, label, batch_id, model_dataset_id, candidate_version, parameter, actor,
                  baseline_version=None):
    batch = blind_batches.require(db, batch_id)
    datasets.require(db, model_dataset_id)
    try:
        candidate = get_version(candidate_version)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    state = judgement_state.get_state(db)
    baseline_id = baseline_version or state.active_version
    get_version(baseline_id)
    if candidate.id == baseline_id:
        raise HTTPException(422, "候选版本与当前现用版本相同，无需盲测。")
    trial = BlindTrial(
        label=label, batch_id=batch.id, model_dataset_id=model_dataset_id,
        baseline_version=baseline_id, candidate_version=candidate.id,
        parameter=parameter, actor=actor, status=TrialStage.QUEUED.value,
    )
    db.add(trial)
    db.flush()
    record(db, actor, "blind_trial_queued", trial.id)
    return trial


def submit(body, actor):
    _validate_parameter(body.parameter)
    with Session.begin() as db:
        trial = _create_trial(
            db, label=body.label, batch_id=body.blind_batch_id,
            model_dataset_id=body.model_dataset_id, candidate_version=body.candidate_version,
            parameter=body.parameter, actor=actor,
        )
        response = blind_trial_view(trial, active_version=trial.baseline_version)
    _wake(trial.id)
    return response


def list_trials():
    with Session() as db:
        trials = db.scalars(select(BlindTrial).order_by(BlindTrial.created_at.desc(), BlindTrial.id.desc()))
        active = judgement_state.active_version(db)
        return [blind_trial_view(trial, active_version=active) for trial in trials]


def details(trial_id):
    with Session() as db:
        trial = require_trial(db, trial_id)
        active = judgement_state.active_version(db)
        return blind_trial_view(trial, include_report=True, active_version=active)


def enable_trial(trial_id, actor):
    """按盲测判据启用候选版本。

    全程在一个事务内重新校验「试跑基线 == 当前现用版本」并切换状态；
    任一校验失败或数据库异常都会回滚，现用版本保持不变（切换失败继续用现用版）。
    并发期间已被其他启用动作作废的试跑单会得到 409，调用方应发起重测。
    """
    db = Session()
    try:
        state = judgement_state.get_state(db, lock=True)
        trial = db.scalar(select(BlindTrial).where(BlindTrial.id == trial_id).with_for_update())
        if trial is None:
            db.rollback()
            raise HTTPException(404, "盲测试跑单不存在。")
        if trial.status == TrialStage.ENABLED.value:
            db.rollback()
            raise HTTPException(409, "该盲测试跑单已启用其候选版本。")
        if trial.status == TrialStage.STALE.value:
            db.rollback()
            raise HTTPException(409, "现用版本在并发试跑期间已变更，该盲测单已作废，请以当前版本发起重测。")
        if trial.status in (TrialStage.QUEUED.value, TrialStage.RUNNING.value):
            db.rollback()
            raise HTTPException(409, "盲测仍在执行，请完成后再启用。")
        if trial.status == TrialStage.FAILED.value:
            db.rollback()
            raise HTTPException(409, "盲测计算失败，无法启用；请检查数据后重新发起。")
        if not trial.gate_passed:
            reason = ((trial.report or {}).get("gate") or {}).get("reason", "未满足启用判据。")
            db.rollback()
            raise HTTPException(409, f"盲测未达到启用条件，继续使用现用版本。{reason}")
        if trial.baseline_version != state.active_version:
            trial.status = TrialStage.STALE.value
            trial.superseded_reason = f"盲测期间现用版本已由 {trial.baseline_version} 变为 {state.active_version}，按规范重测。"
            record(db, actor, "blind_trial_stale", trial.id)
            db.commit()
            raise HTTPException(409, "并发试跑时现用版本已变更，本次盲测已作废，请以当前版本为基线重测。")

        candidate = get_version(trial.candidate_version)
        judgement_state.activate(db, candidate.id, actor)
        trial.status = TrialStage.ENABLED.value
        trial.enabled_at = utcnow()

        others = db.scalars(
            select(BlindTrial).where(
                BlindTrial.id != trial.id,
                BlindTrial.status.in_([
                    TrialStage.QUEUED.value, TrialStage.RUNNING.value, TrialStage.SUCCEEDED.value,
                ]),
            )
        ).all()
        for other in others:
            other.status = TrialStage.STALE.value
            other.superseded_reason = f"现用版本已切换为 {candidate.id}，请以新版本为基线重测。"

        record(db, actor, "version_activated", candidate.id)
        record(db, actor, "blind_trial_enabled", trial.id)
        db.commit()
        return {
            "trial": blind_trial_view(trial, include_report=True, active_version=candidate.id),
            "state": judgement_state.state_view(db),
        }
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        logger.exception("Enable blind trial %s failed; active version unchanged.", trial_id)
        raise HTTPException(500, "版本切换失败，已继续使用现用版本。")
    finally:
        db.close()


def retest_trial(trial_id, actor):
    """用同一批盲测读数与建模数据，以当前现用版本为基线重新发起试跑。"""
    with Session.begin() as db:
        original = require_trial(db, trial_id)
        state = judgement_state.get_state(db)
        if original.candidate_version == state.active_version:
            raise HTTPException(409, "候选版本已是当前现用版本，无需重测。")
        trial = _create_trial(
            db, label=f"{original.label}·重测"[:100], batch_id=original.batch_id,
            model_dataset_id=original.model_dataset_id, candidate_version=original.candidate_version,
            parameter=original.parameter, actor=actor, baseline_version=state.active_version,
        )
        response = blind_trial_view(trial, active_version=state.active_version)
    _wake(trial.id)
    return response


def trial_csv(trial_id):
    with Session() as db:
        trial = require_trial(db, trial_id)
        report = trial.report or {}
        if not report:
            raise HTTPException(409, "盲测尚未完成，没有可导出的预测明细。")
        rows = []
        for side in ("baseline", "candidate"):
            section = report.get(side) or {}
            version = section.get("version") or {}
            for prediction in section.get("predictions", []):
                rows.append({
                    "judgement_version": version.get("id"),
                    "version_title": version.get("title"),
                    "sample_id": prediction["sample_id"],
                    "pack": prediction["pack"],
                    "channel": prediction["channel"],
                    "verified": prediction["label"],
                    "score": prediction["score"],
                    "lead": prediction["lead"],
                    "decision": prediction["decision"],
                    "blocked": "是" if prediction["blocked"] else "否",
                })
        keys = ["judgement_version", "version_title", "sample_id", "pack", "channel",
                "verified", "score", "lead", "decision", "blocked"]
        contents = render_csv(rows, keys, protect=True)
        return Response(
            "﻿" + contents, media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{trial_id}-blind.csv"'},
        )
