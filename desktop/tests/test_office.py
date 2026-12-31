"""The factory PC and the real Admin server, talking over HTTP on this computer."""
import socket
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "admin"))
from server.app import create_app as admin_app  # noqa: E402
from server.store import Store as AdminStore  # noqa: E402

from scanner import engine as engine_module  # noqa: E402
from scanner.identify.teach import TeachError  # noqa: E402
from tests.test_engine import FRAME, FakeJudge, ears, engine, until, view, web  # noqa: E402, F401

KEY = "k" * 40


@pytest.fixture
def admin(tmp_path):
    store = AdminStore(tmp_path / "admin")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(admin_app(store, "a long password", KEY, local=True), port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    assert until(lambda: server.started)
    store.address = f"http://127.0.0.1:{port}"
    yield store
    server.should_exit = True
    thread.join(5)
    store.close()


@pytest.fixture
def linked(engine, admin, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine.office, "EVERY", 0.1)
    monkeypatch.setattr(engine_module, "from_photo", lambda judge, photo: view())
    engine.configure(office_url=admin.address, office_key=KEY)
    engine.office.wake()
    assert until(lambda: engine.office.status == "ok")
    return engine


JPEG = cv2.imencode(".jpg", np.full((200, 300, 3), 90, np.uint8))[1].tobytes()


def names(engine):  # noqa: F811
    return {p.name for p in engine.products}


def test_an_item_added_in_the_office_reaches_the_factory_and_reports_back(linked, admin):
    assert until(lambda: [p["name"] for p in admin.products()] == ["Ginger 100g"])  # already on the PC
    made = admin.add_product("Vanilla 100g")
    photo = admin.add_photo(made, JPEG)
    seen = lambda: next(p for p in admin.products() if p["id"] == made)["report"]  # noqa: E731
    assert until(lambda: seen() and seen()["ready"] and photo in seen()["photos"])
    one = seen()["views"][0]
    assert one["words"] == [{"text": "GINGER", "required": True}]

    admin.set_words(made, one["id"], [])
    assert until(lambda: seen()["views"][0]["words"] == [{"text": "GINGER", "required": False}])
    admin.rename(made, "Vanilla 200g")
    assert until(lambda: "Vanilla 200g" in names(linked))
    admin.delete_photo(photo)
    assert until(lambda: seen()["views"] == [])
    admin.delete(made)
    assert until(lambda: names(linked) == {"Ginger 100g"})
    time.sleep(0.4)
    assert len(admin.products()) == 1  # it does not come back


def test_a_running_line_is_left_alone_until_it_stops(linked, admin):
    linked.scan(True)
    admin.add_product("Vanilla 100g")
    time.sleep(0.5)
    assert names(linked) == {"Ginger 100g"} and linked.running and linked.fault is None
    linked.scan(False)
    assert until(lambda: "Vanilla 100g" in names(linked))


def test_counts_arrive_once_even_after_the_internet_was_down(linked, admin, monkeypatch):
    address = linked.settings["office_url"]
    linked.configure(office_url="http://127.0.0.1:9")
    linked.office.wake()
    assert until(lambda: linked.office.status == "offline", 10)
    for verdict in ("ok", "ok", "wrong", "unsure"):
        linked.store.add_event(verdict, "r", "", "x", FRAME, 1)
    old = linked.store.add_event("wrong", "r", "", "x", None, 1)
    linked.store._db.execute("UPDATE events SET at=at-10*86400 WHERE id=?", (old,))
    linked.scan(True)  # scanning does not need the office
    linked.scan(False)
    linked.configure(office_url=address)
    linked.office.wake()
    assert until(lambda: linked.office.status == "ok" and len(admin.summary()["days"]) == 2, 10)
    time.sleep(0.4)
    old_day, today = admin.summary()["days"]
    assert (old_day["wrong"], old_day["ok"]) == (1, 0)
    assert (today["ok"], today["wrong"], today["unsure"]) == (2, 1, 1)


def test_a_bad_photo_is_reported_and_not_tried_forever(linked, admin, monkeypatch):
    tries = []

    def fail(judge, photo):
        tries.append(1)
        raise TeachError("photo_too_small")

    monkeypatch.setattr(engine_module, "from_photo", fail)
    made = admin.add_product("Soap")
    photo = admin.add_photo(made, JPEG)
    seen = lambda: next(p for p in admin.products() if p["id"] == made)["report"]  # noqa: E731
    assert until(lambda: seen() and seen()["photos"].get(photo) == "photo_too_small")
    time.sleep(0.4)
    assert len(tries) == 1 and not seen()["ready"]


def test_a_wrong_key_is_refused(engine, admin):  # noqa: F811
    engine.configure(office_url=admin.address, office_key="x" * 40)
    engine.office.wake()
    assert until(lambda: engine.office.status == "refused")
    assert admin.products() == []


def test_the_dashboard_protects_the_key_and_leaves_items_to_the_office(web, engine):  # noqa: F811
    assert web.put("/api/office", json={"url": "http://office.example", "key": KEY}).json()["error"] == "needs_https"
    assert web.put("/api/office", json={"url": "https://office.invalid"}).json()["error"] == "needs_key"
    assert web.put("/api/office", json={"url": "https://office.invalid", "key": KEY}).status_code == 200
    assert KEY not in web.get("/api/settings").text and KEY not in web.get("/api/state").text
    assert web.put("/api/office", json={"url": "https://office.invalid"}).status_code == 200
    assert web.put("/api/office", json={"url": "https://other.invalid"}).json()["error"] == "needs_key"
    assert web.post("/api/products", json={"name": "Soap"}).json()["error"] == "office_does_this"
    assert web.put("/api/office", json={"url": ""}).status_code == 200
    assert engine.settings["office_key"] == "" and web.post("/api/products", json={"name": "Soap"}).status_code == 200
