"""Verify maintenance orchestration with in-memory ports; no real I/O."""

from __future__ import annotations

from copy import deepcopy

import pytest

from api.services.maintenance_runner import MaintenanceRunner


def task(identifier, *, requires=None):
    return {
        "id": identifier,
        "name": identifier.capitalize(),
        "cmd": [identifier + ".py"],
        "requires_any": requires,
    }


class Harness:
    def __init__(self, tasks):
        self.status = {"state": "running", "last_run_started": "started", "steps": []}
        self.tasks = tasks
        self.events = []
        self.available = False
        self.missing_scripts = set()
        self.result = {}
        self.on_execute = None
        self.runner = MaintenanceRunner(
            tasks_for=self.select,
            load_status=lambda: deepcopy(self.status),
            save_status=self.save,
            now=lambda: "now",
            cancel_requested=lambda: bool(self.status.get("cancel_requested")),
            report_meta=lambda selected: {"id": selected["id"]},
            provider_available=lambda _: self.available,
            script_exists=lambda path: path not in self.missing_scripts,
            execute=self.execute,
            append_run=lambda s: self.events.append(("history", s["state"])),
            finish_job_record=lambda s: self.events.append(("durable", s["state"])),
            release_lock=lambda: self.events.append(("release",)),
        )

    def select(self, selection):
        self.events.append(("select", selection))
        return (
            self.tasks
            if selection in (None, "all")
            else [t for t in self.tasks if t["id"] == selection]
        )

    def save(self, status):
        self.status = deepcopy(status)
        self.events.append(("save", status["state"], len(status.get("steps", []))))

    def execute(self, command):
        self.events.append(("execute", command[0]))
        if self.on_execute:
            self.on_execute()
        return self.result.get(command[0], (0, "done"))


def test_apply_skips_missing_provider_or_script_and_persists_success_in_order():
    h = Harness([task("provider", requires=["SYNTHETIC_KEY"]), task("missing"), task("safe")])
    h.missing_scripts.add("missing.py")
    status = h.runner.apply("all", record_job=True)
    assert [s["status"] for s in status["steps"]] == ["skipped", "skipped", "success"]
    assert [s["summary"] for s in status["steps"]] == ["missing API key", "script missing", "done"]
    assert [s["report"] for s in status["steps"]] == [
        {"id": "provider"},
        {"id": "missing"},
        {"id": "safe"},
    ]
    assert status["state"] == "success"
    assert status["last_success_at"] == status["last_run_finished"] == "now"
    assert h.events == [
        ("select", "all"),
        ("save", "running", 0),
        ("save", "running", 1),
        ("save", "running", 2),
        ("execute", "safe.py"),
        ("save", "running", 3),
        ("history", "success"),
        ("durable", "success"),
        ("save", "success", 3),
        ("release",),
    ]


@pytest.mark.parametrize(
    ("output", "summary"), [("", "exit code 12"), ("diagnostic", "diagnostic")]
)
def test_failure_stops_later_tasks_and_does_not_record_unrequested_durable_job(output, summary):
    h = Harness([task("first"), task("second")])
    h.result["first.py"] = (12, output)
    status = h.runner.apply()
    assert status["state"] == "failed"
    assert status["last_error"] == "First failed"
    assert status["steps"][0]["summary"] == summary
    assert ("execute", "second.py") not in h.events
    assert not any(e[0] == "durable" for e in h.events)
    assert h.events[-1] == ("release",)


def test_single_task_select_does_not_execute_other_tasks():
    h = Harness([task("one"), task("two")])
    status = h.runner.apply("two")
    assert status["task_id"] == "two"
    assert [s["id"] for s in status["steps"]] == ["two"]
    assert ("execute", "one.py") not in h.events


def test_cancellation_before_task_and_idle_request():
    h = Harness([task("first")])
    h.status["state"] = "idle"
    assert h.runner.request_cancel() == (False, h.status)
    assert h.events == []
    h.status["state"] = "running"
    requested, status = h.runner.request_cancel()
    assert requested and status["cancel_requested"] and status["cancel_requested_at"] == "now"
    status = h.runner.apply(record_job=True)
    assert status["state"] == "cancelled"
    assert not status["cancel_requested"]
    assert status["steps"] == []
    assert ("execute", "first.py") not in h.events
    assert ("durable", "cancelled") in h.events
    assert h.events[-1] == ("release",)


def test_cancellation_while_task_runs_keeps_completed_step_and_stops_next():
    h = Harness([task("first"), task("second")])
    h.on_execute = h.runner.request_cancel
    status = h.runner.apply()
    assert status["state"] == "cancelled"
    assert status["last_error"] == "maintenance cancelled"
    assert status["cancel_requested_at"] == "now"
    assert [s["status"] for s in status["steps"]] == ["success"]
    assert ("execute", "second.py") not in h.events
    assert h.events[-1] == ("release",)


def test_unexpected_execution_error_releases_lock_without_claiming_success():
    h = Harness([task("first"), task("second")])

    def explode():
        raise RuntimeError("synthetic failure")

    h.on_execute = explode
    with pytest.raises(RuntimeError, match="synthetic failure"):
        h.runner.apply(record_job=True)
    assert h.events[-1] == ("release",)
    assert not any(e[0] in {"history", "durable"} for e in h.events)


def test_preview_service_never_constructs_runner(client, monkeypatch):
    from api.services import vault_update

    def forbidden():
        pytest.fail("Preview must not construct the apply runner")

    monkeypatch.setattr(vault_update, "_maintenance_runner", forbidden)
    response = client.get("/api/collection-health/update/preview")
    assert response.status_code == 200
    preview = response.json()
    assert {t["id"] for t in preview["tasks"]} == {"genres", "moods", "posters", "backdrops"}
