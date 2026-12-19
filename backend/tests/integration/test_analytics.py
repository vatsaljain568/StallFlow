import time
from datetime import UTC, datetime

from sqlalchemy import text

from app.worker.__main__ import run_once
from tests.conftest import bearer
from tests.integration.helpers import current, participant, url
from tests.integration.test_assistance import ask, assign, opened
from tests.integration.test_operations import call, live, post

SMALL = {"vendors": 8, "bays": 2, "helpers": 3, "cutoff": 200, "opening": 260, "disruption_at": 80}


def analytics(api, event, user="alice"):
    return api.http.get(url(event, "/analytics"), headers=bearer(user))


def queue(api, event, seed=1, scenario="DEFAULT", small=True):
    response = api.http.post(
        url(event, "/benchmark"), json={"seed": seed, "scenario": scenario}, headers=bearer()
    )
    if response.status_code == 202 and small:
        with api.app.state.sessions.begin() as session:
            session.execute(
                text("update benchmark_runs set inputs = cast(:inputs as jsonb) where id = :id"),
                {
                    "inputs": '{"params": ' + str(SMALL).replace("'", '"') + "}",
                    "id": response.json()["run_id"],
                },
            )
    return response


def work(api):
    while run_once(api.app.state.sessions, api.app.state.settings):
        pass


def test_analytics_are_empty_but_well_formed_before_anything_happens(api):
    event = api.event()
    body = analytics(api, event).json()
    assert body["event_id"] == event["id"] and body["premium"] is None
    assert body["actual"]["vendors_total"] == 0 and body["actual"]["ready_count"] == 0
    assert body["actual"]["wait_min"] == {"mean": None, "max": None, "sample_size": 0}
    assert body["projected"]["denominator"] == 0
    assert body["schedule"] == {"published_versions": 0, "replans": 0}
    assert body["assistance"]["request_count"] == 0
    assert body["assistance"]["resolution_min"]["sample_size"] == 0


def test_analytics_belong_to_the_organiser_of_that_event(api):
    event = api.event()
    assert analytics(api, event, user="bob").status_code == 404
    assert api.http.get(url(event, "/analytics")).status_code == 401
    client, _ = participant(api, event, "VENDOR", api.subject(event["id"], "VENDOR"))
    assert client.get(url(event, "/analytics")).status_code == 403


def test_analytics_count_real_events_with_denominators(api):
    event, (first, second), _, _ = live(api, vendors=2)
    for vendor in (first, second):
        client, headers = participant(api, event, "VENDOR", vendor)
        client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    called = call(api, event, first).json()
    body = {"operation_id": called["operation_id"]}
    post(api, event, f"/vendors/{first}/unloading/start", body)
    time.sleep(1.1)
    post(api, event, f"/vendors/{first}/unloading/finish", body)
    client, headers = participant(api, event, "VENDOR", first)
    client.post(url(event, f"/vendors/{first}/ready"), json={}, headers=headers)

    data = analytics(api, event).json()
    actual = data["actual"]
    assert actual["vendors_total"] == 2 and actual["ready_count"] == 1
    assert actual["ready_before_opening_count"] == 1
    assert actual["waiting_not_started_count"] == 1  # the second vendor checked in and waits
    assert actual["vendors_by_status"] == {"READY": 1, "WAITING": 1}
    assert actual["wait_min"]["sample_size"] == 1 and actual["wait_min"]["mean"] >= 0
    assert actual["setup_min"]["sample_size"] == 1
    assert 0 < actual["bay_utilisation_pct"] <= 100
    assert (
        data["projected"]["denominator"]
        == data["projected"]["on_time_count"]
        + data["projected"]["late_count"]
        + data["projected"]["unscheduled_count"]
    )
    assert data["schedule"]["published_versions"] == 1 and data["schedule"]["replans"] == 0
    started = datetime.fromisoformat(current(api, event)["setup_start_at"])
    assert datetime.fromisoformat(data["observed_from"]) == started
    assert started <= datetime.fromisoformat(data["observed_to"]) <= datetime.now(UTC)
    assert data["unresolved"]["planning_revision"] == current(api, event)["planning_revision"]
    assert data["unresolved"]["disruption_count"] == 0


