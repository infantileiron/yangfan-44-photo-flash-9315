"""试闪判定候选版本 v2：更密的对称近邻图与略宽带宽。

与现行 v1 的唯一建模差异在图估计参数：近邻数 9→12，带宽中位数乘 1.15，
使邻域密度对单通道采样波动更稳健；打分公式、两步随机游走、独立校准分位
定线与严格超阈规则保持不变，便于盲测做同口径比较。
"""

from ..algorithm import score_partitions
from ..recordings import partition

V2_GRAPH_OPTIONS = {"neighbors": 12, "bandwidth_factor": 1.15}
V2_NOTES = [
    "v2 使用 12 近邻对称图与 1.15 倍稳健带宽，降低边缘好通道的波动误拦。",
    "参考图冻结后统一为健康校准包和待发包出分；待发读数不改变图或阈值。",
    "主偏离量用于定位复测项目。",
]


def analyze_v2(rows, parameter):
    reference, calibration, pending = partition(rows)
    result = score_partitions(
        reference, calibration, pending, parameter,
        graph_options=V2_GRAPH_OPTIONS,
        summary=f"v2 已对 {len(pending)} 个待发通道生成复试建议。",
        notes=list(V2_NOTES),
    )
    return result
