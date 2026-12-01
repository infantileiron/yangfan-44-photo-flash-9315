from fastapi import APIRouter, Depends

from src.business.judgement.registry import list_versions
from src.config.settings import Session
from src.routes.dependencies import current_account, staff
from src.schemas.requests import BlindBatchRequest, BlindTrialRequest
from src.services import blind_batches, blind_trials, judgement_state

router = APIRouter(prefix="/judgement", dependencies=[Depends(current_account)])


@router.get("/versions")
def versions():
    with Session.begin() as db:
        state = judgement_state.state_view(db)
    return {"versions": list_versions(), "active_version": state["active_version"], "epoch": state["epoch"]}


@router.get("/state")
def state():
    with Session.begin() as db:
        return judgement_state.state_view(db)


@router.post("/blind-batches")
def import_blind_batch(body: BlindBatchRequest, account=Depends(staff)):
    return blind_batches.ingest(body.name, body.csv, account.email)


@router.get("/blind-batches")
def list_blind_batches():
    return blind_batches.list_batches()


@router.get("/blind-batches/{batch_id}")
def blind_batch_details(batch_id: str):
    return blind_batches.details(batch_id)


@router.post("/blind-trials", status_code=202)
def queue_blind_trial(body: BlindTrialRequest, account=Depends(staff)):
    return blind_trials.submit(body, account.email)


@router.get("/blind-trials")
def list_blind_trials():
    return blind_trials.list_trials()


@router.get("/blind-trials/{trial_id}")
def blind_trial_details(trial_id: str):
    return blind_trials.details(trial_id)


@router.post("/blind-trials/{trial_id}/enable")
def enable_blind_trial(trial_id: str, account=Depends(staff)):
    return blind_trials.enable_trial(trial_id, account.email)


@router.post("/blind-trials/{trial_id}/retest", status_code=202)
def retest_blind_trial(trial_id: str, account=Depends(staff)):
    return blind_trials.retest_trial(trial_id, account.email)


@router.get("/blind-trials/{trial_id}/csv")
def blind_trial_csv(trial_id: str):
    return blind_trials.trial_csv(trial_id)
