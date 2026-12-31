"""The local web API and screen. Only this PC can reach it, and only with the start-up key."""
from __future__ import annotations

import asyncio
import csv
import hashlib
import hmac
import io
import os
import secrets
import sqlite3
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import cv2
import numpy as np
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.background import BackgroundTask

from .camera import hide_password
from .engine import Engine, EngineError
from .identify.ocr import normalise
from .identify.product import Product, Word
from .identify.teach import TeachError
from .office import SAFE
from .store import RestoreError

UI = Path(__file__).resolve().parent.parent / "ui"
COOKIE = "lfs_key"
MAX_UPLOAD = 25_000_000
UNLOCKED_FOR = 600  # seconds

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class NewName(BaseModel):
    name: Name


class WordIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
    box: tuple[float, float, float, float]
    required: bool


class Choice(BaseModel):
    products: list[str] = Field(max_length=50)


class Switch(BaseModel):
    on: bool


class Length(BaseModel):
    mm: float = Field(gt=5, lt=5000)


class Pin(BaseModel):
    pin: str = Field(max_length=20)


class NewPin(BaseModel):
    pin: Annotated[str, StringConstraints(pattern=r"^(\d{4,12})?$")]  # empty removes it


class Review(BaseModel):
    answer: Literal["right", "wrong"] | None


class SettingsIn(BaseModel):
    source: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    area: tuple[float, float, float, float] | None = None
    sound: bool | None = None
    language: Literal["si", "en"] | None = None
    keep_days: int | None = Field(None, ge=1, le=3650)
    keep_gb: float | None = Field(None, ge=0.5, le=2000)


class OfficeIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
    key: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


