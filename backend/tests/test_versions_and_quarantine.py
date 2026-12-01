import copy

from src.business.blind_demo import blind_demo_rows
from src.business.demo import demo_rows
from src.business.judgement.evaluation import evaluate_trial_batch, quarantine_packs
from src.business.judgement.registry import V1_ID, V2_ID, get_version, list_versions
from src.business.profile import PROFILE
from src.business.recordings import partition


def test_registry_has_current_and_candidate():
    ids = [item["id"] for item in list_versions()]
    assert ids == ["judge-v1", "judge-v2"]
    assert get_version(V1_ID).candidate is False
    assert get_version(V2_ID).candidate is True
    assert get_version(V1_ID).graph_options == {}


def test_v1_keeps_seed_verification_assertions():
    rows = demo_rows()
    reference, calibration, pending = partition(rows)
    from src.business.algorithm import analyze
    result = analyze(rows, 0.95)
    by_id = {row["sample_id"]: row for row in result["rows"]}
    for assertion in PROFILE["verification"]["assertions"]:
        sample_id, key = assertion["sample_id"], assertion["key"]
        if "value" in assertion:
            assert by_id[sample_id][key] == assertion["value"]
        else:
            assert assertion["min"] <= by_id[sample_id][key] <= assertion["max"]
    # 参考/校准分组确实来自种子数据
    assert len(reference) == 132 and len(calibration) == 81 and len(pending) == 6


def test_sealed_blind_batch_passes_gate_with_locked_counts():
    blind = blind_demo_rows()
    model = demo_rows()
    report = evaluate_trial_batch(blind, model, V1_ID, V2_ID, 0.95)
    assert report["quarantine_packs"] == sorted({row["pack"] for row in blind})
    baseline = report["baseline"]["metrics"]
    candidate = report["candidate"]["metrics"]
    # 固定种子 1840 的锁定结果（numpy 1.26 / 2.x 一致）
    assert baseline["missed_bad"] == 0 and baseline["blocked_good"] == 3
    assert candidate["missed_bad"] == 0 and candidate["blocked_good"] == 1
    assert report["gate"]["passed"] is True
    # 两版逐条使用同一批读数且顺序一致
    b_ids = [p["sample_id"] for p in report["baseline"]["predictions"]]
    c_ids = [p["sample_id"] for p in report["candidate"]["predictions"]]
    assert b_ids == c_ids == [row["sample_id"] for row in blind]


def test_blind_pack_readings_are_quarantined_from_modeling():
    blind = blind_demo_rows()
    model = demo_rows()
    packs = set(quarantine_packs(blind))
    assert packs  # 封存批确有功率包

    clean_report = evaluate_trial_batch(blind, model, V1_ID, V2_ID, 0.95)

    # 把盲测包的读数伪装成建图/校准行混入建模源（含重复偏移样本）。
    contaminated = copy.deepcopy(model)
    for i, pack in enumerate(sorted(packs)[:2]):
        for ch in range(1, 4):
            contaminated.append({
                "sample_id": f"LEAK-{i}-{ch}", "split": "建图", "pack": pack,
                "channel": f"leak-{ch}", "recycle": 3.0 + ch, "drop": 20.0,
                "output": 60.0, "pulse": 2000.0,
            })
            contaminated.append({
                "sample_id": f"LEAKC-{i}-{ch}", "split": "校准", "pack": pack,
                "channel": f"leakc-{ch}", "recycle": 2.5, "drop": 15.0,
                "output": 70.0, "pulse": 1500.0,
            })
    contaminated_report = evaluate_trial_batch(blind, contaminated, V1_ID, V2_ID, 0.95)

    # 隔离生效：混入的盲测包读数被剔除，两版预测与干净建模完全一致。
    assert contaminated_report["reference_count"] == clean_report["reference_count"]
    assert contaminated_report["calibration_count"] == clean_report["calibration_count"]
    for side in ("baseline", "candidate"):
        assert [p["score"] for p in contaminated_report[side]["predictions"]] == \
               [p["score"] for p in clean_report[side]["predictions"]]
    assert contaminated_report["gate"]["passed"] is True


def test_quarantine_filter_removes_all_readings_of_blind_packs():
    blind = blind_demo_rows()
    model = demo_rows()
    packs = set(quarantine_packs(blind))
    # 建模源本身不含 BL-* 包；过滤后行数不变。
    clean = [row for row in model if row["pack"] not in packs]
    assert len(clean) == len(model)
    # 手工加入一条盲测包读数后必须被过滤掉。
    model_with_leak = model + [dict(model[0], sample_id="LEAK-X", pack=next(iter(packs)))]
    clean2 = [row for row in model_with_leak if row["pack"] not in packs]
    assert len(clean2) == len(model)
