"""Maintenance job execution with explicit injected persistence and task ports.

The caller owns the lock claim and read-only preview. Apply cooperatively
honors cancellation at the same task boundaries as the service facade.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class MaintenanceRunner:
    tasks_for: Callable[[str | None], list[dict]]
    load_status: Callable[[], dict]
    save_status: Callable[[dict], None]
    now: Callable[[], str]
    cancel_requested: Callable[[], bool]
    report_meta: Callable[[dict], dict]
    provider_available: Callable[[list[str]], bool]
    script_exists: Callable[[str], bool]
    execute: Callable[[list[str]], tuple[int, str]]
    append_run: Callable[[dict], None]
    finish_job_record: Callable[[dict], None]
    release_lock: Callable[[], None]

    def request_cancel(self) -> tuple[bool, dict]:
        status = self.load_status()
        if status.get("state") != "running":
            return False, status
        status["cancel_requested"] = True
        status["cancel_requested_at"] = self.now()
        status["last_error"] = "cancellation requested"
        self.save_status(status)
        return True, status

    def apply(self, task_id: str | None = None, record_job: bool = False) -> dict:
        try:
            tasks = self.tasks_for(task_id)
            status = self.load_status()
            status["state"] = "running"
            status["task_id"] = task_id or status.get("task_id") or "all"
            status["last_run_started"] = status.get("last_run_started") or self.now()
            status["last_run_finished"] = None
            status["last_error"] = None
            status["steps"] = []
            self.save_status(status)

            success = True
            cancelled = False
            for task in tasks:
                if self.cancel_requested():
                    cancelled = True
                    status = self.load_status()
                    break

                step = {
                    "id": task["id"],
                    "name": task["name"],
                    "status": "pending",
                    "summary": "",
                    "finished_at": None,
                    "report": self.report_meta(task),
                }

                requires_any = task.get("requires_any")
                if requires_any and not self.provider_available(requires_any):
                    step["status"] = "skipped"
                    step["summary"] = "missing API key"
                    step["finished_at"] = self.now()
                    status["steps"].append(step)
                    self.save_status(status)
                    if self.cancel_requested():
                        cancelled = True
                        status = self.load_status()
                        break
                    continue

                if not self.script_exists(task["cmd"][0]):
                    step["status"] = "skipped"
                    step["summary"] = "script missing"
                    step["finished_at"] = self.now()
                    status["steps"].append(step)
                    self.save_status(status)
                    if self.cancel_requested():
                        cancelled = True
                        status = self.load_status()
                        break
                    continue

                code, summary = self.execute(task["cmd"])
                if code == 0:
                    step["status"] = "success"
                    step["summary"] = summary
                else:
                    step["status"] = "failed"
                    step["summary"] = summary or f"exit code {code}"
                    success = False
                current_status = self.load_status()
                if current_status.get("cancel_requested"):
                    status["cancel_requested"] = True
                    status["cancel_requested_at"] = current_status.get("cancel_requested_at")
                step["finished_at"] = self.now()
                status["steps"].append(step)
                self.save_status(status)

                if not success:
                    status["last_error"] = f"{task['name']} failed"
                    break

                if self.cancel_requested():
                    cancelled = True
                    status = self.load_status()
                    break

            status["last_run_finished"] = self.now()
            if cancelled:
                status["state"] = "cancelled"
                status["last_error"] = "maintenance cancelled"
                status["cancel_requested"] = False
            elif success:
                status["state"] = "success"
                status["last_success_at"] = status["last_run_finished"]
            else:
                status["state"] = "failed"
            self.append_run(status)
            if record_job:
                self.finish_job_record(status)
            self.save_status(status)
            return status
        finally:
            self.release_lock()
