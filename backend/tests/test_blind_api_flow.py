from src.services.blind_executor import claim_trial, execute_trial


def create_trial(client, headers, ids, candidate="judge-v2", label="v2 换版盲测", parameter=0.95):
    payload = {
        "blind_batch_id": ids["batch_id"],
        "model_dataset_id": ids["dataset_id"],
        "candidate_version": candidate,
        "label": label,
        "parameter": parameter,
    }
    response = client.post("/api/judgement/blind-trials", json=payload, headers=headers)
    assert response.status_code == 202, response.text
    return response.json()


def run_next_trial(expected_id=None):
    job = claim_trial()
    assert job is not None, "没有待执行的盲测试跑单"
    if expected_id is not None:
        assert job[0] == expected_id
    execute_trial(job)
    return job[0]


def test_versions_endpoint_marks_current(client, analyst_headers):
    response = client.get("/api/judgement/versions", headers=analyst_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["active_version"] == "judge-v1"
    assert [item["id"] for item in data["versions"]] == ["judge-v1", "judge-v2"]
    v2 = next(item for item in data["versions"] if item["id"] == "judge-v2")
    assert v2["candidate"] is True and v2["quantile_offset"] == 0.03


def test_judgement_endpoints_require_login(client):
    assert client.get("/api/judgement/versions").status_code == 401
    assert client.get("/api/judgement/blind-trials").status_code == 401
    assert client.get("/api/judgement/blind-batches").status_code == 401


def test_seeded_blind_batch_is_listed_with_labels(client, analyst_headers, isolated_database):
    response = client.get("/api/judgement/blind-batches", headers=analyst_headers)
    assert response.status_code == 200
    batches = response.json()
    seeded = next(item for item in batches if item["id"] == isolated_database["batch_id"])
    assert seeded["count"] == 42
    assert seeded["good_count"] == 36
    assert seeded["bad_count"] == 6
    assert seeded["packs"] == [f"BL-{i:02d}" for i in range(1, 7)]

    detail = client.get(f"/api/judgement/blind-batches/{seeded['id']}", headers=analyst_headers)
    assert detail.status_code == 200
    rows = detail.json()["rows"]
    assert all(row["verified"] in ("好", "坏") for row in rows)


def test_viewer_cannot_create_blind_trial(client, viewer_headers, isolated_database):
    payload = {
        "blind_batch_id": isolated_database["batch_id"],
        "model_dataset_id": isolated_database["dataset_id"],
        "candidate_version": "judge-v2", "label": "观察员试跑", "parameter": 0.95,
    }
    response = client.post("/api/judgement/blind-trials", json=payload, headers=viewer_headers)
    assert response.status_code == 403


def test_full_blind_trial_gate_and_enable_flow(client, analyst_headers, isolated_database):
    trial = create_trial(client, analyst_headers, isolated_database)
    tid = trial["id"]
    assert trial["status"] == "queued"
    assert trial["baseline_version"] == "judge-v1"
    assert trial["candidate_version"] == "judge-v2"
    assert trial["baseline_current"] is True

    # 同一候选与现用相同的拦截在提交时不适用（现用是 v1）；非法分位 422。
    bad = client.post("/api/judgement/blind-trials", json={
        "blind_batch_id": isolated_database["batch_id"],
        "model_dataset_id": isolated_database["dataset_id"],
        "candidate_version": "judge-v2", "label": "越界参数", "parameter": 1.5,
    }, headers=analyst_headers)
    assert bad.status_code == 422

    # worker 认领并执行两版同批盲测
    run_next_trial(tid)

    detail = client.get(f"/api/judgement/blind-trials/{tid}", headers=analyst_headers).json()
    assert detail["status"] == "succeeded"
    assert detail["gate_passed"] is True
    assert detail["baseline_metrics"]["missed_bad"] == 0
    assert detail["baseline_metrics"]["blocked_good"] == 3
    assert detail["candidate_metrics"]["missed_bad"] == 0
    assert detail["candidate_metrics"]["blocked_good"] == 1
    assert detail["gate"]["passed"] is True
    report = detail["report"]
    assert report["quarantine_packs"] == [f"BL-{i:02d}" for i in range(1, 7)]
    assert report["reference_count"] == 132 and report["calibration_count"] == 81
    assert [p["sample_id"] for p in report["baseline"]["predictions"]] == \
           [p["sample_id"] for p in report["candidate"]["predictions"]]

    # 盲测明细 CSV 同时标明两版所用版本
    csv_response = client.get(f"/api/judgement/blind-trials/{tid}/csv", headers=analyst_headers)
    assert csv_response.status_code == 200
    csv_text = csv_response.text
    assert "judgement_version" in csv_text
    assert "judge-v1" in csv_text and "judge-v2" in csv_text
    assert "BL-002" in csv_text and "好" in csv_text

    # 启用新版
    enable = client.post(f"/api/judgement/blind-trials/{tid}/enable", headers=analyst_headers)
    assert enable.status_code == 200, enable.text
    body = enable.json()
    assert body["state"]["active_version"] == "judge-v2"
    assert body["trial"]["status"] == "enabled"
    assert body["trial"]["enabled_at"] is not None

    state = client.get("/api/judgement/state", headers=analyst_headers).json()
    assert state["active_version"] == "judge-v2"

    versions = client.get("/api/judgement/versions", headers=analyst_headers).json()
    assert versions["active_version"] == "judge-v2"

    # 审计记录了导入之外的排队/成功/启用
    actions = {event["action"] for event in client.get("/api/audit", headers=analyst_headers).json()}
    assert {"blind_trial_queued", "blind_trial_succeeded", "version_activated",
            "blind_trial_enabled"} <= actions

    # 重复启用同一单 -> 409，状态不变
    again = client.post(f"/api/judgement/blind-trials/{tid}/enable", headers=analyst_headers)
    assert again.status_code == 409
    assert client.get("/api/judgement/state", headers=analyst_headers).json()["active_version"] == "judge-v2"


def test_blind_batch_csv_import_dedupe_and_validation(client, analyst_headers):
    from src.business.blind_demo import blind_demo_rows
    from src.business.blind_schema import BLIND_CSV_KEYS
    from src.utils.csv_data import render_csv

    csv_text = render_csv(blind_demo_rows()[:7], BLIND_CSV_KEYS)
    response = client.post("/api/judgement/blind-batches",
                           json={"name": "小批封存通道", "csv": csv_text}, headers=analyst_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 7 and body["good_count"] == 6 and body["bad_count"] == 1
    assert body["created"] is True

    duplicate = client.post("/api/judgement/blind-batches",
                            json={"name": "同内容换名", "csv": csv_text}, headers=analyst_headers)
    assert duplicate.status_code == 200
    assert duplicate.json()["created"] is False
    assert duplicate.json()["id"] == body["id"]

    bad_label_csv = csv_text.replace(",好\r\n", ",未知\r\n").replace(",好\n", ",未知\n")
    invalid = client.post("/api/judgement/blind-batches",
                           json={"name": "坏标签", "csv": bad_label_csv}, headers=analyst_headers)
    assert invalid.status_code == 422

    wrong_header = "sample_id,split,pack,channel,recycle,drop,output,pulse\nBL-X,盲测,P,1,1,5,100,420\n"
    wrong = client.post("/api/judgement/blind-batches",
                         json={"name": "缺标签列", "csv": wrong_header}, headers=analyst_headers)
    assert wrong.status_code == 422
