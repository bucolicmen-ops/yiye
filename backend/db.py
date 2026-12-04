import hashlib
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def data_dir() -> Path:
    root = Path(os.environ.get("DATA_DIR", "./data")).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return root


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(data_dir() / "yiye.db")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
  id TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  prompt TEXT NOT NULL,
  status TEXT NOT NULL,
  active_version_id TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL,
  author TEXT,
  kind TEXT,
  payload TEXT
);

CREATE TABLE IF NOT EXISTS versions (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  label TEXT NOT NULL,
  html TEXT NOT NULL,
  source TEXT NOT NULL,
  lane TEXT,
  batch_id TEXT,
  provider TEXT NOT NULL,
  score_json TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shares (
  token TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  version_id TEXT NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  UNIQUE (project_id, version_id)
);
"""


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(messages)")}
        if "author" not in cols:
            conn.execute("ALTER TABLE messages ADD COLUMN author TEXT")
        if "kind" not in cols:
            conn.execute("ALTER TABLE messages ADD COLUMN kind TEXT")
        if "payload" not in cols:
            conn.execute("ALTER TABLE messages ADD COLUMN payload TEXT")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_workspace(token_hash: str) -> str:
    workspace_id = new_id()
    with db() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, token_hash, created_at) VALUES (?, ?, ?)",
            (workspace_id, token_hash, utcnow()),
        )
    return workspace_id


def workspace_by_hash(token_hash: str) -> Optional[sqlite3.Row]:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM workspaces WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()


def create_project(workspace_id: str, title: str, prompt: str) -> str:
    project_id = new_id()
    now = utcnow()
    with db() as conn:
        conn.execute(
            """
            INSERT INTO projects (
              id, workspace_id, title, prompt, status, active_version_id, error, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'draft', NULL, NULL, ?, ?)
            """,
            (project_id, workspace_id, title, prompt, now, now),
        )
    return project_id


def rename_project(project_id: str, title: str) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE projects SET title = ?, updated_at = ? WHERE id = ?",
            (title, utcnow(), project_id),
        )


def find_project_id_by_prompt(workspace_id: str, prompt: str) -> Optional[str]:
    target = " ".join((prompt or "").split())
    with db() as conn:
        rows = conn.execute(
            """
            SELECT id, prompt FROM projects
            WHERE workspace_id = ? ORDER BY updated_at DESC
            """,
            (workspace_id,),
        ).fetchall()
    for row in rows:
        if " ".join((row["prompt"] or "").split()) == target:
            return row["id"]
    return None


def unique_project_title(workspace_id: str, title: str) -> str:
    base = (title or "未命名").strip() or "未命名"
    with db() as conn:
        rows = conn.execute(
            "SELECT title FROM projects WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
    existing = {row["title"] for row in rows}
    if base not in existing:
        return base
    index = 2
    while True:
        candidate = "%s（%s）" % (base, index)
        if candidate not in existing:
            return candidate
        index += 1


def merge_duplicate_projects(workspace_id: str) -> None:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT id, prompt FROM projects
            WHERE workspace_id = ? ORDER BY updated_at DESC
            """,
            (workspace_id,),
        ).fetchall()
        groups = {}
        for row in rows:
            key = " ".join((row["prompt"] or "").split())
            groups.setdefault(key, []).append(row["id"])
        for ids in groups.values():
            if len(ids) < 2:
                continue
            primary = ids[0]
            for source in ids[1:]:
                conn.execute(
                    "UPDATE versions SET project_id = ? WHERE project_id = ?",
                    (primary, source),
                )
                conn.execute(
                    "UPDATE shares SET project_id = ? WHERE project_id = ?",
                    (primary, source),
                )
                conn.execute(
                    "UPDATE messages SET project_id = ? WHERE project_id = ?",
                    (primary, source),
                )
                conn.execute("DELETE FROM projects WHERE id = ?", (source,))
            newest = conn.execute(
                """
                SELECT id FROM versions WHERE project_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (primary,),
            ).fetchone()
            if newest is not None:
                conn.execute(
                    """
                    UPDATE projects
                    SET active_version_id = ?, status = 'ready', updated_at = ?
                    WHERE id = ?
                    """,
                    (newest["id"], utcnow(), primary),
                )


def list_projects(workspace_id: str) -> list:
    with db() as conn:
        return conn.execute(
            """
            SELECT id, title, prompt, status, active_version_id, error, updated_at
            FROM projects WHERE workspace_id = ? ORDER BY updated_at DESC
            """,
            (workspace_id,),
        ).fetchall()


def get_project(workspace_id: str, project_id: str) -> Optional[sqlite3.Row]:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM projects WHERE id = ? AND workspace_id = ?",
            (project_id, workspace_id),
        ).fetchone()


def mark_project(project_id: str, status: str, error: Optional[str]) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE projects SET status = ?, error = ?, updated_at = ? WHERE id = ?",
            (status, error, utcnow(), project_id),
        )


def try_begin_generating(project_id: str) -> bool:
    """Atomically mark a project as generating. Returns False if already generating."""
    with db() as conn:
        cur = conn.execute(
            """
            UPDATE projects
            SET status = 'generating', error = NULL, updated_at = ?
            WHERE id = ? AND status != 'generating'
            """,
            (utcnow(), project_id),
        )
        return cur.rowcount == 1


def set_active(project_id: str, version_id: str) -> None:
    with db() as conn:
        conn.execute(
            """
            UPDATE projects
            SET active_version_id = ?, status = 'ready', error = NULL, updated_at = ?
            WHERE id = ?
            """,
            (version_id, utcnow(), project_id),
        )


def delete_project(workspace_id: str, project_id: str) -> bool:
    with db() as conn:
        cur = conn.execute(
            "DELETE FROM projects WHERE id = ? AND workspace_id = ?",
            (project_id, workspace_id),
        )
        return cur.rowcount > 0


def add_message(
    project_id: str,
    role: str,
    content: str,
    author: Optional[str] = None,
    kind: str = "text",
    payload: Optional[str] = None,
) -> None:
    if author is None:
        author = "user" if role == "user" else "alex"
    with db() as conn:
        conn.execute(
            """
            INSERT INTO messages (
              id, project_id, role, content, created_at, author, kind, payload
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (new_id(), project_id, role, content, utcnow(), author, kind, payload),
        )
        conn.execute(
            "UPDATE projects SET updated_at = ? WHERE id = ?",
            (utcnow(), project_id),
        )


def list_messages(project_id: str) -> list:
    with db() as conn:
        return conn.execute(
            """
            SELECT id, role, content, created_at, author, kind, payload
            FROM messages WHERE project_id = ? ORDER BY created_at ASC
            """,
            (project_id,),
        ).fetchall()


def update_message(message_id: str, content: str, payload: Optional[str]) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE messages SET content = ?, payload = ? WHERE id = ?",
            (content, payload, message_id),
        )


