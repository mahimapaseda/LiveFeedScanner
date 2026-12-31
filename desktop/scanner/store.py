"""Everything that must survive a restart: products, belt, settings and history."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
import zipfile
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np

from .detect import Belt
from .identify.product import Product, View, Word

SCHEMA = 1
DEFAULTS = {
    "source": "",
    "area": [0.0, 0.0, 1.0, 1.0],
    "mm_per_px": None,
    "sound": True,
    "language": "si",
    "keep_days": 30,
    "keep_gb": 10,
    "active": [],
    "running": False,
    "pin": None,
    "office_url": "",
    "office_key": "",
}


def data_dir() -> Path:
    if custom := os.environ.get("LFS_DATA"):
        return Path(custom)
    return Path(os.environ.get("ProgramData", Path.home())) / "LiveFeedScanner"


class RestoreError(ValueError):
    """The message is a code the screen translates."""


class Store:
    def __init__(self, folder: Path):
        self.folder = folder
        self.pictures = folder / "pictures"
        self.pictures.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._open()

    def _open(self) -> None:
        self._db = sqlite3.connect(self.folder / "scanner.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA:
            raise RuntimeError("This data was made by a newer version of LiveFeed Dashboard")
        with self._db:
            self._db.executescript(f"""
                CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS blobs (name TEXT PRIMARY KEY, value BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS products (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, made_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS views (
                    id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                    words TEXT NOT NULL, data BLOB NOT NULL, made_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, verdict TEXT NOT NULL, reason TEXT NOT NULL,
                    detail TEXT NOT NULL, expected TEXT NOT NULL, picture TEXT, took_ms INTEGER, review TEXT);
                CREATE INDEX IF NOT EXISTS events_at ON events(at);
                CREATE TABLE IF NOT EXISTS office_photos (
                    id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE, view_id TEXT, error TEXT);
                PRAGMA user_version={SCHEMA};
            """)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # Settings ------------------------------------------------------------------------------

    def settings(self) -> dict:
        with self._lock:
            rows = self._db.execute("SELECT name, value FROM settings").fetchall()
        return DEFAULTS | {r["name"]: json.loads(r["value"]) for r in rows if r["name"] in DEFAULTS}

    def set(self, **values) -> None:
        if unknown := values.keys() - DEFAULTS.keys():
            raise KeyError(unknown)
        with self._lock, self._db:
            self._db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", [(k, json.dumps(v)) for k, v in values.items()])

    # Belt ----------------------------------------------------------------------------------

    def belt(self) -> Belt | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM blobs WHERE name='belt'").fetchone()
        if row is None:
            return None
        height, width, frame_w, frame_h = np.frombuffer(row["value"][:16], np.int32)
        values = np.frombuffer(row["value"][16:], np.float16).astype(np.float32)
        mean = values[: height * width * 3].reshape(height, width, 3).copy()
        return Belt(mean, values[height * width * 3:].reshape(height, width).copy(), (int(frame_w), int(frame_h)))

    def save_belt(self, belt: Belt | None) -> None:
        with self._lock, self._db:
            if belt is None:
                self._db.execute("DELETE FROM blobs WHERE name='belt'")
                return
            head = np.array([*belt.mean.shape[:2], *belt.frame_size], np.int32).tobytes()
            body = np.concatenate([belt.mean.ravel(), belt.noise.ravel()]).astype(np.float16).tobytes()
            self._db.execute("INSERT OR REPLACE INTO blobs VALUES ('belt', ?)", (head + body,))

    # Products ------------------------------------------------------------------------------

    def products(self) -> list[Product]:
        with self._lock:
            products = {r["id"]: Product(r["id"], r["name"]) for r in self._db.execute("SELECT * FROM products ORDER BY name")}
            views = self._db.execute("SELECT * FROM views ORDER BY made_at").fetchall()
        for row in views:
            words = [Word(w["text"], tuple(w["box"]), w["required"]) for w in json.loads(row["words"])]
            products[row["product_id"]].views.append(View.unpack(row["id"], words, row["data"]))
        return list(products.values())

    def add_product(self, name: str, product_id: str | None = None) -> str:
        product_id = product_id or uuid.uuid4().hex
        with self._lock, self._db:
            self._db.execute("INSERT INTO products VALUES (?, ?, ?)", (product_id, name, time.time()))
        return product_id

    def rename_product(self, product_id: str, name: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE products SET name=? WHERE id=?", (name, product_id))

    def delete_product(self, product_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM products WHERE id=?", (product_id,))

    def add_view(self, product_id: str, view: View) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO views VALUES (?, ?, ?, ?, ?)", (view.id, product_id, self._words(view.words), view.pack(), time.time()))

    def set_words(self, view_id: str, words: list[Word]) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE views SET words=? WHERE id=?", (self._words(words), view_id))

    def delete_view(self, view_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM views WHERE id=?", (view_id,))

    # Office --------------------------------------------------------------------------------

    def office_id(self) -> str:
        """Names this PC's data to the office. A backup carries it along."""
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO blobs VALUES ('office_id', ?)", (uuid.uuid4().hex.encode(),))
            return bytes(self._db.execute("SELECT value FROM blobs WHERE name='office_id'").fetchone()["value"]).decode()

    def office_photos(self) -> dict[str, dict]:
        with self._lock:
            return {r["id"]: dict(r) for r in self._db.execute("SELECT * FROM office_photos")}

    def keep_office_photo(self, photo_id: str, product_id: str, view_id: str | None, error: str | None) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO office_photos VALUES (?, ?, ?, ?)", (photo_id, product_id, view_id, error))

    def forget_office_photo(self, photo_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM views WHERE id=(SELECT view_id FROM office_photos WHERE id=?)", (photo_id,))
            self._db.execute("DELETE FROM office_photos WHERE id=?", (photo_id,))

    def days(self, last: int | None = None) -> dict[str, dict[str, int]]:
        """Totals per local day, for the last few days or for all of them."""
        since = 0 if last is None else time.time() - last * 86400
        with self._lock:
            rows = self._db.execute(
                "SELECT date(at, 'unixepoch', 'localtime') day, verdict, COUNT(*) n FROM events "
                "WHERE date(at, 'unixepoch', 'localtime') >= date(?, 'unixepoch', 'localtime') AND at >= ? GROUP BY day, verdict",
                (since, since - 86400)).fetchall()
        days: dict[str, dict[str, int]] = {}
        for row in rows:
            days.setdefault(row["day"], {"ok": 0, "wrong": 0, "unsure": 0})[row["verdict"]] = row["n"]
        return days

    @staticmethod
    def _words(words: list[Word]) -> str:
        return json.dumps([asdict(w) for w in words], ensure_ascii=False)

    # History -------------------------------------------------------------------------------

    def add_event(self, verdict: str, reason: str, detail: str, expected: str, picture: np.ndarray | None, took_ms: int) -> int:
        now, name = time.time(), None
        if picture is not None:
            name = f"{time.strftime('%Y%m%d', time.localtime(now))}/{uuid.uuid4().hex}.jpg"
            path = self.pictures / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes())
        with self._lock, self._db:
            return self._db.execute(
                "INSERT INTO events (at, verdict, reason, detail, expected, picture, took_ms) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (now, verdict, reason, detail, expected, name, took_ms)).lastrowid

    def events(self, verdict: str | None = None, before: int | None = None, since: float = 0, until: float | None = None,
               limit: int = 50) -> list[dict]:
        query, values = "SELECT * FROM events WHERE at>=? AND at<?", [since, until or time.time() + 1]
        if verdict:
            query, values = query + " AND verdict=?", [*values, verdict]
        if before:
            query, values = query + " AND id<?", [*values, before]
        with self._lock:
            return [dict(r) for r in self._db.execute(query + " ORDER BY id DESC LIMIT ?", [*values, limit])]

    def counts(self, since: float) -> dict[str, int]:
        with self._lock:
            return dict(self._db.execute("SELECT verdict, COUNT(*) FROM events WHERE at>=? GROUP BY verdict", (since,)).fetchall())

    def review(self, event_id: int, answer: str | None) -> bool:
        """[answer] is what a person says the item really was: 'right' or 'wrong'."""
        with self._lock, self._db:
            return self._db.execute("UPDATE events SET review=? WHERE id=?", (answer, event_id)).rowcount == 1

    def picture(self, event_id: int) -> Path | None:
        with self._lock:
            row = self._db.execute("SELECT picture FROM events WHERE id=?", (event_id,)).fetchone()
        path = self.pictures / row["picture"] if row and row["picture"] else None
        return path if path and path.is_file() else None

    def clean_up(self, days: int, gigabytes: float) -> int:
        """Deletes pictures past their age, then the oldest until they fit. Reviewed ones stay longest."""
        with self._lock:
            rows = self._db.execute("SELECT id, at, picture FROM events WHERE picture IS NOT NULL ORDER BY review IS NOT NULL, at").fetchall()
        sizes = {r["id"]: p.stat().st_size if (p := self.pictures / r["picture"]).is_file() else 0 for r in rows}
        total, limit, oldest, gone = sum(sizes.values()), gigabytes * 1e9, time.time() - days * 86400, []
        for row in rows:
            if row["at"] < oldest or total > limit:
                (self.pictures / row["picture"]).unlink(missing_ok=True)
                total -= sizes[row["id"]]
                gone.append((row["id"],))
        with self._lock, self._db:
            self._db.executemany("UPDATE events SET picture=NULL WHERE id=?", gone)
        for folder in self.pictures.iterdir():
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        return len(gone)

    # Backup --------------------------------------------------------------------------------

    def backup(self, target: Path) -> None:
        """Products, belt, settings and history, without the history pictures."""
        with tempfile.TemporaryDirectory() as temp:
            copy = sqlite3.connect(Path(temp) / "scanner.db")
            with self._lock:
                self._db.backup(copy)
            copy.close()
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(Path(temp) / "scanner.db", "scanner.db")

    def restore(self, source: Path) -> None:
        """Replaces the data. The old database is kept next to it as scanner.before-restore.db."""
        with tempfile.TemporaryDirectory() as temp:
            incoming = Path(temp) / "scanner.db"
            try:
                with zipfile.ZipFile(source) as archive, archive.open("scanner.db") as packed, open(incoming, "wb") as out:
                    shutil.copyfileobj(packed, out)
                check = sqlite3.connect(incoming)
                try:
                    healthy = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    version = check.execute("PRAGMA user_version").fetchone()[0]
                    check.execute("SELECT id, name FROM products").fetchall()
                finally:
                    check.close()
            except (zipfile.BadZipFile, KeyError, sqlite3.DatabaseError) as error:
                raise RestoreError("bad_backup") from error
            if not healthy or not 0 < version <= SCHEMA:
                raise RestoreError("bad_backup")
            with self._lock:
                self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                self._db.close()
                try:
                    shutil.copy2(self.folder / "scanner.db", self.folder / "scanner.before-restore.db")
                    for extra in ("scanner.db-wal", "scanner.db-shm"):
                        (self.folder / extra).unlink(missing_ok=True)
                    shutil.copy2(incoming, self.folder / "scanner.db")
                finally:
                    self._open()