def hash_pin(pin: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return salt.hex() + ":" + hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def pin_matches(pin: str, stored: str) -> bool:
    return hmac.compare_digest(hash_pin(pin, bytes.fromhex(stored.split(":")[0])), stored)


def create_app(engine: Engine, key: str) -> FastAPI:
    lock = {"until": 0.0, "wrong": 0, "wait": 0.0}

    @asynccontextmanager
    async def life(_: FastAPI):
        engine.start()
        engine.resume()
        yield
        await asyncio.to_thread(engine.stop)

    app = FastAPI(title="LiveFeed Dashboard", lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)

    def allowed(connection) -> bool:
        # The Host check stops other web sites from reaching this server through the browser.
        host = connection.headers.get("host", "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost") and secrets.compare_digest(connection.cookies.get(COOKIE, ""), key)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.url.path == "/open" or allowed(request):
            if int(request.headers.get("content-length") or 0) > 40 * MAX_UPLOAD:
                return JSONResponse({"error": "too_big"}, 413)
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; frame-ancestors 'none'"
            return response
        return JSONResponse({"error": "not_allowed"}, 403)

    @app.exception_handler(EngineError)
    @app.exception_handler(TeachError)
    @app.exception_handler(RestoreError)
    async def known_problem(_: Request, error: ValueError):
        return JSONResponse({"error": str(error)}, 409)

    @app.exception_handler(sqlite3.IntegrityError)
    async def duplicate(_: Request, __):
        return JSONResponse({"error": "name_taken"}, 409)

    def unlocked() -> None:
        if engine.settings["pin"] and time.monotonic() > lock["until"]:
            raise HTTPException(423, "locked")
        lock["until"] = max(lock["until"], time.monotonic() + UNLOCKED_FOR) if engine.settings["pin"] else 0

    supervisor = [Depends(unlocked)]

    def made_here() -> None:
        """Once the office is linked, items are added and changed there, in one place."""
        if engine.office.linked:
            raise EngineError("office_does_this")

    items = [*supervisor, Depends(made_here)]

    @app.get("/open")
    def open_screen(request: Request, given: str = ""):
        host = request.headers.get("host", "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost") or not secrets.compare_digest(given, key):
            return JSONResponse({"error": "not_allowed"}, 403)
        response = RedirectResponse("/")
        response.set_cookie(COOKIE, key, httponly=True, samesite="strict")
        return response

    # Live ----------------------------------------------------------------------------------

    @app.get("/api/state")
    def state():
        return engine.state() | {"locked": bool(engine.settings["pin"]) and time.monotonic() > lock["until"],
                                 "hasPin": bool(engine.settings["pin"])}

    @app.websocket("/api/live")
    async def live(socket: WebSocket):
        if not allowed(socket):
            await socket.close(1008)
            return
        await socket.accept()
        loop, news = asyncio.get_running_loop(), asyncio.Event()
        stop = engine.listen(lambda: loop.call_soon_threadsafe(news.set))
        try:
            while True:
                news.clear()
                await socket.send_json(await asyncio.to_thread(state))
                try:
                    await asyncio.wait_for(news.wait(), 1)  # also a heartbeat for the screen
                except TimeoutError:
                    pass
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            stop()

    @app.get("/api/picture")
    async def picture(request: Request):
        async def parts():
            shown = -1
            while not await request.is_disconnected():
                number, data = engine.picture()
                if data and number != shown:
                    shown = number
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + data + b"\r\n"
                await asyncio.sleep(0.08)
        return StreamingResponse(parts(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.post("/api/scan")
    def scan(body: Switch):
        engine.scan(body.on)

    @app.post("/api/active")
    def active(body: Choice):
        engine.choose(body.products)

    @app.post("/api/alert/test")
    def test_alert():
        return {"ok": engine.alerts.test()}

    # Products ------------------------------------------------------------------------------

    def describe(product: Product) -> dict:
        return {"id": product.id, "name": product.name, "ready": product.ready, "views": [
            {"id": v.id, "taught": v.taught, "usable": v.usable, "size": v.size,
             "words": [{"text": w.text, "box": w.box, "required": w.required} for w in v.words]} for v in product.views]}

    def find(product_id: str) -> Product:
        for product in engine.products:
            if product.id == product_id:
                return product
        raise HTTPException(404, "not_found")

    @app.get("/api/products")
    def products():
        described = [describe(p) for p in engine.products]
        # Two products with the same required words cannot be told apart by reading.
        words = {p["id"]: {frozenset(w["text"] for w in v["words"] if w["required"]) for v in p["views"]} - {frozenset()} for p in described}
        for product in described:
            product["sameWordsAs"] = [o["name"] for o in described if o["id"] != product["id"] and words[o["id"]] & words[product["id"]]]
        return described

    @app.post("/api/products", dependencies=items)
    def add_product(body: NewName):
        return {"id": engine.edit(lambda: engine.store.add_product(body.name))}

    @app.patch("/api/products/{product_id}", dependencies=items)
    def rename_product(product_id: str, body: NewName):
        find(product_id)
        engine.edit(lambda: engine.store.rename_product(product_id, body.name))

    @app.delete("/api/products/{product_id}", dependencies=items)
    def delete_product(product_id: str):
        find(product_id)
        engine.edit(lambda: engine.store.delete_product(product_id))

    @app.post("/api/products/{product_id}/photos", dependencies=items)
    def add_photo(product_id: str, photo: Annotated[UploadFile, File()], crop: Annotated[str, Form()] = "0,0,1,1"):
        find(product_id)
        data = photo.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise EngineError("too_big")
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
        if image is None:
            raise EngineError("not_an_image")
        try:
            x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in crop.split(","))
        except ValueError:
            raise HTTPException(422, "bad_crop") from None
        h, w = image.shape[:2]
        image = image[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        if min(image.shape[:2]) < 60:
            raise TeachError("photo_too_small")
        engine.add_photo(product_id, image)

    @app.put("/api/views/{view_id}/words", dependencies=items)
    def set_words(view_id: str, body: list[WordIn]):
        words = [Word(w.text, w.box, w.required) for w in body if normalise(w.text)]
        engine.edit(lambda: engine.store.set_words(view_id, words))

    @app.delete("/api/views/{view_id}", dependencies=supervisor)
    def delete_view(view_id: str):
        if engine.office.linked and any(r["view_id"] == view_id for r in engine.store.office_photos().values()):
            raise EngineError("office_does_this")
        engine.edit(lambda: engine.store.delete_view(view_id))

    @app.get("/api/views/{view_id}/picture")
    def view_picture(view_id: str):
        for product in engine.products:
            for view in product.views:
                if view.id == view_id:
                    return Response(cv2.imencode(".jpg", view.reference)[1].tobytes(), media_type="image/jpeg")
        raise HTTPException(404, "not_found")

    @app.post("/api/products/{product_id}/teach", dependencies=supervisor)
    def teach(product_id: str):
        find(product_id)
        engine.teach_start(product_id)

    @app.post("/api/teach/finish", dependencies=supervisor)
    def teach_finish():
        engine.teach_finish()

    @app.post("/api/teach/cancel")
    def teach_cancel():
        engine.teach_cancel()

    # History -------------------------------------------------------------------------------

    @app.get("/api/events")
    def events(verdict: Literal["ok", "wrong", "unsure"] | None = None, before: int | None = None):
        return engine.store.events(verdict, before)

    @app.get("/api/events/{event_id}/picture")
    def event_picture(event_id: int):
        path = engine.store.picture(event_id)
        if path is None:
            raise HTTPException(404, "not_found")
        return FileResponse(path)

    @app.post("/api/events/{event_id}/review")
    def review(event_id: int, body: Review):
        if not engine.store.review(event_id, body.answer):
            raise HTTPException(404, "not_found")

    @app.get("/api/report.csv")
    def report(days: int = 1):
        days = max(1, min(days, 3650))
        rows = engine.store.events(since=time.time() - days * 86400, limit=1_000_000)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["time", "expected", "result", "reason", "detail", "checked by person", "ms"])
        for r in rows:
            cells = [time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["at"])), r["expected"], r["verdict"], r["reason"], r["detail"], r["review"] or "", r["took_ms"]]
            # A leading = + - @ would run as a formula when the file is opened in Excel.
            writer.writerow(["'" + c if isinstance(c, str) and c[:1] in "=+-@" and c else c for c in cells])
        return Response("\ufeff" + out.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="report-{time.strftime("%Y%m%d")}.csv"'})

    # Settings ------------------------------------------------------------------------------

    @app.post("/api/unlock")
    def unlock(body: Pin):
        stored = engine.settings["pin"]
        if time.monotonic() < lock["wait"]:
            raise EngineError("wait")
        if stored and not pin_matches(body.pin, stored):
            lock["wrong"] += 1
            if lock["wrong"] >= 5:
                lock.update(wrong=0, wait=time.monotonic() + 60)
            raise EngineError("wrong_pin")
        lock.update(wrong=0, until=time.monotonic() + UNLOCKED_FOR)

    @app.post("/api/lock")
    def lock_now():
        lock["until"] = 0

    @app.put("/api/pin", dependencies=supervisor)
    def set_pin(body: NewPin):
        engine.configure(pin=hash_pin(body.pin) if body.pin else None)
        lock["until"] = time.monotonic() + UNLOCKED_FOR

    @app.get("/api/settings")
    def settings():
        shown = {k: v for k, v in engine.settings.items() if k not in ("pin", "active", "running", "office_key")}
        return shown | {"source": hide_password(shown["source"])}

    @app.put("/api/settings", dependencies=supervisor)
    def change_settings(body: SettingsIn):
        values = body.model_dump(exclude_none=True)
        if "area" in values:
            x0, y0, x1, y1 = values["area"]
            if not (0 <= x0 < x1 - 0.1 <= 0.9 and 0 <= y0 < y1 - 0.1 <= 0.9):
                raise HTTPException(422, "bad_area")
        # The screen only ever saw the masked address, so an unchanged one must not be saved.
        if values.get("source") == hide_password(engine.settings["source"]):
            del values["source"]
        engine.configure(**values)

    @app.put("/api/office", dependencies=supervisor)
    def link_office(body: OfficeIn):
        if body.url and not SAFE.match(body.url):
            raise EngineError("needs_https")
        # An empty key keeps the saved one, but never for a new address: that would send it to a stranger.
        same = body.url == engine.settings["office_url"]
        if body.url and not body.key and not (same and engine.settings["office_key"]):
            raise EngineError("needs_key")
        engine.configure(office_url=body.url, office_key=(body.key or engine.settings["office_key"]) if body.url else "")
        engine.office.wake()

    @app.post("/api/belt", dependencies=supervisor)
    def belt():
        engine.learn_belt()

    @app.post("/api/calibrate", dependencies=supervisor)
    def calibrate(body: Length):
        return {"mmPerPx": engine.calibrate(body.mm)}

    @app.get("/api/backup/allowed", dependencies=supervisor)
    def backup_allowed():
        """Lets the screen ask for the PIN before it starts the download."""

    @app.get("/api/backup", dependencies=supervisor)
    def backup():
        handle, name = tempfile.mkstemp(suffix=".zip")
        os.close(handle)
        engine.store.backup(Path(name))
        return FileResponse(name, filename=f"livefeed-backup-{time.strftime('%Y%m%d-%H%M')}.zip",
                            background=BackgroundTask(os.unlink, name))

    @app.post("/api/restore", dependencies=supervisor)
    def restore(backup: Annotated[UploadFile, File()]):
        handle, name = tempfile.mkstemp(suffix=".zip")
        try:
            with os.fdopen(handle, "wb") as out:
                while chunk := backup.file.read(1 << 20):
                    out.write(chunk)
            engine.restore(Path(name))
        finally:
            os.unlink(name)

    app.mount("/", StaticFiles(directory=UI, html=True))
    return app
