import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).parent.parent / "jobs.db"

@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dedup_hash TEXT UNIQUE NOT NULL,
                source TEXT NOT NULL,
                company TEXT NOT NULL,
                title TEXT NOT NULL,
                location TEXT,
                salary_raw TEXT,
                url TEXT NOT NULL,
                ats_type TEXT DEFAULT 'unknown',
                level TEXT NOT NULL CHECK(level IN ('senior', 'mid')),
                local_score INTEGER DEFAULT 0,
                ai_score INTEGER,
                ai_rationale TEXT,
                validator_passed INTEGER DEFAULT 0,
                validator_notes TEXT,
                status TEXT NOT NULL DEFAULT 'NEW'
                    CHECK(status IN ('NEW', 'APPROVED', 'READY_TO_APPLY', 'APPLIED', 'SKIPPED')),
                jd_text TEXT,
                alt_urls TEXT,
                cv_pdf_path TEXT,
                cl_pdf_path TEXT,
                tailored_json TEXT,
                discovered_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
            CREATE INDEX IF NOT EXISTS idx_jobs_level ON jobs(level);
            CREATE INDEX IF NOT EXISTS idx_jobs_local_score ON jobs(local_score DESC);
            """
        )
        cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()]
        if "alt_urls" not in cols:
            conn.execute("ALTER TABLE jobs ADD COLUMN alt_urls TEXT")

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def insert_job(job: Dict[str, Any]) -> bool:
    """Inserts a new job if dedup_hash does not exist. Returns True if inserted."""
    ts = now_iso()
    sql = """
        INSERT OR IGNORE INTO jobs (
            dedup_hash, source, company, title, location, salary_raw,
            url, ats_type, level, local_score, status, jd_text,
            discovered_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEW', ?, ?, ?)
    """
    with get_conn() as conn:
        cur = conn.execute(
            sql,
            (
                job["dedup_hash"],
                job["source"],
                job["company"],
                job["title"],
                job.get("location", ""),
                job.get("salary_raw", ""),
                job["url"],
                job.get("ats_type", "unknown"),
                job.get("level", "mid"),
                job.get("local_score", 0),
                job.get("jd_text", ""),
                ts,
                ts,
            ),
        )
        return cur.rowcount > 0

def get_jobs_by_status(status: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE status = ? ORDER BY local_score DESC, id DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

def get_job(job_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

def update_job_fields(job_id: int, fields: Dict[str, Any]) -> None:
    if not fields:
        return
    fields["updated_at"] = now_iso()
    assignments = ", ".join(f"{k} = ?" for k in fields.keys())
    values = list(fields.values()) + [job_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", values)

def get_status_counts() -> Dict[str, int]:
    counts = {
        "NEW": 0,
        "APPROVED": 0,
        "READY_TO_APPLY": 0,
        "APPLIED": 0,
        "SKIPPED": 0,
    }
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) as cnt FROM jobs GROUP BY status"
        ).fetchall()
        for r in rows:
            counts[r["status"]] = r["cnt"]
    return counts

if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DB_PATH}")