def test_analytics_count_help_requests_and_how_long_they_took(api):
    event, (vendor,), crew, _ = opened(api)
    _, _, created = ask(api, event, vendor)
    request = created.json()["id"]
    assert assign(api, event, request, [crew[2]]).status_code == 200
    mid = analytics(api, event).json()["assistance"]
    assert mid["request_count"] == 1 and mid["resolved_count"] == 0
    helper, headers = participant(api, event, "VOLUNTEER", crew[2])
    helper.post(
        url(event, f"/assistance/{request}/resolve"),
        json={"resolution_note": "Done"},
        headers=headers,
    )
    done = analytics(api, event).json()["assistance"]
    assert done["resolved_count"] == 1 and done["resolution_min"]["sample_size"] == 1
    assert done["resolution_min"]["mean"] >= 0


def test_a_benchmark_only_runs_for_synthetic_events(api):
    real = api.event(is_synthetic=False)
    refused = api.http.post(url(real, "/benchmark"), json={"seed": 1}, headers=bearer())
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "NOT_SYNTHETIC"
    assert api.http.get(url(real, "/benchmark"), headers=bearer()).json()["items"] == []


def test_a_benchmark_is_queued_run_by_the_worker_and_never_touches_the_event(api):
    event = api.event()
    before = current(api, event)
    queued = queue(api, event, seed=11)
    assert queued.status_code == 202 and queued.json()["status"] == "QUEUED"
    run_id = queued.json()["run_id"]
    assert (
        api.http.get(url(event, f"/benchmark/{run_id}"), headers=bearer()).json()["status"]
        == "QUEUED"
    )
    work(api)
    run = api.http.get(url(event, f"/benchmark/{run_id}"), headers=bearer()).json()
    assert run["status"] == "DONE" and run["seed"] == 11 and run["scenario"] == "DEFAULT"
    assert run["completed_at"] and run["results"]["ortools_version"]
    assert set(run["results"]["policies"]) == {"FCFS", "CP_SAT"}
    assert run["results"]["comparison"] and run["results"]["inputs_sha256"]
    after = current(api, event)
    assert after["planning_revision"] == before["planning_revision"]
    assert after["stage"] == before["stage"]
    versions = api.http.get(url(event, "/schedules/published"), headers=bearer())
    assert versions.json()["schedule"] is None


def test_the_same_seed_gives_the_same_results(api):
    event = api.event()
    ids = [queue(api, event, seed=4).json()["run_id"] for _ in range(2)]
    work(api)
    first, second = (
        api.http.get(url(event, f"/benchmark/{i}"), headers=bearer()).json()["results"] for i in ids
    )
    assert first == second


def test_benchmark_runs_are_listed_newest_first_and_exported(api):
    event = api.event()
    one = queue(api, event, seed=1).json()["run_id"]
    two = queue(api, event, seed=2).json()["run_id"]
    work(api)
    listed = api.http.get(url(event, "/benchmark"), headers=bearer()).json()["items"]
    assert [r["run_id"] for r in listed] == [two, one]
    assert {"run_id", "seed", "scenario", "status", "created_at", "completed_at"} <= set(listed[0])
    assert "results" not in listed[0]
    csv = api.http.get(url(event, f"/benchmark/{one}/export.csv"), headers=bearer())
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    lines = csv.text.strip().splitlines()
    assert lines[0] == "metric,fcfs,cp_sat,better" and len(lines) > 5


def test_benchmark_requests_are_checked_and_scoped(api):
    event = api.event()
    bad = api.http.post(
        url(event, "/benchmark"), json={"seed": 1, "scenario": "NOPE"}, headers=bearer()
    )
    assert bad.status_code == 422
    negative = api.http.post(url(event, "/benchmark"), json={"seed": -1}, headers=bearer())
    assert negative.status_code == 422
    extra = api.http.post(
        url(event, "/benchmark"), json={"seed": 1, "params": {}}, headers=bearer()
    )
    assert extra.status_code == 422  # callers cannot set the scenario parameters
    run = queue(api, event, seed=1, small=False).json()["run_id"]
    assert api.http.get(url(event, f"/benchmark/{run}"), headers=bearer("bob")).status_code == 404
    other = api.event()
    assert api.http.get(url(other, f"/benchmark/{run}"), headers=bearer()).status_code == 404


def test_a_crashed_benchmark_is_retried_then_failed(api):
    event = api.event()
    run = queue(api, event, seed=1).json()["run_id"]
    with api.app.state.sessions.begin() as session:
        session.execute(
            text("update benchmark_runs set inputs = cast(:v as jsonb) where id = :id"),
            {"v": '{"params": {"vendors": "many"}}', "id": run},
        )
    work(api)
    failed = api.http.get(url(event, f"/benchmark/{run}"), headers=bearer()).json()
    assert failed["status"] == "FAILED" and failed["error_code"] == "BENCHMARK_ERROR"
