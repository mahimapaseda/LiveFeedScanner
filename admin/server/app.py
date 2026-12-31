"""LiveFeed Admin: the office side. People use it in a browser; the factory PC calls /api/factory/*.

Settings come from the environment:
  ADMIN_PASSWORD  what office staff type to get in, at least 12 characters
  FACTORY_KEY     what the factory PC sends, at least 32 characters
  ADMIN_DATA      folder for the database (default: ./data)
  ADMIN_LOCAL=1   allows plain http, only for trying it on one computer
"""
from __future__ import annotations

import hashlib
import hmac
import io
import os
import secrets
import sys
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, StringConstraints

from .store import NameTaken, Store

UI = Path(__file__).resolve().parent.parent / "ui"
COOKIE = "livefeed_admin"
SIGNED_IN_FOR = 12 * 3600
MAX_UPLOAD = 15_000_000
MAX_SYNC = 5_000_000
TRIES, TRIES_WITHIN = 10, 300
Image.MAX_IMAGE_PIXELS = 40_000_000

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Id = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Text = Annotated[str, StringConstraints(max_length=80)]
Count = Annotated[int, Field(ge=0, le=10_000_000)]


class SignIn(BaseModel):
    password: str = Field(max_length=200)


class NewName(BaseModel):
    name: Name


class Words(BaseModel):
    words: list[Text] = Field(max_length=100)


class SeenWord(BaseModel):
    text: Text
    required: bool


class SeenView(BaseModel):
    id: Id
    taught: Count
    words: list[SeenWord] = Field(max_length=200)


class SeenProduct(BaseModel):
    id: Id
    name: Name
    ready: bool
    views: list[SeenView] = Field(max_length=50)
    photos: dict[Id, Annotated[str, StringConstraints(max_length=40)] | None] = Field(max_length=100)


class DayCount(BaseModel):
    ok: Count = 0
    wrong: Count = 0
    unsure: Count = 0


