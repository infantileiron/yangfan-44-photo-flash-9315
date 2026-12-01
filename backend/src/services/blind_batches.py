"""封存盲测通道批的登记与读取。"""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.business.blind_schema import BLIND_COLUMNS
from src.config.settings import Session
from src.models.judgement import BlindBatch
from src.schemas.resources import blind_batch_view
from src.services.audit import record
from src.utils.csv_data import digest, parse_csv


def require(db, batch_id):
    batch = db.get(BlindBatch, batch_id)
    if batch is None:
        raise HTTPException(404, "盲测通道批不存在。")
    return batch


def validate_rows(rows):
    pairs = set()
    for row in rows:
        pair = (row["pack"], row["channel"])
        if pair in pairs:
            raise ValueError(f"盲测功率包和通道 {pair} 重复。")
        pairs.add(pair)
        if row.get("verified") not in ("好", "坏"):
            raise ValueError(f"通道 {row['sample_id']} 缺少已验明好坏结论。")


def save_batch(db, name, rows, author, audit=True):
    checksum = digest(rows)
    existing = db.scalar(select(BlindBatch).where(BlindBatch.checksum == checksum))
    if existing is not None:
        return existing, False
    validate_rows(rows)
    packs = sorted({row["pack"] for row in rows})
    item = BlindBatch(
        name=name, checksum=checksum, rows=rows,
        good_count=sum(row["verified"] == "好" for row in rows),
        bad_count=sum(row["verified"] == "坏" for row in rows),
        packs=packs, author=author,
    )
    try:
        with db.begin_nested():
            db.add(item)
            db.flush()
    except IntegrityError:
        existing = db.scalar(select(BlindBatch).where(BlindBatch.checksum == checksum).with_for_update())
        if existing is None:
            raise
        return existing, False
    if audit:
        record(db, author, "blind_batch_imported", item.id)
    return item, True


def ingest(name, contents, author):
    try:
        rows = parse_csv(contents, BLIND_COLUMNS)
        validate_rows(rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with Session.begin() as db:
        item, created = save_batch(db, name, rows, author)
        return {**blind_batch_view(item), "created": created}


def list_batches():
    with Session() as db:
        return [blind_batch_view(item) for item in
                db.scalars(select(BlindBatch).order_by(BlindBatch.created_at.desc(), BlindBatch.id.desc()))]


def details(batch_id):
    with Session() as db:
        return blind_batch_view(require(db, batch_id), include_rows=True)
