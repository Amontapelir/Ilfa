"""API и сквозной путь на синтетических данных."""
from decimal import Decimal

from conftest import headers
from ilfa import config
from ilfa.db import connect
from ilfa.ingest.loader import ingest
from ilfa.pipeline import run_build, run_recommend


def test_reingest_changes_nothing(env, sample_dir):
    con = connect()
    assert ingest(con, sample_dir).loaded == 5
    run_build(con)
    before = con.execute("SELECT COUNT(*), SUM(amount) FROM visit_services").fetchall()
    again = ingest(con, sample_dir)
    run_build(con)
    assert (again.loaded, again.skipped) == (0, 5)
    assert con.execute("SELECT COUNT(*), SUM(amount) FROM visit_services").fetchall() == before
    assert con.execute("SELECT COUNT(*) FROM import_files").fetchall()[0][0] == 5


def test_totals_match_files_and_quarantine_is_kept(demo_db):
    con = connect(demo_db)
    assert con.execute("SELECT SUM(amount) FROM visit_services").fetchall()[0][0] == Decimal("141600.00")
    assert con.execute("SELECT reason FROM quarantine").fetchall() == [("пустое название услуги",)]


def test_corrected_file_replaces_visit(env, sample_dir):
    con = connect()
    ingest(con, sample_dir)
    run_build(con)
    target = next(sample_dir.glob("*900004*"))
    new = bytearray(target.read_bytes())
    new[-1] ^= 1  # другой хеш, тот же номер визита
    (sample_dir / "исправленный.xls").write_bytes(bytes(new))
    assert ingest(con, sample_dir).loaded == 1
    rep, _ = run_build(con)
    assert rep.superseded == 1 and con.execute("SELECT COUNT(*) FROM visits").fetchall()[0][0] == 5


def test_unknown_header_is_reported_not_loaded(env, tmp_path):
    from xls_writer import write_xls
    bad = tmp_path / "bad"
    bad.mkdir()
    write_xls(bad / "x.xls", [["№", 1.0], ["Дата визита", "01.01.2026"], ["Наименование", "Что-то"]])
    con = connect()
    rep = ingest(con, bad)
    assert (rep.loaded, rep.failed) == (0, 1)
    assert con.execute("SELECT status FROM import_files").fetchall() == [("error",)]


def test_auth(client):
    assert client.get("/patients").status_code == 422          # нет заголовков
    assert client.get("/patients", headers=headers(token="x")).status_code == 401
    assert client.get("/patients", headers=headers("hacker")).status_code == 403
    assert client.get("/patients", headers=headers("head")).status_code == 403  # у руководителя нет списка
    assert client.get("/health").status_code == 200


def test_api_closed_without_token(client, monkeypatch):
    monkeypatch.setenv("ILFA_API_TOKEN", "")
    assert client.get("/segments", headers=headers(token="")).status_code == 503


def test_patients_pagination_and_total(client):
    r = client.get("/patients?limit=2", headers=headers()).json()
    assert r["total"] == 5 and len(r["items"]) == 2 and r["limit"] == 2
    assert client.get("/patients?limit=201", headers=headers()).status_code == 422
    assert client.get("/patients?limit=200", headers=headers()).status_code == 200
    items = client.get("/patients?limit=10", headers=headers()).json()["items"]
    assert [Decimal(i["monetary"]) for i in items] == sorted((Decimal(i["monetary"]) for i in items), reverse=True)


def test_segment_filter_and_sizes(client):
    seg = {s["code"]: s["size"] for s in client.get("/segments", headers=headers()).json()["items"]}
    assert seg["post_implant"] == 2 and seg["unfinished"] == 1 and seg["senior"] == 0
    r = client.get("/patients?segment=unfinished", headers=headers()).json()
    assert r["total"] == 1 and "unfinished" in r["items"][0]["segments"]


def test_patient_card_has_no_doctor_names_or_comments(client):
    card = client.get("/patients/1", headers=headers("doctor")).json()
    text = str(card)
    assert "Врач Тестов" not in text and "План:" not in text and "Имя 901" not in text
    assert card["visits"][0]["lines"][0]["doctor"].startswith("D") and card["recommendation"] is None
    marketer_card = client.get("/patients/1", headers=headers("analyst"))
    assert marketer_card.status_code == 403  # у аналитика нет карточки пациента
    assert card["segments"] and card["features"]["recency_days"] == 348
    assert client.get("/patients/999", headers=headers()).status_code == 404


def test_names_only_for_admin(client):
    assert "first_name" in client.get("/patients", headers=headers("admin")).json()["items"][0]
    assert "first_name" not in client.get("/patients", headers=headers("analyst")).json()["items"][0]
    msgs = client.get("/recommendations", headers=headers("marketer")).json()["items"]
    assert msgs and all("{Имя}" in m["message"] and "Имя 90" not in m["message"] for m in msgs)


def test_recommendations_queue(client):
    r = client.get("/recommendations", headers=headers()).json()
    ctl = client.get("/recommendations?group=control", headers=headers()).json()
    assert r["total"] + ctl["total"] == 4
    assert [i["priority"] for i in r["items"]] == sorted(i["priority"] for i in r["items"])


def test_analytics(client):
    h = headers("analyst")
    ltv = client.get("/analytics/ltv", headers=h).json()
    assert ltv["patients"] == 5 and ltv["revenue_total"] == "141600.00" and "допущение" in ltv["note"]
    svc = client.get("/analytics/services?limit=3", headers=h).json()
    assert svc["total"] >= 3 and len(svc["items"]) == 3
    assert Decimal(svc["items"][0]["revenue"]) >= Decimal(svc["items"][1]["revenue"])
    assert client.get("/analytics/overview", headers=h).json()["monthly"]
    assert client.get("/analytics/quality", headers=h).json()["quarantine"][0]["count"] == 1


def test_event_decline_sets_do_not_contact_and_stops_future_recommendation(client, demo_db):
    queue = client.get("/recommendations", headers=headers()).json()["items"]
    rec = queue[0]
    r = client.post(f"/recommendations/{rec['rec_id']}/events", json={"event_type": "declined"}, headers=headers())
    assert r.status_code == 201
    con = connect(demo_db)
    assert con.execute("SELECT do_not_contact FROM patients WHERE patient_id = ?", [rec["patient_id"]]).fetchall() == [(True,)]
    run_recommend(con, demo_consent=True)
    assert con.execute("SELECT COUNT(*) FROM recommendations WHERE patient_id = ? AND status = 'new'",
                       [rec["patient_id"]]).fetchall()[0][0] == 0
    assert client.post("/recommendations/1/events", json={"event_type": "nonsense"}, headers=headers()).status_code == 422
    assert client.post("/recommendations/999/events", json={"event_type": "booked"}, headers=headers()).status_code == 404
    assert client.post("/recommendations/1/events", json={"event_type": "booked"}, headers=headers("marketer")).status_code == 403


def test_control_group_cannot_be_contacted(client, demo_db):
    con = connect(demo_db)
    con.execute("UPDATE recommendations SET pilot_group = 'control' WHERE rec_id = 1")
    con.close()
    r = client.post("/recommendations/1/events", json={"event_type": "contacted"}, headers=headers())
    assert r.status_code == 409


def test_without_consent_recommendations_are_held(env, sample_dir):
    con = connect()
    ingest(con, sample_dir)
    run_build(con)
    run_recommend(con)  # без --demo-consent
    assert con.execute("SELECT DISTINCT status FROM recommendations").fetchall() == [("hold_no_consent",)]
    assert config.db_path().exists()
