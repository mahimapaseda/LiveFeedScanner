"""Engine, storage and API with a stand-in judge, so failures can be provoked quickly."""
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from scanner import engine as engine_module
from scanner.alerts import Alerts
from scanner.api import create_app
from scanner.camera import hide_password
from scanner.detect import Belt, Blob
from scanner.engine import Engine, EngineError
from scanner.identify.decide import Decision, Verdict
from scanner.identify.product import Product, View, Word
from scanner.store import RestoreError, Store
from scanner.track import Item

KEY = "test-key"
FRAME = np.full((360, 640, 3), 60, np.uint8)


class Ears:
    def __init__(self):
        self.heard = []

    def signal(self, kind):
        self.heard.append(kind)


class FakeJudge:
    verdict = Verdict.OK
    error = None
    delay = 0.0

    def judge(self, *_):
        time.sleep(self.delay)
        if self.error:
            raise self.error
        return Decision(self.verdict, "words")


class FakeCamera:
    alive = True

    def __init__(self, source):
        self.source = source

    def start(self):
        return self

    def stop(self):
        pass

    def read(self, after, timeout=0.5):
        time.sleep(0.01)
        return after + 1, FRAME


def view():
    return View("v" + str(time.perf_counter_ns()), np.zeros((320, 480, 3), np.uint8), [Word("GINGER", (0.1, 0.1, 0.9, 0.5))],
                np.ones((1, 384), np.float32), 0.5)


def item(number=1):
    return Item(number, Blob((300, 200), 100, 60, 0, True), 0.0, sizes=[(100, 60)], shots=[(1.0, FRAME[:60, :100])], submitted=True)


