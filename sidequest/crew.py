"""Run agents as tasks in dependency order.

Each task names the tasks whose results it needs. Tasks with nothing left to wait for run at the same time;
a task starts only when every task it depends on has finished, and it receives their results.
The step log names the agent working on each task.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger("sidequest")


@dataclass(frozen=True)
class Task:
    name: str
    agent: str  # shown in the step log, e.g. "Job researcher"
    run: Callable[[dict[str, Any]], Any]  # called with {dependency name: its result}
    depends_on: tuple[str, ...] = ()


class TaskFailed(RuntimeError):
    def __init__(self, task: Task, cause: BaseException):
        super().__init__(f"task '{task.name}' ({task.agent}) failed: {cause}")
        self.task = task
        self.cause = cause


def _check(tasks: list[Task]) -> None:
    names = [t.name for t in tasks]
    if len(set(names)) != len(names):
        raise ValueError(f"duplicate task names: {names}")
    for t in tasks:
        missing = [d for d in t.depends_on if d not in names]
        if missing:
            raise ValueError(f"task '{t.name}' depends on unknown task(s): {', '.join(missing)}")
    # Cycle check: repeatedly remove tasks whose dependencies are all removed.
    left = {t.name: set(t.depends_on) for t in tasks}
    while left:
        free = [n for n, deps in left.items() if not deps & left.keys()]
        if not free:
            raise ValueError(f"tasks depend on each other in a cycle: {', '.join(sorted(left))}")
        for n in free:
            del left[n]


def run_tasks(tasks: list[Task], max_workers: int = 4) -> dict[str, Any]:
    """Run every task; return {task name: result}. Raises TaskFailed naming the first task that failed."""
    _check(tasks)
    results: dict[str, Any] = {}
    waiting = list(tasks)
    running: dict[Future, tuple[Task, float]] = {}
    ex = ThreadPoolExecutor(max_workers=max_workers)
    try:
        while waiting or running:
            for t in [t for t in waiting if all(d in results for d in t.depends_on)]:
                waiting.remove(t)
                log.info("[%s] starting %s", t.agent, t.name)
                ctx = {d: results[d] for d in t.depends_on}
                running[ex.submit(t.run, ctx)] = (t, time.time())
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for f in done:
                t, start = running.pop(f)
                if f.exception() is not None:
                    raise TaskFailed(t, f.exception()) from f.exception()
                results[t.name] = f.result()
                log.info("[%s] finished %s (%.1f s)", t.agent, t.name, time.time() - start)
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    return results
