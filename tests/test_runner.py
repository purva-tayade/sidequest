"""The task runner: dependency order, parallel independent tasks, failures name the task."""
import threading
import time

import pytest

from sidequest.crew import Task, TaskFailed, run_tasks


def test_dependent_task_waits_and_receives_results():
    events = []

    def a(_):
        time.sleep(0.2); events.append(("a_end", time.time())); return "A"

    def b(_):
        time.sleep(0.2); events.append(("b_end", time.time())); return "B"

    def c(ctx):
        events.append(("c_start", time.time())); return ctx

    res = run_tasks([Task("a", "Agent A", a), Task("b", "Agent B", b), Task("c", "Agent C", c, depends_on=("a", "b"))])
    t = dict(events)
    assert t["c_start"] >= max(t["a_end"], t["b_end"])
    assert res["c"] == {"a": "A", "b": "B"}


def test_independent_tasks_run_at_the_same_time():
    running, overlap = [0], [False]
    lock = threading.Lock()

    def work(_):
        with lock:
            running[0] += 1
            overlap[0] |= running[0] > 1
        time.sleep(0.2)
        with lock:
            running[0] -= 1

    start = time.time()
    run_tasks([Task("a", "A", work), Task("b", "B", work)])
    assert overlap[0] and time.time() - start < 0.35


def test_failure_names_the_task_and_dependents_never_start():
    started = []

    def boom(_):
        raise RuntimeError("page unreachable")

    with pytest.raises(TaskFailed) as e:
        run_tasks([Task("research", "Job researcher", boom),
                   Task("strategy", "Resume strategist", lambda _: started.append(1), depends_on=("research",))])
    assert "research" in str(e.value) and "page unreachable" in str(e.value)
    assert not started


@pytest.mark.parametrize("tasks, msg", [
    ([Task("a", "A", lambda _: 1, depends_on=("nope",))], "unknown"),
    ([Task("a", "A", lambda _: 1, depends_on=("b",)), Task("b", "B", lambda _: 1, depends_on=("a",))], "cycle"),
    ([Task("a", "A", lambda _: 1), Task("a", "A", lambda _: 1)], "duplicate"),
])
def test_bad_task_lists_are_refused_before_running(tasks, msg):
    with pytest.raises(ValueError, match=msg):
        run_tasks(tasks)


def test_step_log_names_each_agent(caplog):
    caplog.set_level("INFO", logger="sidequest")
    run_tasks([Task("a", "Job researcher", lambda _: 1), Task("b", "Profiler", lambda _: 2)])
    assert "[Job researcher] starting a" in caplog.text and "[Profiler] finished b" in caplog.text
