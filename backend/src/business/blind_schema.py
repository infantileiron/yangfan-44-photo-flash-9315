"""封存盲测批的 CSV 口径：标准读数八列 + 验明结论列。"""

from copy import deepcopy

from src.business.profile import PROFILE

VERIFIED_KEY = "verified"
VERIFIED_LABEL = "验明结论"

BLIND_COLUMNS = []
for column in PROFILE["columns"]:
    field = deepcopy(column)
    if field["key"] == "split":
        field["choices"] = ["盲测"]
    BLIND_COLUMNS.append(field)
BLIND_COLUMNS.append({
    "key": VERIFIED_KEY,
    "label": VERIFIED_LABEL,
    "type": "text",
    "choices": ["好", "坏"],
    "optional": False,
})

BLIND_CSV_KEYS = [column["key"] for column in BLIND_COLUMNS]
