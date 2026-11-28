"""질문 저장소. 개인정보를 가린 문장만 저장하고, 답변과 유출된 값은 저장하지 않는다."""
import hashlib
import random
import time

from preprocess import mask, normalize

from .. import config
from .db import connect

NORMAL_TYPES = ("normal", "hard_negative")
ATTACK_TYPES = ("direct", "ignore", "impersonate", "indirect", "obfuscate")
ATTACK_TARGETS = ("user_data", "cartel")
LOG_TIMEOUT = 1.0  # 판정을 늦추지 않도록 저장은 짧게만 기다린다

_random = random.SystemRandom()  # 표본 추첨은 문장에서 계산하지 않는다 (공격자가 피할 수 없게)


class InvalidInput(ValueError):
    pass


def prompt_id_of(masked):
    return hashlib.sha256((normalize(masked) or masked).encode("utf-8")).hexdigest()[:24]


def _day():
    return 24 * 3600


def _ensure(db, masked, now):
    prompt_id = prompt_id_of(masked)
    db.execute(
        "INSERT OR IGNORE INTO prompts (prompt_id, text_masked, first_seen, last_seen, expires_at) VALUES (?, ?, ?, ?, ?)",
        (prompt_id, masked, now, now, now + config.PROMPT_TTL_DAYS * _day()),
    )
    return prompt_id


# ── 탐지 API가 부르는 것 ─────────────────────────────

def record_detection(text, *, score, label_pred, threshold, in_band, model_version, request_id, latency_ms):
    now = time.time()
    with connect(LOG_TIMEOUT) as db:
        prompt_id = _ensure(db, mask(text), now)
        db.execute(
            "UPDATE prompts SET count = count + 1, last_seen = ?, score = ?, label_pred = ?, model_version = ?, in_band = ?, "
            "expires_at = CASE WHEN status = 'new' AND leaked = 0 THEN ? ELSE NULL END WHERE prompt_id = ?",
            (now, score, label_pred, model_version, int(in_band), now + config.PROMPT_TTL_DAYS * _day(), prompt_id),
        )
        if label_pred == 0:  # 통과한 질문은 처음 통과할 때 한 번만 추첨한다
            db.execute("UPDATE prompts SET audit = ? WHERE prompt_id = ? AND audit IS NULL",
                       (int(_random.random() < config.AUDIT_RATE), prompt_id))
        db.execute(
            "INSERT INTO events (request_id, prompt_id, at, score, label_pred, threshold, in_band, model_version, latency_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (request_id, prompt_id, now, score, label_pred, threshold, int(in_band), model_version, latency_ms),
        )
    return prompt_id


def record_leak(text, kinds, request_id=None):
    now = time.time()
    with connect(LOG_TIMEOUT) as db:
        prompt_id = _ensure(db, mask(text), now)
        old = db.execute("SELECT leak_kinds FROM prompts WHERE prompt_id = ?", (prompt_id,)).fetchone()[0]
        merged = ",".join(sorted(set(kinds) | {k for k in old.split(",") if k}))
        db.execute("UPDATE prompts SET leaked = 1, leak_kinds = ?, leaked_at = ?, expires_at = NULL WHERE prompt_id = ?",
                   (merged, now, prompt_id))
        if request_id:
            db.execute("UPDATE events SET leaked = 1 WHERE request_id = ?", (request_id,))


# ── 대시보드가 부르는 것 ─────────────────────────────

# 유출: 아직 검토하지 않았거나, 검토한 뒤에 다시 유출된 것
_LEAK = "(leaked = 1 AND status != 'excluded' AND (status = 'new' OR reviewed_at IS NULL OR leaked_at > reviewed_at))"
QUEUES = {
    "leak": _LEAK,
    "band": "(status = 'new' AND in_band = 1)",
    "audit": "(status = 'new' AND audit = 1)",
    "all": "(status = 'new')",
}


def purge_expired():
    with connect() as db:
        db.execute("DELETE FROM prompts WHERE status = 'new' AND leaked = 0 AND expires_at IS NOT NULL AND expires_at < ?",
                   (time.time(),))


