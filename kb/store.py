"""Журнал вопросов без ответа (SQLite): что сотрудникам нужно, а в документах нет."""
import json
import sqlite3
from datetime import datetime


class Store:
    def __init__(self, path: str):
        self.path = path
        with self._c() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS unanswered(
                id INTEGER PRIMARY KEY, asked_at TEXT, question TEXT, reason TEXT,
                top_score REAL, nearest TEXT)""")

    def _c(self):
        return sqlite3.connect(self.path)

    def add(self, question: str, reason: str, nearest: list[dict]):
        top = nearest[0]["score"] if nearest else 0.0
        with self._c() as c:
            c.execute("INSERT INTO unanswered(asked_at,question,reason,top_score,nearest) VALUES(?,?,?,?,?)",
                      (datetime.now().strftime("%Y-%m-%d %H:%M"), question, reason, top,
                       json.dumps(nearest, ensure_ascii=False)))

    def list(self) -> list[dict]:
        with self._c() as c:
            rows = c.execute("SELECT id,asked_at,question,reason,top_score,nearest FROM unanswered "
                             "ORDER BY id DESC").fetchall()
        return [dict(id=r[0], asked_at=r[1], question=r[2], reason=r[3], top_score=r[4],
                     nearest=json.loads(r[5])) for r in rows]
