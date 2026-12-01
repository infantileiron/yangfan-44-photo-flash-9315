import numpy as np

from .diffusion import HealthyGraph
from .recordings import DISPLAY, SIGNALS, matrix, partition


def score_partitions(reference, calibration, pending, parameter, *, graph_options=None,
                     summary=None, notes=None):
    """对已按用途分好的三组行执行建图、定线与待发出分。

    建图只使用 ``reference``（建图）行，定线只使用 ``calibration``（校准）行，
    ``pending``（待发/盲测查询）互不改变图或阈值。返回结构与历史 ``analyze`` 一致。
    """
    graph = HealthyGraph(matrix(reference), **(graph_options or {}))
    calibration_score, _ = graph.score(matrix(calibration))
    threshold = float(np.quantile(calibration_score, parameter, method="higher"))
    scores, leads = graph.score(matrix(pending))
    rows = [dict(sample_id=row["sample_id"], pack=row["pack"], channel=row["channel"],
                 score=round(float(score), 5), lead=DISPLAY[SIGNALS[lead]],
                 decision="复试" if score > threshold else "可领用")
            for row, score, lead in zip(pending, scores, leads)]
    return dict(
        rows=rows,
        threshold=round(threshold, 5),
        threshold_raw=threshold,
        summary=summary or f"已对 {len(rows)} 个待发通道生成复试建议。",
        metrics=[dict(label="健康校准阈值", value=round(threshold, 5)),
                 dict(label="健康校准超阈率", value=round(float(np.mean(calibration_score > threshold)), 5)),
                 dict(label="待发复试通道", value=sum(row["decision"] == "复试" for row in rows))],
        notes=notes or ["参考图冻结后统一为健康校准包和待发包出分。", "主偏离量用于定位复测项目。"],
    )


def analyze(rows, parameter):
    reference, calibration, pending = partition(rows)
    return score_partitions(reference, calibration, pending, parameter)
