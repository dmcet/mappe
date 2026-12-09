"""Job-search-only mode (APP_SEARCH_ONLY=1): the search works, no application is built."""

import pytest
from sqlmodel import Session

from mappe.config import DEFAULT_CONFIG_PATH, load_settings
from mappe.db import CV, Run, get_engine, init_engine
from mappe.runner.engine import Engine
from mappe.runner.states import CVStatus, RunStatus
from tests.test_search_web import search
from tests.test_web import confirmed_cv


@pytest.fixture
def search_only(monkeypatch):
    monkeypatch.setenv("APP_SEARCH_ONLY", "1")


def test_flag_comes_from_the_environment(monkeypatch):
    assert load_settings(DEFAULT_CONFIG_PATH).search_only is False
    monkeypatch.setenv("APP_SEARCH_ONLY", "true")
    assert load_settings(DEFAULT_CONFIG_PATH).search_only is True


def test_engine_neither_resumes_nor_queues_applications(tmp_path, search_only, caplog):
    db = init_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(db) as session:
        cv = CV(label="a", markdown="#", status=CVStatus.PARSING)
        session.add(cv)
        session.commit()
        run = Run(cv_id=cv.id, status=RunStatus.REVIEWING)
        session.add(run)
        session.commit()
        cv_id, run_id = cv.id, run.id

    eng = Engine(load_settings(DEFAULT_CONFIG_PATH))
    eng._requeue_interrupted()
    assert eng.queued() == [{"kind": "cv", "id": cv_id}]  # the CV is still parsed

    eng.enqueue(run_id)
    assert not eng.is_busy("run", run_id)
    assert f"application {run_id} stays where it is" in caplog.text
    with Session(db) as session:
        assert session.get(Run, run_id).status == RunStatus.REVIEWING  # untouched


def test_search_works_but_applications_are_refused(search_only, client, job_apis):
    assert client.get("/health").json()["search_only"] is True
    assert client.get("/api/status").json()["search_only"] is True

    cv_id = confirmed_cv(client)  # parsing, confirming and role suggestions still work
    resp = client.post("/api/runs", json={"cv_id": cv_id, "listing_text": "Wir suchen ..."})
    assert resp.status_code == 409 and "job-search-only" in resp.json()["detail"]

    data = search(client, cv_id, sources=["ba", "arbeitnow"])
    hit_id = data["results"][0]["hit"]["id"]
    resp = client.post(f"/api/searches/{data['id']}/apply", json={"hit_ids": [hit_id]})
    assert resp.status_code == 409
    assert client.get("/api/runs").json() == []
    assert client.post(f"/api/job-hits/{hit_id}/dismiss").json()["status"] == "dismissed"


def test_paused_applications_stay_readable_and_can_only_be_declined(search_only, client):
    cv_id = confirmed_cv(client)
    with Session(get_engine()) as session:
        runs = [Run(cv_id=cv_id, status=RunStatus.STOPPED_BY_REQUIREMENTS) for _ in range(2)]
        session.add_all(runs)
        session.commit()
        first, second = (r.id for r in runs)

    assert client.get(f"/api/runs/{first}").json()["status"] == "stopped_by_requirements"
    assert client.post(f"/api/runs/{first}/continue").status_code == 409
    assert client.get(f"/api/runs/{first}").json()["status"] == "stopped_by_requirements"
    assert client.post(f"/api/runs/{second}/decline").json()["status"] == "declined"
    assert client.delete(f"/api/runs/{second}").status_code == 204
