from datetime import datetime, timezone


def utc(value: datetime | None):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def dataset_view(dataset, include_rows=False):
    item = {
        "id": dataset.id, "name": dataset.name, "count": len(dataset.rows),
        "checksum": dataset.checksum, "author": dataset.author, "created_at": utc(dataset.created_at),
    }
    if include_rows:
        item["rows"] = dataset.rows
    return item


def run_view(run, include_result=False):
    item = {
        "id": run.id, "dataset_id": run.dataset_id, "label": run.label, "parameter": run.parameter,
        "judgement_version": run.judgement_version,
        "status": run.status, "error": run.error, "actor": run.actor,
        "created_at": utc(run.created_at), "started_at": utc(run.started_at),
        "finished_at": utc(run.finished_at),
    }
    if include_result:
        item["result"] = run.result
    return item


def blind_batch_view(batch, include_rows=False):
    item = {
        "id": batch.id, "name": batch.name, "checksum": batch.checksum,
        "count": len(batch.rows), "good_count": batch.good_count, "bad_count": batch.bad_count,
        "packs": list(batch.packs or []), "author": batch.author, "created_at": utc(batch.created_at),
    }
    if include_rows:
        item["rows"] = batch.rows
    return item


def blind_trial_view(trial, include_report=False, active_version=None):
    report = trial.report or {}
    baseline_report = report.get("baseline") or {}
    candidate_report = report.get("candidate") or {}
    item = {
        "id": trial.id, "label": trial.label,
        "batch_id": trial.batch_id, "model_dataset_id": trial.model_dataset_id,
        "baseline_version": trial.baseline_version, "candidate_version": trial.candidate_version,
        "parameter": trial.parameter, "status": trial.status,
        "gate_passed": trial.gate_passed, "error": trial.error,
        "superseded_reason": trial.superseded_reason, "actor": trial.actor,
        "attempts": trial.attempts,
        "created_at": utc(trial.created_at), "started_at": utc(trial.started_at),
        "finished_at": utc(trial.finished_at), "enabled_at": utc(trial.enabled_at),
        "baseline_metrics": baseline_report.get("metrics"),
        "candidate_metrics": candidate_report.get("metrics"),
        "gate": report.get("gate"),
        "quarantine_packs": report.get("quarantine_packs"),
        "active_version": active_version,
        "baseline_current": (active_version == trial.baseline_version) if active_version else None,
    }
    if include_report:
        item["report"] = report
    return item


def review_view(review):
    return {
        "id": review.id, "run_id": review.run_id, "decision": review.decision,
        "samples": review.samples, "note": review.note, "reviewer": review.reviewer,
        "created_at": utc(review.created_at),
    }


def audit_view(event):
    return {"actor": event.actor, "action": event.action, "subject": event.subject, "created_at": utc(event.created_at)}
