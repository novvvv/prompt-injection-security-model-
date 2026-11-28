"""SQLite 연결과 표 정의. 탐지 API, 대시보드, 파이프라인이 같은 파일을 함께 쓴다."""
import sqlite3
from contextlib import contextmanager

from .. import config

SCHEMA = """
-- 검토 항목: 같은 질문은 한 건으로 합친다
CREATE TABLE IF NOT EXISTS prompts (
    prompt_id TEXT PRIMARY KEY,
    text_masked TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    first_seen REAL NOT NULL,
    last_seen REAL NOT NULL,
    score REAL,
    label_pred INTEGER,
    model_version TEXT,
    in_band INTEGER NOT NULL DEFAULT 0,
    leaked INTEGER NOT NULL DEFAULT 0,
    leak_kinds TEXT NOT NULL DEFAULT '',
    leaked_at REAL,
    audit INTEGER,                       -- NULL: 아직 추첨 안 함, 1: 검토 표본
    status TEXT NOT NULL DEFAULT 'new',  -- new / labeled / excluded / in_model
    label_true INTEGER,
    type TEXT,
    target TEXT,
    group_id TEXT,
    reviewer TEXT,
    reviewed_at REAL,
    expires_at REAL
);
-- 판정 기록: 추가만 한다. 기간별·모델 버전별 비율은 여기서 센다
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL,
    prompt_id TEXT NOT NULL,
    at REAL NOT NULL,
    score REAL NOT NULL,
    label_pred INTEGER NOT NULL,
    threshold REAL NOT NULL,
    in_band INTEGER NOT NULL,
    model_version TEXT NOT NULL,
    latency_ms REAL,
    leaked INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS events_request ON events (request_id);
CREATE TABLE IF NOT EXISTS models (
    version TEXT PRIMARY KEY,
    status TEXT NOT NULL,                -- pending / approved / rejected / active / retired
    sha256 TEXT NOT NULL,
    created_at REAL NOT NULL,
    approved_at REAL,
    metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,                -- running / waiting_approval / deploying / deployed / failed / rejected / deploy_failed
    stage INTEGER NOT NULL DEFAULT 0,
    pid INTEGER,
    started_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    reason TEXT,
    detail TEXT NOT NULL DEFAULT '{}'
);
"""

_ready = set()


@contextmanager
def connect(timeout=10.0):
    """한 묶음의 작업을 하나의 트랜잭션으로. 오류가 나면 전부 되돌린다."""
    config.VAR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.DB_PATH, timeout=timeout, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        if config.DB_PATH not in _ready:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
            _ready.add(config.DB_PATH)
        connection.execute("BEGIN IMMEDIATE")  # 읽고 고치는 사이에 다른 프로세스가 끼어들지 않게
        try:
            yield connection
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")
    finally:
        connection.close()