class Report(BaseModel):
    source: Id
    running: bool
    products: list[SeenProduct] = Field(max_length=2000)
    days: dict[Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")], DayCount] = Field(max_length=5000)


def create_app(store: Store, password: str, factory_key: str, local: bool = False) -> FastAPI:
    if len(password) < 12 or len(factory_key) < 32:
        raise SystemExit("ADMIN_PASSWORD needs at least 12 characters and FACTORY_KEY at least 32")
    app = FastAPI(title="LiveFeed Admin", docs_url=None, redoc_url=None, openapi_url=None)
    # Changing the password signs everyone out.
    signer = hashlib.sha256(f"{password}\0{factory_key}".encode()).digest()
    failures: dict[str, deque[float]] = defaultdict(deque)

    def sign(until: int) -> str:
        return f"{until}.{hmac.new(signer, str(until).encode(), hashlib.sha256).hexdigest()}"

    def signed_in(request: Request) -> None:
        until, _, _ = request.cookies.get(COOKIE, "").partition(".")
        if not until.isascii() or not until.isdigit() or int(until) < time.time() or not same(request.cookies[COOKIE], sign(int(until))):
            raise HTTPException(401, "sign_in")

    def same(a: str, b: str) -> bool:
        return hmac.compare_digest(a.encode(), b.encode())

    def slow_down(request: Request) -> deque[float]:
        """Wrong passwords and keys share one limit per address."""
        recent = failures[request.client.host if request.client else ""]
        while recent and recent[0] < time.monotonic() - TRIES_WITHIN:
            recent.popleft()
        if len(recent) >= TRIES:
            raise HTTPException(429, "wait")
        if len(failures) > 10_000:
            failures.clear()
        return recent

    def factory(request: Request) -> None:
        # The key is checked first: someone guessing passwords must not cut the factory off.
        if not same(request.headers.get("authorization", ""), f"Bearer {factory_key}"):
            slow_down(request).append(time.monotonic())
            raise HTTPException(401, "wrong_key")

    office, from_factory = [Depends(signed_in)], [Depends(factory)]

    @app.middleware("http")
    async def guard(request: Request, call_next):
        length = request.headers.get("content-length")
        if request.method in ("POST", "PUT", "PATCH") and (length is None or not length.isdigit()):
            return JSONResponse({"error": "no_length"}, 411)
        if int(length or 0) > (MAX_SYNC if request.url.path == "/api/factory/sync" else MAX_UPLOAD + 10_000):
            return JSONResponse({"error": "too_big"}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        if not local:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.exception_handler(HTTPException)
    async def refused(_: Request, error: HTTPException):
        return JSONResponse({"error": error.detail}, error.status_code)

    @app.exception_handler(NameTaken)
    async def taken(_: Request, __):
        return JSONResponse({"error": "name_taken"}, 409)

    def must(found) -> None:
        if not found:
            raise HTTPException(404, "not_found")

    # Signing in ----------------------------------------------------------------------------

    @app.post("/api/sign-in")
    def sign_in(body: SignIn, request: Request, response: Response):
        recent = slow_down(request)
        if not same(body.password, password):
            recent.append(time.monotonic())
            raise HTTPException(401, "wrong_password")
        response.set_cookie(COOKIE, sign(int(time.time()) + SIGNED_IN_FOR), max_age=SIGNED_IN_FOR,
                            httponly=True, secure=not local, samesite="strict")

    @app.post("/api/sign-out")
    def sign_out(response: Response):
        response.delete_cookie(COOKIE)

    # Office --------------------------------------------------------------------------------

    @app.get("/api/summary", dependencies=office)
    def summary():
        return store.summary()

    @app.get("/api/products", dependencies=office)
    def products():
        return store.products()

    @app.post("/api/products", dependencies=office)
    def add_product(body: NewName):
        return {"id": store.add_product(body.name)}

    @app.patch("/api/products/{product_id}", dependencies=office)
    def rename(product_id: str, body: NewName):
        must(store.rename(product_id, body.name))

    @app.delete("/api/products/{product_id}", dependencies=office)
    def delete(product_id: str):
        must(store.delete(product_id))

    @app.put("/api/products/{product_id}/words/{view_id}", dependencies=office)
    def words(product_id: str, view_id: Id, body: Words):
        must(store.set_words(product_id, view_id, body.words))

    @app.post("/api/products/{product_id}/photos", dependencies=office)
    def add_photo(product_id: str, photo: Annotated[UploadFile, File()]):
        try:
            with Image.open(io.BytesIO(photo.file.read(MAX_UPLOAD)), formats=["JPEG", "PNG", "WEBP"]) as opened:
                image = ImageOps.exif_transpose(opened).convert("RGB")
        except Exception:
            raise HTTPException(422, "not_an_image") from None
        if min(image.size) < 60:
            raise HTTPException(422, "photo_too_small")
        # Saved again from the pixels: drops the place and time a camera adds, and anything hidden in the file.
        image.thumbnail((1600, 1600))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=93)
        photo_id = store.add_photo(product_id, out.getvalue())
        must(photo_id)
        return {"id": photo_id}

    @app.get("/api/photos/{photo_id}", dependencies=office)
    def photo(photo_id: str):
        return picture(photo_id)

    @app.delete("/api/photos/{photo_id}", dependencies=office)
    def delete_photo(photo_id: str):
        must(store.delete_photo(photo_id))

    def picture(photo_id: str) -> Response:
        data = store.photo(photo_id)
        must(data)
        return Response(data, media_type="image/jpeg")

    # Factory PC ----------------------------------------------------------------------------

    @app.post("/api/factory/sync", dependencies=from_factory)
    def sync(body: Report):
        store.receive(body.source, body.running, [p.model_dump() for p in body.products],
                      {day: count.model_dump() for day, count in body.days.items()})
        return store.wanted()

    @app.get("/api/factory/photos/{photo_id}", dependencies=from_factory)
    def factory_photo(photo_id: str):
        return picture(photo_id)

    @app.get("/health")
    def health():
        return {"ok": True}

    app.mount("/", StaticFiles(directory=UI, html=True))
    return app


def main() -> None:
    import uvicorn

    if "--new-key" in sys.argv:
        print(secrets.token_urlsafe(32))
        return
    local = os.environ.get("ADMIN_LOCAL") == "1"
    app = create_app(Store(Path(os.environ.get("ADMIN_DATA", "data"))), os.environ.get("ADMIN_PASSWORD", ""),
                     os.environ.get("FACTORY_KEY", ""), local)
    uvicorn.run(app, host="127.0.0.1" if local else "0.0.0.0", port=int(os.environ.get("PORT", "8080")), access_log=False)


if __name__ == "__main__":
    main()
