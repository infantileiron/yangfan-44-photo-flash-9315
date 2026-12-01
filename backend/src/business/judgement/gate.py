"""试闪判定版本的盲测判据。

业务口径（来自换版规范）：

- 已验明为坏的通道被判定为「可领用」，记为**漏检坏通道**（FN）。
- 已验明为好的通道被判定为「复试」，记为**误拦好通道**（FP）。
- 新版只有在「漏检坏通道没有增加」且「误拦好通道严格变少」时才允许启用。
"""

GOOD_LABEL = "好"
BAD_LABEL = "坏"
LABEL_TO_BOOL = {GOOD_LABEL: False, BAD_LABEL: True}

BLOCK_DECISION = "复试"
PASS_DECISION = "可领用"


def confusion(predictions):
    """根据盲测预测与验明标签统计混淆计数。

    ``predictions`` 中每条需包含 ``label``（"好"/"坏"）与 ``blocked``（是否判复试）。
    """
    bad_total = good_total = 0
    missed_bad = caught_bad = 0
    blocked_good = passed_good = 0
    for item in predictions:
        is_bad = LABEL_TO_BOOL[item["label"]]
        blocked = bool(item["blocked"])
        if is_bad:
            bad_total += 1
            if blocked:
                caught_bad += 1
            else:
                missed_bad += 1
        else:
            good_total += 1
            if blocked:
                blocked_good += 1
            else:
                passed_good += 1
    return {
        "bad_total": bad_total,
        "good_total": good_total,
        "caught_bad": caught_bad,
        "missed_bad": missed_bad,
        "blocked_good": blocked_good,
        "passed_good": passed_good,
    }


def gate_comparison(baseline_metrics, candidate_metrics):
    """比较现行版（baseline）与候选版（candidate）的盲测指标，给出启用判据。"""
    old_missed = baseline_metrics["missed_bad"]
    new_missed = candidate_metrics["missed_bad"]
    old_blocked = baseline_metrics["blocked_good"]
    new_blocked = candidate_metrics["blocked_good"]

    missed_ok = new_missed <= old_missed
    false_block_ok = new_blocked < old_blocked
    checks = [
        {
            "code": "missed_bad_not_increased",
            "label": "漏掉的坏通道没有增加",
            "baseline": old_missed,
            "candidate": new_missed,
            "required": f"新版漏检 ≤ 现行版漏检（{old_missed}）",
            "passed": missed_ok,
        },
        {
            "code": "false_block_good_decreased",
            "label": "误拦的好通道变少",
            "baseline": old_blocked,
            "candidate": new_blocked,
            "required": f"新版误拦 < 现行版误拦（{old_blocked}）",
            "passed": false_block_ok,
        },
    ]
    passed = missed_ok and false_block_ok
    if passed:
        reason = (f"漏检坏通道 {old_missed}→{new_missed}（未增加），"
                  f"误拦好通道 {old_blocked}→{new_blocked}（减少 {old_blocked - new_blocked} 条），满足启用条件。")
    else:
        problems = [check["label"] for check in checks if not check["passed"]]
        reason = "未满足启用条件：" + "；".join(problems) + "。继续使用现用版本。"
    return {"passed": passed, "checks": checks, "reason": reason}
