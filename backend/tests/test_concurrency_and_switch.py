import pytest
from fastapi import HTTPException
from sqlalchemy import select

from src.business.judgement.registry import JudgementVersion, VERSIONS
from src.config.settings import Session
from src.models.judgement import BlindTrial
from src.services import blind_trials, judgement_state
from tests.test_blind_api_flow import create_trial, run_next_trial


def test_enabling_one_trial_stales_concurrent_sibling(client, analyst_headers, isolated_database):
    ids = isolated_database
    tid_a = create_trial(client, analyst_headers, ids, label="并发A")["id"]
    tid_b = create_trial(client, analyst_headers, ids, label="并发B")["id"]

    run_next_trial(tid_a)
    run_next_trial(tid_b)

    detail_a = client.get(f"/api/judgement/blind-trials/{tid_a}", headers=analyst_headers).json()
    detail_b = client.get(f"/api/judgement/blind-trials/{tid_b}", headers=analyst_headers).json()
    assert detail_a["gate_passed"] is True and detail_b["gate_passed"] is True

    enable_a = client.post(f"/api/judgement/blind-trials/{tid_a}/enable", headers=analyst_headers)
    assert enable_a.status_code == 200, enable_a.text
    assert enable_a.json()["state"]["active_version"] == "judge-v2"

    # 并发的另一试跑单被作废并注明原因
    stale_b = client.get(f"/api/judgement/blind-trials/{tid_b}", headers=analyst_headers).json()
    assert stale_b["status"] == "stale"
    assert "现用版本已切换" in (stale_b["superseded_reason"] or "")
    assert stale_b["baseline_current"] is False

    # 作废单不能启用
    enable_b = client.post(f"/api/judgement/blind-trials/{tid_b}/enable", headers=analyst_headers)
    assert enable_b.status_code == 409
    assert "重测" in enable_b.json()["detail"]

    # 同一候选已随 A 启用为现用版，重测同候选无需再跑
    retest = client.post(f"/api/judgement/blind-trials/{tid_b}/retest", headers=analyst_headers)
    assert retest.status_code == 409


def test_baseline_change_at_enable_marks_stale_and_retest_snapshots_new_active(
        client, analyst_headers, isolated_database):
    ids = isolated_database
    # 注入一个测试专用候选版本（打分口径与 v1 相同，仅用于验证基线快照与重测链路）。
    fake = JudgementVersion(
        id="judge-v9-test", title="测试候选 v9", engine="v1 同口径测试桩",
        description="pytest 专用", graph_options={}, analyze=lambda rows, parameter: None,
        candidate=True,
    )
    VERSIONS[fake.id] = fake
    try:
        tid = create_trial(client, analyst_headers, ids, candidate=fake.id, label="基线变更")["id"]
        run_next_trial(tid)

        # 模拟该试跑已通过裁决，随后并发的换版动作把现用版切到了 v2。
        with Session.begin() as db:
            trial = db.get(BlindTrial, tid)
            trial.status = "succeeded"
            trial.gate_passed = True
            trial.report = {"gate": {"passed": True, "reason": "测试桩裁决通过"}}
            judgement_state.activate(db, "judge-v2", "concurrent-switch")

        enable = client.post(f"/api/judgement/blind-trials/{tid}/enable", headers=analyst_headers)
        assert enable.status_code == 409
        assert "重测" in enable.json()["detail"]

        stale = client.get(f"/api/judgement/blind-trials/{tid}", headers=analyst_headers).json()
        assert stale["status"] == "stale"
        assert stale["baseline_version"] == "judge-v1"

        # 重测以当前现用版 v2 为基线、同一测试候选为对象，生成新的排队单。
        retest = client.post(f"/api/judgement/blind-trials/{tid}/retest", headers=analyst_headers)
        assert retest.status_code == 202, retest.text
        new_trial = retest.json()
        assert new_trial["baseline_version"] == "judge-v2"
        assert new_trial["candidate_version"] == fake.id
        assert new_trial["status"] == "queued"
        assert new_trial["label"].endswith("·重测")
    finally:
        VERSIONS.pop(fake.id, None)


def test_switch_failure_keeps_current_version(client, analyst_headers, isolated_database, monkeypatch):
    ids = isolated_database
    tid = create_trial(client, analyst_headers, ids, label="切换失败回滚")["id"]
    run_next_trial(tid)

    def boom(db, version_id, actor):
        raise RuntimeError("simulated switch failure")

    monkeypatch.setattr(judgement_state, "activate", boom)
    with pytest.raises(HTTPException) as exc_info:
        blind_trials.enable_trial(tid, "analyst@demo.local")
    assert exc_info.value.status_code == 500

    with Session() as db:
        assert judgement_state.active_version(db) == "judge-v1"
        trial = db.get(BlindTrial, tid)
        assert trial.status == "succeeded"
        assert trial.enabled_at is None

    # 恢复后仍可正常启用（切换失败没有留下半成品状态）
    monkeypatch.undo()
    enable = client.post(f"/api/judgement/blind-trials/{tid}/enable", headers=analyst_headers)
    assert enable.status_code == 200, enable.text
    assert client.get("/api/judgement/state", headers=analyst_headers).json()["active_version"] == "judge-v2"


def test_enable_unfinished_or_failed_trial_rejected(client, analyst_headers, isolated_database):
    ids = isolated_database
    queued = create_trial(client, analyst_headers, ids, label="仍在排队")
    enable = client.post(f"/api/judgement/blind-trials/{queued['id']}/enable", headers=analyst_headers)
    assert enable.status_code == 409

    missing = client.post("/api/judgement/blind-trials/no-such-id/enable", headers=analyst_headers)
    assert missing.status_code == 404


def test_gate_failure_blocks_enable_and_keeps_current(client, analyst_headers, viewer_headers,
                                                      isolated_database):
    ids = isolated_database
    trial = create_trial(client, analyst_headers, ids, label="判据不通过")
    tid = trial["id"]
    # 直接落库一个「已成功但裁决未通过」的报告（模拟新版漏检增加/误拦未减少）。
    with Session.begin() as db:
        row = db.get(BlindTrial, tid)
        row.status = "succeeded"
        row.gate_passed = False
        row.report = {"gate": {"passed": False, "reason": "未满足启用条件：漏掉的坏通道没有增加；…"}}

    enable = client.post(f"/api/judgement/blind-trials/{tid}/enable", headers=analyst_headers)
    assert enable.status_code == 409
    assert "未达到启用条件" in enable.json()["detail"]
    state = client.get("/api/judgement/state", headers=analyst_headers).json()
    assert state["active_version"] == "judge-v1"
    detail = client.get(f"/api/judgement/blind-trials/{tid}", headers=analyst_headers).json()
    assert detail["status"] == "succeeded"  # 未被置为 enabled/stale

    # 观察员可读版本与试跑列表，但不能写。
    assert client.get("/api/judgement/versions", headers=viewer_headers).status_code == 200
    assert client.get("/api/judgement/blind-trials", headers=viewer_headers).status_code == 200
    denied = client.post(f"/api/judgement/blind-trials/{tid}/enable", headers=viewer_headers)
    assert denied.status_code == 403


def test_unknown_candidate_version_rejected(client, analyst_headers, isolated_database):
    response = client.post("/api/judgement/blind-trials", headers=analyst_headers, json={
        "blind_batch_id": isolated_database["batch_id"],
        "model_dataset_id": isolated_database["dataset_id"],
        "candidate_version": "judge-v999", "label": "未知版本", "parameter": 0.95})
    assert response.status_code == 422
    assert "未知的试闪判定版本" in response.json()["detail"]