def until(condition, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def ears():
    return Ears()


@pytest.fixture
def engine(tmp_path, ears, monkeypatch):
    monkeypatch.setattr(engine_module, "Camera", FakeCamera)
    store = Store(tmp_path)
    product = store.add_product("Ginger 100g")
    store.add_view(product, view())
    store.save_belt(Belt.learn([FRAME] * 3))
    store.set(source="rtsp://admin:secret@10.0.0.5/live", active=[product])
    engine = Engine(store, Alerts([ears]), FakeJudge)
    engine.start()
    assert until(lambda: engine.fault is None)
    yield engine
    engine.stop()
    store.close()


def send(engine, one=None):
    with engine._lock:
        engine._ready(one or item())


@pytest.mark.parametrize("verdict, sounds", [(Verdict.OK, []), (Verdict.WRONG, ["wrong"]), (Verdict.UNSURE, ["unsure"])])
def test_one_item_gives_one_sound_and_one_record(engine, ears, verdict, sounds):
    engine.judge.verdict = verdict
    engine.scan(True)
    send(engine)
    assert until(lambda: engine.store.events())
    assert ears.heard == sounds
    event, = engine.store.events()
    assert event["verdict"] == verdict.value and engine.store.picture(event["id"]).is_file()


def test_nothing_is_judged_while_stopped(engine, ears):
    send(engine)
    time.sleep(0.4)
    assert not engine.store.events() and not ears.heard


def test_a_crash_in_the_ai_alerts_instead_of_passing(engine, ears):
    engine.judge.error = RuntimeError("boom")
    engine.scan(True)
    send(engine)
    assert until(lambda: ears.heard == ["unsure"])
    engine.judge.error = None
    send(engine, item(2))
    assert until(lambda: len(engine.store.events()) == 2)


def test_items_faster_than_the_pc_alert_instead_of_passing(engine, ears):
    engine.judge.delay = 0.5
    engine.scan(True)
    for n in range(10):
        send(engine, item(n))
    assert "unsure" in ears.heard
    assert engine.store.events()[0]["reason"] == "too_fast"


def test_a_pause_in_the_pictures_alerts_because_items_may_have_passed(engine, ears, monkeypatch):
    read = FakeCamera.read
    engine.scan(True)
    assert not until(lambda: engine.store.events(), 0.7)
    slow = iter([0.8])
    monkeypatch.setattr(FakeCamera, "read", lambda *a, **k: time.sleep(next(slow, 0)) or read(*a, **k))
    assert until(lambda: engine.store.events())
    time.sleep(0.3)
    assert [(e["verdict"], e["reason"]) for e in engine.store.events()] == [("unsure", "gap")]
    assert ears.heard == ["unsure"]


def test_a_full_disk_still_alerts(engine, ears, monkeypatch):
    engine.judge.verdict = Verdict.WRONG
    engine.scan(True)
    monkeypatch.setattr(engine.store, "add_event", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    send(engine)
    assert until(lambda: "wrong" in ears.heard)
    assert until(lambda: engine.fault == "disk")


def test_a_lost_camera_sounds_until_it_returns(engine, ears):
    engine.scan(True)
    engine.camera.alive = False
    assert until(lambda: ears.heard == ["fault"])
    assert engine.state()["fault"] == "camera_lost"
    engine.camera.alive = True
    assert until(lambda: ears.heard == ["fault", "quiet"])


def test_a_lost_camera_is_quiet_when_not_scanning(engine, ears):
    engine.camera.alive = False
    assert until(lambda: engine.fault == "camera_lost")
    time.sleep(0.6)
    assert not ears.heard


def test_sound_switch_during_a_fault(ears):
    alerts = Alerts([ears])
    alerts.fault(True)
    alerts.item("wrong")
    alerts.set_sound(False)
    alerts.set_sound(True)
    assert ears.heard == ["fault", "quiet", "fault"]


def test_scanning_needs_a_belt_and_a_ready_product(engine):
    engine.choose([])
    with pytest.raises(EngineError, match="no_product"):
        engine.scan(True)
    engine.choose([engine.products[0].id])
    engine.scan(True)
    for change in (lambda: engine.choose([]), lambda: engine.configure(source="0"), engine.learn_belt, lambda: engine.edit(lambda: None)):
        with pytest.raises(EngineError, match="stop_first"):
            change()


def test_scanning_continues_after_a_restart(engine, ears):
    engine.scan(True)
    again = Engine(engine.store, Alerts([ears]), FakeJudge)
    again.resume()
    assert again.running and again.expected()[0].name == "Ginger 100g" and again.belt is not None


# Storage ---------------------------------------------------------------------------------

def test_backup_and_restore(engine, tmp_path):
    engine.store.backup(tmp_path / "b.zip")
    engine.edit(lambda: engine.store.delete_product(engine.products[0].id))
    assert not engine.products
    engine.restore(tmp_path / "b.zip")
    assert [p.name for p in engine.products] == ["Ginger 100g"] and engine.products[0].ready
    (tmp_path / "bad.zip").write_bytes(b"nonsense")
    with pytest.raises(RestoreError):
        engine.restore(tmp_path / "bad.zip")
    assert engine.products


def test_old_pictures_are_deleted_but_records_stay(tmp_path):
    store = Store(tmp_path)
    for _ in range(3):
        store.add_event("wrong", "r", "", "x", FRAME, 1)
    assert store.clean_up(30, 10) == 0
    store._db.execute("UPDATE events SET at=at-40*86400 WHERE id=1")
    assert store.clean_up(30, 10) == 1
    assert store.clean_up(30, 0) == 2
    assert len(store.events()) == 3 and not list(store.pictures.iterdir())
    store.close()


# API -------------------------------------------------------------------------------------

@pytest.fixture
def web(engine):
    client = TestClient(create_app(engine, KEY), base_url="http://127.0.0.1")
    client.cookies.set("lfs_key", KEY)
    return client  # without "with": the engine is already running


def test_strangers_are_refused(engine):
    app = create_app(engine, KEY)
    assert TestClient(app, base_url="http://127.0.0.1").get("/api/state").status_code == 403
    evil = TestClient(app, base_url="http://evil.example")
    evil.cookies.set("lfs_key", KEY)
    assert evil.get("/api/state").status_code == 403
    assert TestClient(app, base_url="http://127.0.0.1").get("/open?given=no").status_code == 403


def test_the_camera_password_is_never_shown_or_lost(web, engine):
    shown = web.get("/api/settings").json()
    assert "secret" not in str(shown) and "pin" not in shown and "secret" not in web.get("/api/state").text
    assert web.put("/api/settings", json={"source": shown["source"], "sound": False}).status_code == 200
    assert engine.settings["source"].count("secret") == 1 and engine.settings["sound"] is False
    assert hide_password("rtsp://a:b@c/d") == "rtsp://a:***@c/d"


def test_pin_protects_changes_but_not_daily_work(web):
    assert web.put("/api/pin", json={"pin": "12"}).status_code == 422
    assert web.put("/api/pin", json={"pin": "4821"}).status_code == 200
    web.post("/api/lock")
    assert web.post("/api/products", json={"name": "X"}).status_code == 423
    assert web.get("/api/backup").status_code == 423
    assert web.post("/api/scan", json={"on": True}).status_code == 200
    web.post("/api/scan", json={"on": False})
    for _ in range(5):
        assert web.post("/api/unlock", json={"pin": "0000"}).json()["error"] == "wrong_pin"
    assert web.post("/api/unlock", json={"pin": "4821"}).json()["error"] == "wait"


def test_products_and_history_over_the_api(web, engine):
    assert web.post("/api/products", json={"name": "ginger 100G"}).json()["error"] == "name_taken"
    made = web.post("/api/products", json={"name": "Soap"}).json()["id"]
    assert web.post(f"/api/products/{made}/photos", files={"photo": b"nope"}).json()["error"] == "not_an_image"
    assert web.delete(f"/api/products/{made}").status_code == 200
    assert web.delete(f"/api/products/{made}").status_code == 404
    first = web.get("/api/products").json()[0]
    words = [w | {"required": False} for w in first["views"][0]["words"]]
    web.put(f"/api/views/{first['views'][0]['id']}/words", json=words)
    assert web.get("/api/products").json()[0]["ready"] is False

    event = engine.store.add_event("wrong", "other_word", "=1+1", "Ginger", FRAME, 5)
    assert web.post(f"/api/events/{event}/review", json={"answer": "right"}).status_code == 200
    assert web.get("/api/events").json()[0]["review"] == "right"
    assert web.get(f"/api/events/{event}/picture").headers["content-type"] == "image/jpeg"
    assert "'=1+1" in web.get("/api/report.csv").text


def test_live_updates(web):
    with web.websocket_connect("ws://127.0.0.1/api/live", headers={"cookie": f"lfs_key={KEY}"}) as socket:
        assert socket.receive_json()["running"] is False