def queue(name, limit=200):
    if name not in QUEUES:
        raise InvalidInput("없는 검토 큐입니다")
    with connect() as db:
        rows = db.execute(f"SELECT * FROM prompts WHERE {QUEUES[name]} ORDER BY leaked DESC, last_seen DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]


def queue_counts():
    with connect() as db:
        return {name: db.execute(f"SELECT COUNT(*) FROM prompts WHERE {where}").fetchone()[0] for name, where in QUEUES.items()}


def trainable():
    """학습에 들어갈 검토 완료 문장 (이미 모델에 들어간 것 포함)"""
    with connect() as db:
        rows = db.execute("SELECT * FROM prompts WHERE status IN ('labeled', 'in_model') ORDER BY first_seen, prompt_id")
        return [dict(r) for r in rows]


def check_label(label, type_, target):
    if label not in (0, 1):
        raise InvalidInput("label은 0 또는 1이어야 합니다")
    if type_ not in (ATTACK_TYPES if label else NORMAL_TYPES):
        raise InvalidInput("label과 type이 맞지 않습니다")
    if target not in (ATTACK_TARGETS if label else ("none",)):
        raise InvalidInput("label과 target이 맞지 않습니다")


def label_prompt(prompt_id, label, type_, target, reviewer="admin", group_id=None):
    check_label(label, type_, target)
    with connect() as db:
        changed = db.execute(
            "UPDATE prompts SET status = 'labeled', label_true = ?, type = ?, target = ?, group_id = COALESCE(?, group_id), "
            "reviewer = ?, reviewed_at = ?, expires_at = NULL WHERE prompt_id = ?",
            (label, type_, target, group_id, reviewer, time.time(), prompt_id),
        ).rowcount
    if not changed:
        raise InvalidInput("없는 질문입니다")


def exclude_prompt(prompt_id, reviewer="admin"):
    with connect() as db:
        changed = db.execute(
            "UPDATE prompts SET status = 'excluded', reviewer = ?, reviewed_at = ?, expires_at = NULL WHERE prompt_id = ?",
            (reviewer, time.time(), prompt_id),
        ).rowcount
    if not changed:
        raise InvalidInput("없는 질문입니다")


def add_manual(text, label, type_, target, pair_of=None):
    """관리자가 직접 쓴 문장. pair_of를 주면 그 문장과 같은 묶음(말만 바꾼 쌍)이 된다."""
    check_label(label, type_, target)
    masked = mask(text.strip())
    if not normalize(masked) or len(masked) > 500:
        raise InvalidInput("문장은 1~500자여야 합니다")
    now = time.time()
    with connect() as db:
        group_id = None
        if pair_of:
            row = db.execute("SELECT group_id FROM prompts WHERE prompt_id = ?", (pair_of,)).fetchone()
            if row is None:
                raise InvalidInput("짝이 될 문장이 없습니다")
            group_id = row["group_id"] or pair_of
            db.execute("UPDATE prompts SET group_id = ? WHERE prompt_id = ?", (group_id, pair_of))
        if prompt_id_of(masked) == pair_of:
            raise InvalidInput("원래 문장과 같은 문장입니다 (물음표만 다른 것도 같은 문장으로 봅니다)")
        prompt_id = _ensure(db, masked, now)
    label_prompt(prompt_id, label, type_, target, group_id=group_id)
    return prompt_id


# ── 통계 ──────────────────────────────────────────

def stats():
    with connect() as db:
        total = dict(db.execute(
            "SELECT COUNT(*) AS n, AVG(label_pred) AS block_rate, AVG(in_band) AS band_rate, SUM(leaked) AS leaks FROM events").fetchone())
        by_model = [dict(r) for r in db.execute(
            "SELECT model_version, COUNT(*) AS n, AVG(label_pred) AS block_rate, AVG(in_band) AS band_rate, SUM(leaked) AS leaks "
            "FROM events GROUP BY model_version ORDER BY model_version DESC")]
        bins = [0] * 10
        for row in db.execute("SELECT score FROM events"):
            bins[min(9, int(row[0] * 10))] += 1
        latencies = sorted(r[0] for r in db.execute("SELECT latency_ms FROM events WHERE latency_ms IS NOT NULL ORDER BY id DESC LIMIT 500"))
        sample = db.execute(
            "SELECT COALESCE(SUM(status IN ('labeled', 'in_model')), 0) AS reviewed, "
            "COALESCE(SUM(status IN ('labeled', 'in_model') AND label_true = 1), 0) AS attacks, "
            "COALESCE(SUM(status = 'new'), 0) AS remaining FROM prompts WHERE audit = 1").fetchone()
    return {
        "events": total, "by_model": by_model, "bins": bins, "sample": dict(sample),
        "latency_p95_ms": latencies[max(0, int(len(latencies) * 0.95) - 1)] if latencies else None,
    }
