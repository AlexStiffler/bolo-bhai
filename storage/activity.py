import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from config.settings import SETTINGS_PATH

ACTIVITY_PATH = SETTINGS_PATH.with_name("activity.sqlite3")


class Activity:
    def __init__(self, path=ACTIVITY_PATH):
        self.path = path
        self.session_count = 0
        self.session_words = 0

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path, timeout=0.3)

    def record(self, text, *, history, totals):
        words = len(text.split())
        self.session_count += 1
        self.session_words += words
        if not (history or totals):
            return
        with closing(self.connect()) as db, db:
            if history:
                db.execute("PRAGMA secure_delete=ON")
                db.execute("CREATE TABLE IF NOT EXISTS history (created TEXT, text TEXT)")
                db.execute(
                    "INSERT INTO history VALUES (?, ?)",
                    (datetime.now(UTC).isoformat(), text),
                )
                db.execute(
                    "DELETE FROM history WHERE rowid IN "
                    "(SELECT rowid FROM history ORDER BY rowid DESC LIMIT -1 OFFSET 100)"
                )
            if totals:
                db.execute("CREATE TABLE IF NOT EXISTS totals (id INTEGER PRIMARY KEY, n, words)")
                db.execute(
                    "INSERT INTO totals VALUES (1, 1, ?) ON CONFLICT(id) DO UPDATE "
                    "SET n=n+1, words=words+excluded.words",
                    (words,),
                )

    def history(self):
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db:
            if not self.has_table(db, "history"):
                return []
            return db.execute(
                "SELECT created, text FROM history ORDER BY rowid DESC LIMIT 100"
            ).fetchall()

    def totals(self):
        if not self.path.is_file():
            return (0, 0)
        with closing(self.connect()) as db:
            if not self.has_table(db, "totals"):
                return (0, 0)
            return db.execute("SELECT n, words FROM totals WHERE id=1").fetchone() or (0, 0)

    @staticmethod
    def has_table(db, name):
        return db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()

    def clear_history(self):
        if self.path.is_file():
            with closing(self.connect()) as db, db:
                if self.has_table(db, "history"):
                    db.execute("PRAGMA secure_delete=ON")
                    db.execute("DELETE FROM history")
