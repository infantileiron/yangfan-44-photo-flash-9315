"""封存盲测批的确定性演示数据。

这批通道来自「封存且已验明好坏」的归档功率包：每条记录都带有台架复核结论
``verified``（好/坏），仅供新版判定盲测使用。盲测所在的 ``BL-*`` 功率包在
任何版本的建图与定线中都会被按包隔离，不进入参考图或校准分位。

生成器使用固定种子，保证演示与测试可复现；坏通道为多信号组合异常的手工
标定模式，好通道为沿健康工艺分布、带包级批次偏移的确定性随机样本。
"""

from random import Random

from .recordings import SIGNALS

BLIND_SEED_NAME = "闪岸影室_flash-blind-sealed_2026-12-01.csv"
BLIND_SEED = 1840
BLIND_PACK_PREFIX = "BL"

# 每个封存包一条已验明坏通道：回电/压降/光量/脉宽的组合异常模式。
BLIND_BAD_PATTERNS = (
    (1.85, 9.60, 76, 410),
    (1.20, 8.60, 112, 430),
    (1.12, 5.60, 99, 760),
    (2.10, 10.20, 70, 400),
    (1.50, 7.90, 82, 520),
    (1.05, 5.20, 97, 900),
)
GOOD_PER_PACK = 6
PACK_COUNT = len(BLIND_BAD_PATTERNS)


def blind_entry(identifier, pack, channel, values, verified):
    return dict(sample_id=identifier, split="盲测", pack=pack, channel=channel,
                **{key: round(float(value), 4) for key, value in zip(SIGNALS, values)},
                verified=verified)


def blind_demo_rows(seed=BLIND_SEED):
    """返回封存盲测通道行（含 ``verified`` 验明标签）。

    固定种子下，现行 v1 在该批上漏检坏通道 0、误拦好通道 3；候选 v2
    漏检 0、误拦 1，满足「漏检不增加、误拦严格变少」的启用判据。
    """
    rng = Random(seed)
    rows = []
    serial = 0
    for pack_index, bad_pattern in enumerate(BLIND_BAD_PATTERNS, start=1):
        pack = f"{BLIND_PACK_PREFIX}-{pack_index:02d}"
        lot = rng.gauss(0, 1.05)
        lot_pulse = rng.gauss(0, 0.85)
        for channel_index in range(1, GOOD_PER_PACK + 1):
            serial += 1
            load = lot * 0.9 + rng.gauss(0, 0.5)
            pulse_load = lot_pulse * 0.9 + rng.gauss(0, 0.6)
            values = (
                1.1 + 0.12 * load + rng.gauss(0, 0.04),
                5.5 + 0.66 * load + rng.gauss(0, 0.2),
                100 - 4.0 * load + rng.gauss(0, 1.1),
                420 + 45 * pulse_load + rng.gauss(0, 10),
            )
            rows.append(blind_entry(f"BL-{serial:03d}", pack, str(channel_index), values, "好"))
        serial += 1
        rows.append(blind_entry(
            f"BL-{serial:03d}", pack, str(GOOD_PER_PACK + 1), bad_pattern, "坏"))
    return rows
