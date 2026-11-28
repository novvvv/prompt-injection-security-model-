"""파이프라인 실행 기록. 동시에 한 실행만 허용한다."""
import json
import time

from .db import connect

BUSY = ("running", "waiting_approval", "deploying")


class RunError(RuntimeError):
    pass


def _row(row):
    return {**dict(row), "detail": json.loads(row["detail"])}


def create():
    now = time.time()
    with connect() as db:
        if db.execute(f"SELECT 1 FROM runs WHERE status IN {BUSY}").fetchone():
            raise RunError("진행 중이거나 승인을 기다리는 실행이 있습니다")
        number = db.execute("SELECT COUNT(*) + 1 FROM runs").fetchone()[0]
        run_id = f"run-{number:03d}"
        db.execute("INSERT INTO runs (run_id, status, started_at, updated_at) VALUES (?, 'running', ?, ?)", (run_id, now, now))
    return run_id


def get(run_id):
    with connect() as db:
        row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise RunError(f"없는 실행입니다: {run_id}")
    return _row(row)


def latest(limit=5):
    with connect() as db:
        return [_row(r) for r in db.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,))]


def update(run_id, *, status=None, stage=None, reason=None, pid=None, detail=None):
    """주어진 값만 고친다. detail은 기존 내용에 합친다."""
    with connect() as db:
        row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        merged = {**json.loads(row["detail"]), **(detail or {})}
        db.execute(
            "UPDATE runs SET status = COALESCE(?, status), stage = COALESCE(?, stage), reason = COALESCE(?, reason), "
            "pid = COALESCE(?, pid), detail = ?, updated_at = ? WHERE run_id = ?",
            (status, stage, reason, pid, json.dumps(merged, ensure_ascii=False), time.time(), run_id),
        )


def transition(run_id, expected, new):
    """상태가 expected일 때만 new로 바꾼다 (두 번 누른 승인 버튼 등을 막는다)."""
    with connect() as db:
        changed = db.execute("UPDATE runs SET status = ?, updated_at = ? WHERE run_id = ? AND status = ?",
                             (new, time.time(), run_id, expected)).rowcount
    if not changed:
        raise RunError("이미 처리된 실행입니다")
