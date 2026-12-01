"""离线核对封存盲测：用种子建模数据与封存盲测批直接跑两版对比并打印裁决。

用法（在 backend/ 目录、依赖已安装的环境中）：

    python -m scripts.blind_check
    python -m scripts.blind_check --parameter 0.95 --candidate judge-v2
"""

import argparse
import json

from src.business.blind_demo import blind_demo_rows
from src.business.demo import demo_rows
from src.business.judgement.evaluation import evaluate_trial_batch
from src.business.judgement.registry import V1_ID


def main():
    parser = argparse.ArgumentParser(description="封存通道盲测换版判据核对")
    parser.add_argument("--parameter", type=float, default=0.95, help="健康分位参数（两版同值）")
    parser.add_argument("--baseline", default=V1_ID)
    parser.add_argument("--candidate", default="judge-v2")
    args = parser.parse_args()

    model_rows = demo_rows()
    blind_rows = blind_demo_rows()
    report = evaluate_trial_batch(
        blind_rows, model_rows, args.baseline, args.candidate, args.parameter)

    summary = {
        "parameter": args.parameter,
        "quarantine_packs": report["quarantine_packs"],
        "model_rows_after_quarantine": report["model_rows_after_quarantine"],
        "reference_count": report["reference_count"],
        "calibration_count": report["calibration_count"],
        "baseline": {"version": report["baseline"]["version"]["id"],
                     "threshold": report["baseline"]["threshold"],
                     "metrics": report["baseline"]["metrics"]},
        "candidate": {"version": report["candidate"]["version"]["id"],
                      "threshold": report["candidate"]["threshold"],
                      "effective_parameter": report["candidate"]["effective_parameter"],
                      "metrics": report["candidate"]["metrics"]},
        "gate": report["gate"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not report["gate"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
