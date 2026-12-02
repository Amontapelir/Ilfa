"""Общие фикстуры: демо-база на синтетических файлах во временной папке."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ilfa import config
from ilfa.db import connect
from ilfa.ingest.loader import ingest
from ilfa.pipeline import run_build, run_recommend
from make_sample import make_sample

TOKEN = "test-token"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Подменяет пути и токен на временные."""
    monkeypatch.setenv("ILFA_DB", str(tmp_path / "test.duckdb"))
    monkeypatch.setenv("ILFA_QUARANTINE", str(tmp_path / "quarantine"))
    monkeypatch.setenv("ILFA_API_TOKEN", TOKEN)
    return tmp_path


@pytest.fixture
def sample_dir(env):
    make_sample(env / "sample")
    return env / "sample"


@pytest.fixture
def demo_db(env, sample_dir):
    """База после ingest → build → recommend на пяти синтетических карточках."""
    con = connect()
    ingest(con, sample_dir)
    run_build(con)
    run_recommend(con, demo_consent=True)
    con.close()
    return config.db_path()


@pytest.fixture
def client(demo_db):
    return TestClient(__import__("ilfa.api.main", fromlist=["app"]).app)


def headers(role: str = "admin", token: str = TOKEN) -> dict[str, str]:
    return {"X-Role": role, "X-Token": token}
