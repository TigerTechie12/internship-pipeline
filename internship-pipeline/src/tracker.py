"""Track every discovered job and your application status.

Schema: a single `jobs` table keyed by (ats, external_id). Status flows:
  discovered -> letter_ready -> applied -> response | rejected | offer
"""
from __future__ import annotations
import csv
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .scrapers import Job


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    ats TEXT NOT NULL,
    external_id TEXT NOT NULL,
    company TEXT NOT NULL,
    company_slug TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT,
    url TEXT NOT NULL,
    description TEXT,
    yc_batch TEXT,
    tags TEXT,
    match_score INTEGER DEFAULT 0,
    cover_letter TEXT,
    cover_letter_mode TEXT,
    status TEXT NOT NULL DEFAULT 'discovered',
    discovered_at TEXT NOT NULL,
    applied_at TEXT,
    notes TEXT,
    PRIMARY KEY (ats, external_id)
);

CREATE INDEX IF NOT EXISTS idx_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_score  ON jobs(match_score DESC);
"""


class Tracker:
    def __init__(self, db_path: str | Path = "applications.db"):
        self.db_path = str(db_path)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def upsert_job(self, job: Job, match_score: int = 0) -> bool:
        """Insert a job if new. Returns True if inserted, False if it already existed."""
        with self._conn() as c:
            cur = c.execute(
                "SELECT 1 FROM jobs WHERE ats = ? AND external_id = ?",
                (job.ats, job.external_id),
            )
            if cur.fetchone():
                return False
            c.execute(
                """INSERT INTO jobs
                   (ats, external_id, company, company_slug, title, location, url,
                    description, yc_batch, tags, match_score, status, discovered_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    job.ats, job.external_id, job.company, job.company_slug, job.title,
                    job.location, job.url, job.description, job.yc_batch,
                    ",".join(job.tags or []), match_score, "discovered",
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            return True

    def attach_cover_letter(self, ats: str, external_id: str, letter: str, mode: str) -> None:
        with self._conn() as c:
            c.execute(
                """UPDATE jobs SET cover_letter = ?, cover_letter_mode = ?, status = 'letter_ready'
                   WHERE ats = ? AND external_id = ? AND status = 'discovered'""",
                (letter, mode, ats, external_id),
            )

    def mark_applied(self, ats: str, external_id: str, notes: str = "") -> None:
        with self._conn() as c:
            c.execute(
                """UPDATE jobs SET status = 'applied', applied_at = ?, notes = ?
                   WHERE ats = ? AND external_id = ?""",
                (datetime.now(timezone.utc).isoformat(), notes, ats, external_id),
            )

    def set_status(self, ats: str, external_id: str, status: str, notes: str = "") -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE jobs SET status = ?, notes = ? WHERE ats = ? AND external_id = ?",
                (status, notes, ats, external_id),
            )

    def list_jobs(self, status: str | None = None, limit: int | None = None) -> list[dict]:
        sql = "SELECT * FROM jobs"
        params: list = []
        if status:
            sql += " WHERE status = ?"
            params.append(status)
        sql += " ORDER BY match_score DESC, company ASC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def counts(self) -> dict[str, int]:
        with self._conn() as c:
            rows = c.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status").fetchall()
            return {r["status"]: r["n"] for r in rows}

    def export_csv(self, csv_path: str | Path) -> int:
        rows = self.list_jobs()
        if not rows:
            return 0
        # Drop very long description from CSV for readability
        for r in rows:
            r["description"] = (r.get("description") or "")[:300]
            r["cover_letter"] = (r.get("cover_letter") or "")[:300]
        keys = list(rows[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
        return len(rows)
