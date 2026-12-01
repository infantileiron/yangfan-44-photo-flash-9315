import os
import sys
import tempfile
from pathlib import Path

# 必须在导入 src.config.settings 之前设置运行环境。
BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="yangfan-pytest-"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6399/0")
os.environ.setdefault("JWT_SECRET", "pytest-secret-key-at-least-32-characters-long")
os.environ.setdefault("JWT_ISSUER", "yangfan-pytest")
os.environ.setdefault("ARTIFACTS_DIR", str(_TMP / "artifacts"))
os.environ.setdefault("SEED_DEMO", "false")
(_TMP / "artifacts").mkdir(parents=True, exist_ok=True)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from migrations.bootstrap import migrate  # noqa: E402
from src.business.blind_demo import BLIND_SEED_NAME, blind_demo_rows  # noqa: E402
from src.business.demo import demo_rows  # noqa: E402
from src.business.profile import PROFILE  # noqa: E402
from src.config.settings import Session, engine  # noqa: E402
from src.constants.workflow import Role  # noqa: E402
from src.main import app  # noqa: E402
from src.models.account import Account  # noqa: E402
from src.models.base import Base  # noqa: E402
import src.models.judgement  # noqa: F401,E402  确保模型注册
import src.models.run  # noqa: F401,E402
from src.services import judgement_state  # noqa: E402
from src.services.blind_batches import save_batch as save_blind_batch  # noqa: E402
from src.services.datasets import save_in  # noqa: E402
from src.utils.passwords import hash_password  # noqa: E402

PASSWORD = "Yangfan-demo-2026"


@pytest.fixture(autouse=True)
def isolated_database():
    Base.metadata.drop_all(engine)
    migrate(engine)
    with Session.begin() as db:
        for role in Role:
            email = f"{role.value}@demo.local"
            db.add(Account(email=email, role=role.value, password_hash=hash_password(PASSWORD)))
        judgement_state.get_state(db)
        dataset, _ = save_in(db, PROFILE["seed_name"], demo_rows(), "seed", audit=False)
        batch, _ = save_blind_batch(db, BLIND_SEED_NAME, blind_demo_rows(), "seed", audit=False)
        ids = {"dataset_id": dataset.id, "batch_id": batch.id}
    yield ids
    Base.metadata.drop_all(engine)


@pytest.fixture
def client(isolated_database):
    with TestClient(app) as test_client:
        yield test_client


def login(client, role="analyst"):
    response = client.post("/api/auth/login", json={
        "email": f"{role}@demo.local", "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["token"]


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def analyst_headers(client):
    return auth_headers(login(client, "analyst"))


@pytest.fixture
def reviewer_headers(client):
    return auth_headers(login(client, "reviewer"))


@pytest.fixture
def viewer_headers(client):
    return auth_headers(login(client, "viewer"))
