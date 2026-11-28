"""모델 버전 보관과 활성 모델 지정.

모델 한 버전 = var/models/<버전>/{model.joblib, metadata.json}.  활성 버전은 var/models/active.json.
joblib 파일은 열 때 코드가 실행될 수 있으므로, 파이프라인이 기록한 SHA-256과 같은 파일만 연다.
"""
import hashlib
import importlib.metadata
import io
import json
import os
import time

import joblib

from .. import config
from .db import connect


class ModelError(RuntimeError):
    pass


def library_versions():
    return {name: importlib.metadata.version(name) for name in ("scikit-learn", "kiwipiepy")}


def save_candidate(model, metadata):
    """새 버전을 '승인 대기'로 저장하고 버전 이름을 돌려준다."""
    with connect() as db:
        number = db.execute("SELECT COALESCE(MAX(CAST(SUBSTR(version, 2) AS INTEGER)), 0) + 1 FROM models").fetchone()[0]
        version = f"v{number:04d}"
        folder = config.MODELS_DIR / version
        folder.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, folder / "model.joblib")
        digest = hashlib.sha256((folder / "model.joblib").read_bytes()).hexdigest()
        metadata = {**metadata, "version": version, "sha256": digest, "libraries": library_versions()}
        (folder / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        db.execute("INSERT INTO models (version, status, sha256, created_at, metadata) VALUES (?, 'pending', ?, ?, ?)",
                   (version, digest, time.time(), json.dumps(metadata, ensure_ascii=False)))
    return version


def get(version):
    with connect() as db:
        row = db.execute("SELECT * FROM models WHERE version = ?", (version,)).fetchone()
    if row is None:
        raise ModelError(f"없는 모델 버전입니다: {version}")
    return {**dict(row), "metadata": json.loads(row["metadata"])}


def all_models():
    with connect() as db:
        rows = db.execute("SELECT * FROM models ORDER BY version DESC").fetchall()
    return [{**dict(r), "metadata": json.loads(r["metadata"])} for r in rows]


def load(version, sha256):
    """해시와 라이브러리 버전이 맞을 때만 모델을 연다. → (모델, 메타데이터)"""
    folder = config.MODELS_DIR / os.path.basename(version)
    try:
        data = (folder / "model.joblib").read_bytes()
        metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ModelError(f"{version} 파일을 읽지 못했습니다: {error}") from error
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ModelError(f"{version} 모델 파일의 해시가 기록과 다릅니다")
    if metadata.get("libraries") != library_versions():
        raise ModelError(f"{version}을 만든 라이브러리 버전이 지금과 다릅니다: {metadata.get('libraries')}")
    return joblib.load(io.BytesIO(data)), metadata  # 해시를 확인한 바로 그 내용을 연다


def active():
    """{"version", "sha256"} 또는 None"""
    try:
        return json.loads(config.ACTIVE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def set_status(version, status, approved=False):
    with connect() as db:
        db.execute("UPDATE models SET status = ?, approved_at = COALESCE(?, approved_at) WHERE version = ?",
                   (status, time.time() if approved else None, version))


def activate(version):
    """활성 버전을 바꾼다 (배포와 되돌리기에 함께 쓴다). 이전 버전 이름을 돌려준다."""
    record = get(version)
    if record["status"] in ("pending", "rejected"):
        raise ModelError(f"{version}은 승인되지 않은 모델입니다")
    load(version, record["sha256"])  # 열리지 않는 모델로는 바꾸지 않는다
    previous = (active() or {}).get("version")
    included = record["metadata"].get("item_ids", [])
    with connect() as db:
        db.execute("UPDATE models SET status = 'retired' WHERE status = 'active'")
        db.execute("UPDATE models SET status = 'active' WHERE version = ?", (version,))
        # 문장 상태는 활성 모델이 학습한 것에 맞춘다
        marks = ",".join("?" * len(included))  # SQLite는 빈 목록 IN ()을 허용한다 (NOT IN () 은 모두 참)
        db.execute(f"UPDATE prompts SET status = 'labeled' WHERE status = 'in_model' AND prompt_id NOT IN ({marks})", included)
        db.execute(f"UPDATE prompts SET status = 'in_model' WHERE status = 'labeled' AND prompt_id IN ({marks})", included)
        temporary = config.ACTIVE_PATH.with_suffix(".tmp")
        temporary.write_text(json.dumps({"version": version, "sha256": record["sha256"]}), encoding="utf-8")
        os.replace(temporary, config.ACTIVE_PATH)  # 반쯤 쓰인 파일이 보이지 않게 한 번에 교체
    return previous
