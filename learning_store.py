"""성공/실패 학습 케이스를 저장하는 SQLite 기반 스토어.

원래 /learn-success와 /analyze-failure는 입력을 무시하고 정형 응답만 반환했다.
이 모듈은 실제로 케이스를 영속화하고, 성공 케이스는 ChromaDB에도 등록해
다음 /analyze 호출 시 의미 매칭에 활용되도록 한다.

설정 (환경변수):
    LEARNING_DB_PATH       SQLite 파일 경로 (기본: ./learning_cases.db)
"""

from typing import Dict, List, Any, Optional
from datetime import datetime
import json
import logging
import os
import sqlite3
import threading

logger = logging.getLogger(__name__)

DB_PATH = os.getenv("LEARNING_DB_PATH", "learning_cases.db")
LEARNED_PREFIX = "learned__"  # ChromaDB ID 충돌 방지용 접두사

# sqlite3는 같은 connection의 멀티스레드 접근에 주의 — connection per-call로 단순화
_init_lock = threading.Lock()
_initialized = False


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """테이블이 없으면 생성한다. 멱등(idempotent)."""
    global _initialized
    with _init_lock:
        if _initialized:
            return
        with _connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS learning_cases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    type TEXT NOT NULL CHECK(type IN ('success', 'failure')),
                    error_log TEXT,
                    framework TEXT,
                    project_config TEXT,
                    fixes_applied TEXT,
                    notes TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
        _initialized = True
        logger.info(f"학습 DB 준비 완료: {DB_PATH}")


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "type": row["type"],
        "error_log": row["error_log"],
        "framework": row["framework"],
        "project_config": json.loads(row["project_config"])
        if row["project_config"]
        else None,
        "fixes_applied": json.loads(row["fixes_applied"])
        if row["fixes_applied"]
        else None,
        "notes": row["notes"],
        "created_at": row["created_at"],
    }


def record_case(
    case_type: str,
    error_log: Optional[str],
    framework: Optional[str],
    project_config: Optional[Dict[str, Any]],
    fixes_applied: Optional[List[str]],
    notes: Optional[str],
) -> int:
    """케이스를 저장하고 id를 반환한다."""
    if case_type not in ("success", "failure"):
        raise ValueError(f"case_type must be 'success' or 'failure', got {case_type!r}")
    init_db()
    now = datetime.utcnow().isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO learning_cases
            (type, error_log, framework, project_config, fixes_applied, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_type,
                error_log,
                framework,
                json.dumps(project_config) if project_config else None,
                json.dumps(fixes_applied) if fixes_applied else None,
                notes,
                now,
            ),
        )
        case_id = cur.lastrowid
    logger.info(f"학습 케이스 저장: type={case_type}, id={case_id}")
    return case_id


def list_cases(
    case_type: Optional[str] = None, limit: int = 50
) -> List[Dict[str, Any]]:
    """케이스 목록을 최신순으로 반환."""
    init_db()
    with _connect() as conn:
        if case_type:
            rows = conn.execute(
                "SELECT * FROM learning_cases WHERE type = ? ORDER BY id DESC LIMIT ?",
                (case_type, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM learning_cases ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_row_to_dict(r) for r in rows]


def count_cases() -> Dict[str, int]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT type, COUNT(*) AS n FROM learning_cases GROUP BY type"
        ).fetchall()
    counts = {"success": 0, "failure": 0}
    for r in rows:
        counts[r["type"]] = r["n"]
    counts["total"] = counts["success"] + counts["failure"]
    return counts


def make_chroma_id(case_id: int) -> str:
    """학습 케이스의 ChromaDB ID를 반환한다 (큐레이션 패턴과 충돌 방지)."""
    return f"{LEARNED_PREFIX}{case_id}"


def is_learned(chroma_id: str) -> bool:
    return chroma_id.startswith(LEARNED_PREFIX)
