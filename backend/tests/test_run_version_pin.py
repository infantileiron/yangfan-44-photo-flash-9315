from tests.test_blind_api_flow import create_trial, run_next_trial
from src.services.executor import claim as claim_run, execute as execute_run


def _submit_run(client, headers, dataset_id, label):
    response = client.post("/api/runs", json={
        "dataset_id": dataset_id, "label": label, "parameter": 0.95}, headers=headers)
    assert response.status_code == 202, response.text
    return response.json()


def _run_next_run(expected_id=None):
    job = claim_run()
    assert job is not None, "没有待执行的计算单"
    if expected_id is not None:
        assert job[0] == expected_id
    execute_run(job)
    return job


def test_run_pins_version_at_submission_and_result_marks_it(
        client, analyst_headers, reviewer_headers, isolated_database):
    ids = isolated_database

    # 换版前提交的待发计算单：快照 v1。
    old_run = _submit_run(client, analyst_headers, ids["dataset_id"], "换版前待发单")
    old_id = old_run["id"]
    assert old_run["judgement_version"] == "judge-v1"

    # 完成盲测并启用 v2（并发/后续执行不影响已提交的旧单版本）。
    trial = create_trial(client, analyst_headers, ids, label="换版盲测")
    run_next_trial(trial["id"])
    enable = client.post(f"/api/judgement/blind-trials/{trial['id']}/enable",
                         headers=analyst_headers)
    assert enable.status_code == 200, enable.text
    assert client.get("/api/judgement/state", headers=analyst_headers).json()["active_version"] == "judge-v2"

    # 旧单在换版后才被 worker 执行，仍必须按提交时的 v1 出结果。
    job = _run_next_run(old_id)
    assert job[4] == "judge-v1"
    detail = client.get(f"/api/runs/{old_id}", headers=analyst_headers).json()
    assert detail["status"] == "succeeded"
    assert detail["judgement_version"] == "judge-v1"
    assert detail["result"]["judgement_version"]["id"] == "judge-v1"
    assert detail["result"]["judgement_version"]["requested_parameter"] == 0.95

    # 明细 CSV 末列标明版本，且每行都是 v1。
    csv_text = client.get(f"/api/runs/{old_id}/csv", headers=analyst_headers).text
    lines = csv_text.splitlines()
    assert lines[0].removeprefix("﻿").split(",")[-1] == "judgement_version"
    assert all(line.rsplit(",", 1)[-1] == "judge-v1" for line in lines[1:])

    # 下游结构化交接数据也标明所用版本。
    domain = client.get(f"/api/domain/flash-dispatch/{old_id}", headers=analyst_headers)
    assert domain.status_code == 200
    assert domain.json()["judgement_version"] == "judge-v1"

    # 复核员签发后，交接 CSV 同样带版本列。
    review = client.post(f"/api/runs/{old_id}/review", headers=reviewer_headers, json={
        "decision": "approve", "samples": ["SA-P01"], "note": "盲测换版期间提交的旧单，按 v1 结果签发。"})
    assert review.status_code == 201, review.text
    handoff = client.get(f"/api/runs/{old_id}/handoff.csv", headers=reviewer_headers)
    assert handoff.status_code == 200
    handoff_lines = handoff.text.splitlines()
    header = handoff_lines[0].removeprefix("﻿").split(",")
    assert "judgement_version" in header
    version_col = header.index("judgement_version")
    import csv as _csv
    import io as _io
    records = list(_csv.DictReader(_io.StringIO(handoff.text.lstrip("﻿"))))
    assert len(records) == 1
    assert records[0]["sample_id"] == "SA-P01"
    assert records[0]["judgement_version"] == "judge-v1"

    # 换版后新提交的计算单快照 v2 并按 v2 出结果。
    new_run = _submit_run(client, analyst_headers, ids["dataset_id"], "换版后待发单")
    new_id = new_run["id"]
    assert new_run["judgement_version"] == "judge-v2"
    job = _run_next_run(new_id)
    assert job[4] == "judge-v2"
    new_detail = client.get(f"/api/runs/{new_id}", headers=analyst_headers).json()
    assert new_detail["status"] == "succeeded"
    assert new_detail["judgement_version"] == "judge-v2"
    assert new_detail["result"]["judgement_version"]["id"] == "judge-v2"
    new_csv = client.get(f"/api/runs/{new_id}/csv", headers=analyst_headers).text
    assert all(line.rsplit(",", 1)[-1] == "judge-v2" for line in new_csv.splitlines()[1:])
