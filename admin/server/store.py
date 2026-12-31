"""What the office knows: the items it wants the factory to have, and the counts the factory sent."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path


class NameTaken(ValueError):
    pass


class Store:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(folder / "admin.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        with self._db:
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS products (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE, made_at REAL NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0, words TEXT NOT NULL DEFAULT '{}', report TEXT);
                CREATE UNIQUE INDEX IF NOT EXISTS product_names ON products(name) WHERE deleted=0;
                CREATE TABLE IF NOT EXISTS photos (
                    id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id), data BLOB NOT NULL, made_at REAL NOT NULL);
                -- Counted per factory PC, so a replaced PC cannot overwrite what the old one sent.
                CREATE TABLE IF NOT EXISTS days (
                    source TEXT NOT NULL, day TEXT NOT NULL, ok INTEGER NOT NULL, wrong INTEGER NOT NULL, unsure INTEGER NOT NULL,
                    PRIMARY KEY (source, day));
                CREATE TABLE IF NOT EXISTS info (name TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)

    def close(self) -> None:
        self._db.close()

    # Items ---------------------------------------------------------------------------------

    def products(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM products WHERE deleted=0 ORDER BY name").fetchall()
            photos = self._db.execute("SELECT id, product_id FROM photos ORDER BY made_at").fetchall()
        return [{"id": r["id"], "name": r["name"], "photos": [p["id"] for p in photos if p["product_id"] == r["id"]],
                 "words": json.loads(r["words"]), "report": json.loads(r["report"]) if r["report"] else None} for r in rows]

    def add_product(self, name: str) -> str:
        product_id = uuid.uuid4().hex
        self._named("INSERT INTO products (id, name, made_at) VALUES (?, ?, ?)", (product_id, name, time.time()))
        return product_id

    def rename(self, product_id: str, name: str) -> bool:
        return self._named("UPDATE products SET name=? WHERE id=? AND deleted=0", (name, product_id)) == 1

    def _named(self, query: str, values: tuple) -> int:
        try:
            with self._lock, self._db:
                return self._db.execute(query, values).rowcount
        except sqlite3.IntegrityError as error:
            raise NameTaken from error

    def delete(self, product_id: str) -> bool:
        """The row stays as a mark, so the factory PC learns that the item is gone."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM photos WHERE product_id=?", (product_id,))
            return self._db.execute("UPDATE products SET deleted=1, report=NULL WHERE id=? AND deleted=0", (product_id,)).rowcount == 1

    def set_words(self, product_id: str, view_id: str, words: list[str]) -> bool:
        with self._lock, self._db:
            row = self._db.execute("SELECT words FROM products WHERE id=? AND deleted=0", (product_id,)).fetchone()
            if row is None:
                return False
            wanted = json.loads(row["words"]) | {view_id: words}
            self._db.execute("UPDATE products SET words=? WHERE id=?", (json.dumps(wanted, ensure_ascii=False), product_id))
        return True

    def add_photo(self, product_id: str, data: bytes) -> str | None:
        photo_id = uuid.uuid4().hex
        with self._lock, self._db:
            if self._db.execute("SELECT 1 FROM products WHERE id=? AND deleted=0", (product_id,)).fetchone() is None:
                return None
            self._db.execute("INSERT INTO photos VALUES (?, ?, ?, ?)", (photo_id, product_id, data, time.time()))
        return photo_id

    def photo(self, photo_id: str) -> bytes | None:
        with self._lock:
            row = self._db.execute("SELECT data FROM photos WHERE id=?", (photo_id,)).fetchone()
        return row["data"] if row else None

    def delete_photo(self, photo_id: str) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM photos WHERE id=?", (photo_id,)).rowcount == 1

    # Factory -------------------------------------------------------------------------------

    def receive(self, source: str, running: bool, products: list[dict], days: dict[str, dict[str, int]]) -> None:
        with self._lock, self._db:
            for product in products:
                row = self._db.execute("SELECT deleted FROM products WHERE id=?", (product["id"],)).fetchone()
                if row is None:  # made on the factory PC before it was linked to the office
                    self._db.execute("INSERT INTO products (id, name, made_at) VALUES (?, ?, ?)",
                                     (product["id"], self._free_name(product["name"]), time.time()))
                if row is None or not row["deleted"]:
                    self._db.execute("UPDATE products SET report=? WHERE id=?", (json.dumps(product, ensure_ascii=False), product["id"]))
            # Whole totals, not differences: sending the same day twice changes nothing.
            self._db.executemany("INSERT OR REPLACE INTO days VALUES (?, ?, ?, ?, ?)",
                                 [(source, day, c["ok"], c["wrong"], c["unsure"]) for day, c in days.items()])
            self._db.executemany("INSERT OR REPLACE INTO info VALUES (?, ?)",
                                 [("seen_at", json.dumps(time.time())), ("running", json.dumps(running))])

    def _free_name(self, name: str) -> str:
        free, number = name, 2
        while self._db.execute("SELECT 1 FROM products WHERE name=? AND deleted=0", (free,)).fetchone():
            free, number = f"{name} ({number})", number + 1
        return free

    def wanted(self) -> dict:
        with self._lock:
            gone = [r["id"] for r in self._db.execute("SELECT id FROM products WHERE deleted=1")]
        return {"products": [{k: p[k] for k in ("id", "name", "photos", "words")} for p in self.products()], "gone": gone}

    # Summary -------------------------------------------------------------------------------

    def summary(self) -> dict:
        with self._lock:
            days = self._db.execute("SELECT day, SUM(ok) ok, SUM(wrong) wrong, SUM(unsure) unsure FROM days GROUP BY day ORDER BY day").fetchall()
            info = {r["name"]: json.loads(r["value"]) for r in self._db.execute("SELECT * FROM info")}
        return {"days": [dict(d) for d in days], "seenAt": info.get("seen_at"), "running": info.get("running", False), "now": time.time()}