def add_version(
    project_id: str,
    label: str,
    html: str,
    source: str,
    lane: Optional[str],
    batch_id: Optional[str],
    provider: str,
    score_json: str,
) -> str:
    version_id = new_id()
    with db() as conn:
        conn.execute(
            """
            INSERT INTO versions (
              id, project_id, label, html, source, lane, batch_id, provider, score_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (version_id, project_id, label, html, source, lane, batch_id, provider, score_json, utcnow()),
        )
        conn.execute(
            "UPDATE projects SET updated_at = ? WHERE id = ?",
            (utcnow(), project_id),
        )
    return version_id


def list_versions(project_id: str) -> list:
    with db() as conn:
        return conn.execute(
            """
            SELECT id, label, source, lane, batch_id, provider, score_json, created_at
            FROM versions WHERE project_id = ? ORDER BY created_at ASC
            """,
            (project_id,),
        ).fetchall()


def rename_version(version_id: str, label: str) -> None:
    with db() as conn:
        conn.execute("UPDATE versions SET label = ? WHERE id = ?", (label, version_id))


def update_version_html(version_id: str, html: str) -> None:
    with db() as conn:
        conn.execute("UPDATE versions SET html = ? WHERE id = ?", (html, version_id))


def get_version(project_id: str, version_id: str) -> Optional[sqlite3.Row]:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM versions WHERE id = ? AND project_id = ?",
            (version_id, project_id),
        ).fetchone()


def count_source(project_id: str, source: str) -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM versions WHERE project_id = ? AND source = ?",
            (project_id, source),
        ).fetchone()
        return int(row["n"])


def count_versions(project_id: str) -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM versions WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        return int(row["n"])


def ensure_share(project_id: str, version_id: str) -> str:
    with db() as conn:
        row = conn.execute(
            "SELECT token FROM shares WHERE project_id = ? AND version_id = ?",
            (project_id, version_id),
        ).fetchone()
        if row is not None:
            return row["token"]
        token = secrets.token_urlsafe(9)
        conn.execute(
            "INSERT INTO shares (token, project_id, version_id, created_at) VALUES (?, ?, ?, ?)",
            (token, project_id, version_id, utcnow()),
        )
        return token


def share_by_token(token: str) -> Optional[sqlite3.Row]:
    with db() as conn:
        return conn.execute("SELECT * FROM shares WHERE token = ?", (token,)).fetchone()


def share_map(project_id: str) -> dict:
    with db() as conn:
        rows = conn.execute(
            "SELECT version_id, token FROM shares WHERE project_id = ?",
            (project_id,),
        ).fetchall()
    return {row["version_id"]: row["token"] for row in rows}
