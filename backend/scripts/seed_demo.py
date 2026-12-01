import json

from sqlalchemy import func, select

from migrations.bootstrap import migrate
from src.business.blind_demo import BLIND_SEED_NAME, blind_demo_rows
from src.business.blind_schema import BLIND_COLUMNS, BLIND_CSV_KEYS
from src.business.demo import demo_rows
from src.business.profile import PROFILE
from src.config.settings import Session, engine
from src.constants.workflow import Role
from src.models.account import Account
from src.models.dataset import Dataset
from src.services import judgement_state
from src.services.blind_batches import save_batch as save_blind_batch
from src.services.datasets import save_in
from src.utils.csv_data import parse_csv, render_csv
from src.utils.passwords import hash_password

PASSWORD = "Yangfan-demo-2026"


def seed():
    columns = PROFILE["columns"]
    rows = parse_csv(render_csv(demo_rows(), [column["key"] for column in columns]), columns)
    blind_rows = parse_csv(render_csv(blind_demo_rows(), BLIND_CSV_KEYS), BLIND_COLUMNS)
    with Session.begin() as db:
        for role in Role:
            email = f"{role.value}@demo.local"
            if db.get(Account, email) is None:
                db.add(Account(email=email, role=role.value, password_hash=hash_password(PASSWORD)))
        db.flush()
        judgement_state.get_state(db)
        item, created = save_in(db, PROFILE["seed_name"], rows, "seed", audit=False)
        blind_item, blind_created = save_blind_batch(db, BLIND_SEED_NAME, blind_rows, "seed", audit=False)
        return {
            "accounts": db.scalar(select(func.count()).select_from(Account)),
            "datasets": db.scalar(select(func.count()).select_from(Dataset)),
            "rows": len(item.rows), "checksum": item.checksum, "created": created,
            "blind_batch": {
                "id": blind_item.id, "name": blind_item.name, "rows": len(blind_item.rows),
                "good": blind_item.good_count, "bad": blind_item.bad_count,
                "packs": blind_item.packs, "created": blind_created,
            },
        }


if __name__ == "__main__":
    migrate(engine)
    print(json.dumps(seed(), ensure_ascii=False))
