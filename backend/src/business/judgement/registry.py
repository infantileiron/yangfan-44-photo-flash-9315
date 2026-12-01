"""试闪判定版本注册表。

版本是代码内登记的判定引擎（图/定线口径），「当前现用版本」的持久化状态由
``src.services.judgement_state`` 管理。计算单在提交时快照现用版本，之后即使
换版，已排队的计算单仍按提交时版本出结果。
"""

from dataclasses import dataclass
from typing import Callable

from src.business.algorithm import analyze as analyze_v1
from src.business.judgement import gate
from src.business.judgement.v2 import V2_GRAPH_OPTIONS, analyze_v2

V1_ID = "judge-v1"
V2_ID = "judge-v2"
DEFAULT_ACTIVE_VERSION = V1_ID


class UnknownJudgementVersion(ValueError):
    pass


@dataclass(frozen=True)
class JudgementVersion:
    id: str
    title: str
    engine: str
    description: str
    graph_options: dict
    analyze: Callable[[list, float], dict]
    candidate: bool = False
    quantile_offset: float = 0.0
    max_quantile: float = 0.99

    def effective_parameter(self, parameter):
        """版本定线口径：在提交分位上叠加版本自带的稳健裕度并截断到允许上限。"""
        return min(self.max_quantile, max(0.8, float(parameter) + self.quantile_offset))

    def view(self):
        return {
            "id": self.id,
            "title": self.title,
            "engine": self.engine,
            "description": self.description,
            "candidate": self.candidate,
            "graph_options": dict(self.graph_options),
            "quantile_offset": self.quantile_offset,
        }


VERSIONS: dict[str, JudgementVersion] = {
    V1_ID: JudgementVersion(
        id=V1_ID,
        title="扩散密度判定 v1（现行）",
        engine="参考近邻图随机游走密度 + 独立分位校准（k=9）",
        description="只用健康建图记录估计稳健尺度、9 近邻对称图与中位带宽，"
                    "两步随机游走邻域密度形成异常分，独立健康校准批分位定线。",
        graph_options={},
        analyze=analyze_v1,
    ),
    V2_ID: JudgementVersion(
        id=V2_ID,
        title="稳健邻域密度判定 v2（候选）",
        engine="12 近邻对称图 + 1.15 倍稳健带宽 + 稳健上分位定线",
        description="在 v1 同口径打分上改用更密的 12 近邻图和略宽的中位带宽，"
                    "并在独立健康校准批上叠加 0.03 的有限样本稳健分位裕度，"
                    "压低边缘健康通道的波动误拦；异常检出是否退化由封存盲测把关。",
        graph_options=dict(V2_GRAPH_OPTIONS),
        analyze=analyze_v2,
        candidate=True,
        quantile_offset=0.03,
    ),
}

VERSION_ORDER = (V1_ID, V2_ID)


def get_version(version_id):
    try:
        return VERSIONS[version_id]
    except KeyError as exc:
        raise UnknownJudgementVersion(f"未知的试闪判定版本：{version_id}") from exc


def list_versions():
    return [VERSIONS[vid].view() for vid in VERSION_ORDER]


def run_judgement(version_id, rows, parameter):
    """生产计算单入口：按指定版本出结果，并在结果中标明所用版本。"""
    spec = get_version(version_id)
    effective = spec.effective_parameter(parameter)
    result = spec.analyze(rows, effective)
    result["judgement_version"] = {
        "id": spec.id, "title": spec.title, "engine": spec.engine,
        "requested_parameter": float(parameter), "effective_parameter": round(effective, 4),
    }
    return result


def evaluate_blind(version_id, reference_rows, calibration_rows, blind_rows, parameter):
    """对同一批封存盲测读数运行指定版本；盲测包读数已在调用前隔离。

    返回该版本在盲测通道上的逐条预测（含验明标签与是否拦为复试）。
    两个版本收到相同的请求分位 ``parameter``；版本自身的定线口径差异
    （如 v2 的稳健裕度）通过 ``effective_parameter`` 透明披露。
    """
    from src.business.algorithm import score_partitions

    spec = get_version(version_id)
    effective = spec.effective_parameter(parameter)
    result = score_partitions(
        reference_rows, calibration_rows, blind_rows, effective,
        graph_options=spec.graph_options,
        notes=[f"{spec.id} 盲测同批读数出分；盲测功率包不参与建图与定线。"],
    )
    predictions = []
    for row, out in zip(blind_rows, result["rows"]):
        predictions.append({
            "sample_id": row["sample_id"],
            "pack": row["pack"],
            "channel": row["channel"],
            "label": row["verified"],
            "score": out["score"],
            "lead": out["lead"],
            "decision": out["decision"],
            "blocked": out["decision"] == gate.BLOCK_DECISION,
        })
    exceed = next(m["value"] for m in result["metrics"] if m["label"] == "健康校准超阈率")
    return {
        "version": spec.view(),
        "parameter": parameter,
        "effective_parameter": round(effective, 4),
        "threshold": result["threshold"],
        "calibration_exceed_rate": exceed,
        "predictions": predictions,
        "metrics": gate.confusion(predictions),
    }
