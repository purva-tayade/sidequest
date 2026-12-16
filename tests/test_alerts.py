from sidequest.alerts import Alerts


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def make(tmp_path):
    sent, clock = [], Clock()
    return Alerts(tmp_path, send=lambda title, msg: sent.append((title, msg)), clock=clock), sent, clock


def test_waits_before_alerting_and_alerts_once(tmp_path):
    a, sent, clock = make(tmp_path)
    for _ in range(6):  # every 5 minutes for 25 minutes: still under the 30-minute threshold
        a.failing("website", "down", "can't connect", after_minutes=30)
        clock.t += 300
    assert sent == []
    a.failing("website", "down", "can't connect", after_minutes=30)  # 30 minutes in
    a.failing("website", "down", "can't connect", after_minutes=30)
    assert sent == [("down", "can't connect (failing for 30 min)")]


def test_recovery_is_announced_only_after_an_alert(tmp_path):
    a, sent, clock = make(tmp_path)
    a.failing("website", "down", "x", after_minutes=30)
    a.ok("website", "back", "y")  # a short blip: no alert, no recovery message
    assert sent == []
    a.failing("website", "down", "x", after_minutes=30)
    clock.t += 1800
    a.failing("website", "down", "x", after_minutes=30)
    a.ok("website", "back", "y")
    a.ok("website", "back", "y")
    assert [t for t, _ in sent] == ["down", "back"]


def test_immediate_alerts_and_separate_keys(tmp_path):
    a, sent, _ = make(tmp_path)
    a.failing("worker", "crashed", "boom")
    a.failing("worker", "crashed", "boom")
    a.failing("website", "down", "x", after_minutes=30)
    assert sent == [("crashed", "boom")]


def test_survives_a_corrupt_state_file(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "alerts.json").write_text("{not json")
    a, sent, _ = make(tmp_path)
    a.failing("worker", "crashed", "boom")
    assert sent == [("crashed", "boom")]
