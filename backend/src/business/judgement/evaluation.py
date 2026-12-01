"""盲测执行编排：隔离盲测功率包 → 两版同批读数出分 → 汇总启用判据。"""

from src.business.judgement.gate import gate_comparison
from src.business.judgement.registry import evaluate_blind
from src.business.recordings import partition_modeling


def quarantine_packs(blind_rows):
    """盲测所在的全部功率包；这些包的任何读数都不得参与建图或定线。"""
    return sorted({row["pack"] for row in blind_rows})


def evaluate_trial_batch(blind_rows, model_rows, baseline_version, candidate_version, parameter):
    if not blind_rows:
        raise ValueError("盲测批没有通道读数。")
    quarantine = set(quarantine_packs(blind_rows))

    # 第一道隔离：从建模源中剔除盲测功率包的所有读数（无论其标注用途）。
    clean_model = [row for row in model_rows if row["pack"] not in quarantine]

    # 建图/定线分区与最小样本校验（此时隔离包已不在建模行中）。
    reference, calibration = partition_modeling(clean_model)

    # 第二道防御：确认隔离包没有泄漏到任何建模组。
    modeling_packs = {row["pack"] for row in reference + calibration}
    leaked = quarantine & modeling_packs
    if leaked:
        raise ValueError(f"盲测功率包 {sorted(leaked)} 的读数参与了建图或定线，已中止。")

    blind_ids = [row["sample_id"] for row in blind_rows]
    blind_id_set = set(blind_ids)

    baseline = evaluate_blind(baseline_version, reference, calibration, blind_rows, parameter)
    candidate = evaluate_blind(candidate_version, reference, calibration, blind_rows, parameter)

    # 两版必须使用同一批盲测读数：样本编号集合与顺序完全一致。
    baseline_ids = [item["sample_id"] for item in baseline["predictions"]]
    candidate_ids = [item["sample_id"] for item in candidate["predictions"]]
    if baseline_ids != blind_ids or candidate_ids != blind_ids:
        raise ValueError("新旧版本未使用同一批盲测读数，盲测结果无效。")

    gate = gate_comparison(baseline["metrics"], candidate["metrics"])
    return {
        "quarantine_packs": sorted(quarantine),
        "model_rows_total": len(model_rows),
        "model_rows_after_quarantine": len(clean_model),
        "reference_count": len(reference),
        "calibration_count": len(calibration),
        "blind_count": len(blind_rows),
        "baseline": baseline,
        "candidate": candidate,
        "gate": gate,
    }
