import numpy as np

SIGNALS = ("recycle", "drop", "output", "pulse")
DISPLAY = {"recycle": "回电时间", "drop": "瞬时压降", "output": "相对光量", "pulse": "脉宽"}


def partition(rows):
    by_use = {key: [] for key in ("建图", "校准", "待发")}
    pack_uses = {}
    channel_keys = set()
    for row in sorted(rows, key=lambda row: row["sample_id"]):
        pack, use = row["pack"], row["split"]
        if pack_uses.setdefault(pack, use) != use:
            raise ValueError(f"功率包 {pack} 同时出现在几个用途。")
        pair = (pack, row["channel"])
        if pair in channel_keys:
            raise ValueError(f"功率包和通道 {pair} 重复。")
        channel_keys.add(pair)
        by_use[use].append(row)
    if len(by_use["建图"]) < 24 or len(by_use["校准"]) < 20 or not by_use["待发"]:
        raise ValueError("至少需要 24 条建图、20 条独立校准及一条待发通道。")
    if len(by_use["建图"]) > 800:
        raise ValueError("单次参考图最多输入 800 个节点。")
    return tuple(by_use.values())


def partition_modeling(rows):
    """盲测建模源分区：只取建图与校准行，待发行忽略（不要求存在）。

    调用前应已按盲测功率包集合完成隔离过滤；这里仍做包用途一致性、
    包内通道去重与最小样本量校验。
    """
    reference, calibration = [], []
    pack_uses = {}
    channel_keys = set()
    for row in sorted(rows, key=lambda row: row["sample_id"]):
        use = row["split"]
        if use not in ("建图", "校准", "待发"):
            raise ValueError(f"未知的数据用途：{use}。")
        pack = row["pack"]
        if pack_uses.setdefault(pack, use) != use:
            raise ValueError(f"功率包 {pack} 同时出现在几个用途。")
        pair = (pack, row["channel"])
        if pair in channel_keys:
            raise ValueError(f"功率包和通道 {pair} 重复。")
        channel_keys.add(pair)
        if use == "建图":
            reference.append(row)
        elif use == "校准":
            calibration.append(row)
    if len(reference) < 24 or len(calibration) < 20:
        raise ValueError("盲测建模数据至少需要 24 条建图和 20 条独立校准（盲测功率包读数已隔离）。")
    if len(reference) > 800:
        raise ValueError("单次参考图最多输入 800 个节点。")
    return reference, calibration


def matrix(rows):
    return np.array([[row[key] for key in SIGNALS] for row in rows], dtype=float)
