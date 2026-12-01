from src.business.judgement.gate import confusion, gate_comparison


def pred(label, blocked):
    return {"label": label, "blocked": blocked}


def test_confusion_counts():
    predictions = [
        pred("坏", True),   # 抓住坏通道 TP
        pred("坏", False),  # 漏检坏通道 FN
        pred("好", True),   # 误拦好通道 FP
        pred("好", False),  # 放行好通道 TN
    ]
    metrics = confusion(predictions)
    assert metrics == {
        "bad_total": 2, "good_total": 2,
        "caught_bad": 1, "missed_bad": 1,
        "blocked_good": 1, "passed_good": 1,
    }


def test_gate_requires_both_conditions():
    # 漏检未增加且误拦严格变少 -> 通过
    gate = gate_comparison({"missed_bad": 2, "blocked_good": 5},
                           {"missed_bad": 2, "blocked_good": 3})
    assert gate["passed"] is True
    codes = {check["code"]: check["passed"] for check in gate["checks"]}
    assert codes == {"missed_bad_not_increased": True, "false_block_good_decreased": True}

    # 误拦持平不算“变少”
    gate = gate_comparison({"missed_bad": 0, "blocked_good": 3},
                          {"missed_bad": 0, "blocked_good": 3})
    assert gate["passed"] is False
    assert gate["checks"][1]["passed"] is False

    # 漏检增加，即使误拦变少也不通过
    gate = gate_comparison({"missed_bad": 0, "blocked_good": 5},
                          {"missed_bad": 1, "blocked_good": 2})
    assert gate["passed"] is False
    assert gate["checks"][0]["passed"] is False
    assert gate["checks"][1]["passed"] is True

    # 漏检减少且误拦减少 -> 通过
    gate = gate_comparison({"missed_bad": 3, "blocked_good": 9},
                          {"missed_bad": 1, "blocked_good": 4})
    assert gate["passed"] is True


def test_gate_reason_is_chinese_and_explains():
    gate = gate_comparison({"missed_bad": 0, "blocked_good": 3},
                          {"missed_bad": 0, "blocked_good": 1})
    assert "0→0" in gate["reason"] and "3→1" in gate["reason"]
    failed = gate_comparison({"missed_bad": 1, "blocked_good": 2},
                             {"missed_bad": 2, "blocked_good": 1})
    assert "未满足启用条件" in failed["reason"]
