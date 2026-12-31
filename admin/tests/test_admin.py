import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from server.app import create_app
from server.store import Store

PASSWORD, KEY = "a long password", "k" * 40
FACTORY = {"Authorization": f"Bearer {KEY}"}


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path)
    yield store
    store.close()


@pytest.fixture
def app(store):
    return create_app(store, PASSWORD, KEY)


@pytest.fixture
def office(app):
    client = TestClient(app, base_url="https://admin.example")
    assert client.post("/api/sign-in", json={"password": PASSWORD}).status_code == 200
    return client


def report(**changes):
    return {"source": "a" * 32, "running": False, "products": [], "days": {}} | changes


def picture(size=(300, 200), kind="JPEG", **options):
    out = io.BytesIO()
    Image.new("RGB", size, "red").save(out, kind, **options)
    return out.getvalue()


def test_nothing_is_open_without_signing_in(app):
    stranger = TestClient(app, base_url="https://admin.example")
    for method, path in [("GET", "/api/summary"), ("GET", "/api/products"), ("POST", "/api/products"), ("GET", "/api/photos/x"), ("DELETE", "/api/products/x")]:
        assert stranger.request(method, path, json={"name": "x"} if method == "POST" else None).status_code == 401, path
    assert stranger.post("/api/factory/sync", json=report()).status_code == 401
    assert stranger.get("/api/factory/photos/x", headers={"Authorization": "Bearer no"}).status_code == 401
    for bad in ("", "1.x", "99999999999.00", "."):
        stranger.cookies.set("livefeed_admin", bad)
        assert stranger.get("/api/summary").status_code == 401


def test_office_cookie_does_not_work_as_factory_key_or_the_other_way(office, app):
    assert office.post("/api/factory/sync", json=report()).status_code == 401
    assert TestClient(app, base_url="https://admin.example").get("/api/summary", headers=FACTORY).status_code == 401


def test_the_session_cookie_is_locked_down(app):
    cookie = TestClient(app, base_url="https://admin.example").post("/api/sign-in", json={"password": PASSWORD}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie


def test_guessing_is_slowed_down_but_the_factory_keeps_working(app):
    client = TestClient(app, base_url="https://admin.example")
    codes = [client.post("/api/sign-in", json={"password": f"no{n}"}).status_code for n in range(12)]
    assert codes == [401] * 10 + [429] * 2
    assert client.post("/api/sign-in", json={"password": PASSWORD}).status_code == 429
    assert client.post("/api/factory/sync", json=report(), headers=FACTORY).status_code == 200


def test_weak_secrets_are_refused(store):
    for password, key in [("short", KEY), (PASSWORD, "short"), ("", "")]:
        with pytest.raises(SystemExit):
            create_app(store, password, key)


def test_items(office):
    made = office.post("/api/products", json={"name": " Vanilla 100g "}).json()["id"]
    assert office.post("/api/products", json={"name": "vanilla 100G"}).json()["error"] == "name_taken"
    assert office.post("/api/products", json={"name": "  "}).status_code == 422
    assert office.patch(f"/api/products/{made}", json={"name": "Vanilla 200g"}).status_code == 200
    photo = office.post(f"/api/products/{made}/photos", files={"photo": picture()}).json()["id"]
    assert office.get(f"/api/photos/{photo}").headers["content-type"] == "image/jpeg"
    assert office.post(f"/api/products/{made}/photos", files={"photo": b"<svg/>"}).json()["error"] == "not_an_image"
    assert office.post(f"/api/products/{made}/photos", files={"photo": picture((40, 40))}).json()["error"] == "photo_too_small"
    assert office.post("/api/products/none/photos", files={"photo": picture()}).status_code == 404
    assert office.delete(f"/api/products/{made}").status_code == 200
    assert office.get(f"/api/photos/{photo}").status_code == 404
    assert office.get("/api/products").json() == []
    assert office.post("/api/products", json={"name": "Vanilla 200g"}).status_code == 200  # the name is free again


def test_photos_lose_their_hidden_data_and_are_made_smaller(office, store):
    exif = Image.Exif()
    exif[0x010E] = "secret place"
    made = office.post("/api/products", json={"name": "A"}).json()["id"]
    photo = office.post(f"/api/products/{made}/photos", files={"photo": picture((4000, 2000), exif=exif)}).json()["id"]
    data = store.photo(photo)
    assert b"secret place" not in data and Image.open(io.BytesIO(data)).size == (1600, 800)


def test_counts_from_a_replaced_pc_are_added_and_repeats_are_not(office):
    send = lambda source, ok: office.post("/api/factory/sync", headers=FACTORY, json=report(  # noqa: E731
        source=source * 32, days={"2026-12-31": {"ok": ok, "wrong": 1}})).status_code
    assert [send("a", 5), send("a", 7), send("a", 7), send("b", 3)] == [200] * 4
    summary = office.get("/api/summary").json()
    assert summary["days"] == [{"day": "2026-12-31", "ok": 10, "wrong": 2, "unsure": 0}]
    assert summary["now"] - summary["seenAt"] < 5


def test_items_made_on_the_factory_pc_appear_and_deleted_ones_stay_gone(office):
    one = {"id": "b" * 32, "name": "Soap", "ready": True, "views": [], "photos": {}}
    office.post("/api/products", json={"name": "soap"})
    office.post("/api/factory/sync", headers=FACTORY, json=report(products=[one]))
    assert {p["name"] for p in office.get("/api/products").json()} == {"soap", "Soap (2)"}
    office.delete(f"/api/products/{one['id']}")
    answer = office.post("/api/factory/sync", headers=FACTORY, json=report(products=[one])).json()
    assert answer["gone"] == [one["id"]] and len(office.get("/api/products").json()) == 1


def test_bad_reports_and_big_uploads_are_refused(office):
    for bad in (report(source="x"), report(days={"today": {}}), report(days={"2026-12-31": {"ok": -1}}), {}):
        assert office.post("/api/factory/sync", headers=FACTORY, json=bad).status_code == 422
    assert office.post("/api/factory/sync", headers=FACTORY | {"content-length": "99000000"}, content=b"{}").status_code == 413


def test_data_survives_a_restart(tmp_path):
    first = Store(tmp_path)
    first.add_product("Ginger")
    first.close()
    second = Store(tmp_path)
    assert [p["name"] for p in second.products()] == ["Ginger"]
    second.close()
