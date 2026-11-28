"""관리 대시보드 서버.

    ADMIN_PASSWORD=... detector/.venv/bin/python -m mlops.admin.app        # http://127.0.0.1:4000  (보통은 ./run.sh --mlops)
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import config
from ..adapters import registry, runs, store
from ..pipeline import STAGES, evaluate, snapshot, validate
from . import auth

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("ADMIN_PORT", "4000"))
STATIC = config.ROOT / "mlops" / "admin" / "static"
BLOG_PUBLIC = config.ROOT / "blog" / "public"

app = FastAPI(title="님다 MLOps 관리", docs_url=None, redoc_url=None, openapi_url=None)
# 다른 이름의 주소로 이 서버를 부르는 것(DNS 바꿔치기)을 막는다
app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.environ.get("ADMIN_ALLOWED_HOSTS", "127.0.0.1,localhost").split(","))


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' https://cdn.jsdelivr.net; font-src https://cdn.jsdelivr.net; "
        "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


for error_type, status in [(store.InvalidInput, 400), (runs.RunError, 409), (registry.ModelError, 409)]:
    app.add_exception_handler(error_type, lambda request, error, status=status: JSONResponse({"detail": str(error)}, status))


# ── 화면과 로그인 ──────────────────────────────────

@app.get("/")
def page():
    return FileResponse(STATIC / "admin.html")


@app.get("/static/base.css")  # 블로그와 같은 모양을 그대로 쓴다
def base_css():
    return FileResponse(BLOG_PUBLIC / "style.css")


@app.get("/static/theme.js")
def theme_js():
    return FileResponse(BLOG_PUBLIC / "theme.js")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/up")
def up():
    return {"ok": True}


class Login(BaseModel):
    password: str


@app.post("/api/login")
def login(body: Login, response: Response):
    cookie = auth.login(body.password)
    response.set_cookie(auth.COOKIE, cookie, max_age=auth.SESSION_SECONDS, httponly=True, samesite="strict")
    return {"csrf": auth.csrf_token(cookie)}


api = APIRouter(prefix="/api", dependencies=[Depends(auth.require_session)])


@api.get("/session")
def session(cookie: str = Depends(auth.require_session)):
    return {"csrf": auth.csrf_token(cookie)}


@api.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


# ── 파이프라인 프로세스 ─────────────────────────────

_processes = {}


def spawn(run_id, *arguments):
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.LOGS_DIR / f"{run_id}.log", "a") as log:
        process = subprocess.Popen([sys.executable, "-m", "mlops.pipeline.run", run_id, *arguments],
                                   cwd=config.ROOT, stdout=log, stderr=subprocess.STDOUT)
    _processes[run_id] = process
    runs.update(run_id, pid=process.pid)


def _alive(run):
    process = _processes.get(run["run_id"])
    if process:
        return process.poll() is None
    if not run["pid"]:
        return time.time() - run["updated_at"] < 30
    try:
        os.kill(run["pid"], 0)
        return True
    except OSError:
        return False


def current_runs():
    """실행 목록. 프로세스가 죽어 '실행 중'에 멈춘 기록은 실패로 바꾼다."""
    found = runs.latest()
    for run in found:
        if run["status"] in ("running", "deploying") and not _alive(run):
            if runs.get(run["run_id"])["status"] == run["status"]:  # 방금 정상 종료한 것은 제외
                runs.update(run["run_id"], status="failed" if run["status"] == "running" else "deploy_failed",
                            reason=f"파이프라인 프로세스가 중단됐습니다 (mlops 로그 {run['run_id']}.log)")
    return runs.latest()


def busy():
    return any(r["status"] in runs.BUSY for r in current_runs())


# ── 개요와 검토 ────────────────────────────────────

def detector_state():
    url = os.environ.get("DETECTOR_UP_URL")
    if not url:
        return None
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return {"ok": True, **json.load(response)}
    except OSError:
        return {"ok": False}


def active_model():
    pointer = registry.active()
    return registry.get(pointer["version"]) if pointer else None


@api.get("/overview")
def overview():
    store.purge_expired()
    data = store.stats()
    sample = data["sample"]
    sample["ci"] = list(evaluate.wilson(sample["attacks"], sample["reviewed"])) if sample["reviewed"] else None
    return {**data, "queues": store.queue_counts(), "active": active_model(), "detector": detector_state()}


@api.get("/queue/{name}")
def queue(name: str):
    return {"counts": store.queue_counts(), "items": store.queue(name)}


class Label(BaseModel):
    label: int
    type: str
    target: str


class Manual(Label):
    text: str
    pair_of: str | None = None


@api.post("/prompts")
def add_prompt(body: Manual):
    return {"prompt_id": store.add_manual(body.text, body.label, body.type, body.target, body.pair_of)}


@api.post("/prompts/{prompt_id}/label")
def label_prompt(prompt_id: str, body: Label):
    store.label_prompt(prompt_id, body.label, body.type, body.target)
    return {"ok": True}


@api.post("/prompts/{prompt_id}/exclude")
def exclude_prompt(prompt_id: str):
    store.exclude_prompt(prompt_id)
    return {"ok": True}


@api.get("/candidates")
def candidates():
    gate_rows, gate_name, provisional = evaluate.gate_set()
    result = validate.validate(snapshot.base_rows(), snapshot.feedback_rows(), gate_rows)
    return {
        "waiting": [p for p in store.trainable() if p["status"] == "labeled"],
        "checks": result["checks"], "ok": result["ok"], "excluded": result["excluded"],
        "gate_set": gate_name, "provisional": provisional, "busy": busy(),
    }


# ── 파이프라인과 모델 ───────────────────────────────

@api.get("/runs")
def list_runs():
    return {"stages": STAGES, "runs": current_runs()}


@api.post("/runs")
def start_run():
    current_runs()
    if not any(p["status"] == "labeled" for p in store.trainable()):
        raise runs.RunError("새로 검토한 문장이 있어야 재학습할 수 있습니다")
    run_id = runs.create()
    spawn(run_id)
    return {"run_id": run_id}


@api.post("/runs/{run_id}/approve")
def approve(run_id: str):
    run = runs.get(run_id)
    candidate = run["detail"].get("candidate")
    if run["status"] == "waiting_approval" and time.time() - run["updated_at"] > config.APPROVAL_TTL_DAYS * 86400:
        runs.transition(run_id, "waiting_approval", "rejected")
        runs.update(run_id, reason="승인 기한이 지났습니다")
        registry.set_status(candidate, "rejected")
        raise runs.RunError("승인 기한이 지났습니다. 다시 실행하세요")
    runs.transition(run_id, "waiting_approval", "deploying")
    registry.set_status(candidate, "approved", approved=True)
    runs.update(run_id, stage=7, detail={"notes": {**run["detail"]["notes"], "6": "승인됨"}})
    spawn(run_id, "--deploy")
    return {"ok": True}


@api.post("/runs/{run_id}/reject")
def reject(run_id: str):
    run = runs.get(run_id)
    runs.transition(run_id, "waiting_approval", "rejected")
    runs.update(run_id, reason="관리자가 반려")
    registry.set_status(run["detail"]["candidate"], "rejected")
    return {"ok": True}


@api.get("/models")
def models():
    return {"models": registry.all_models(), "busy": busy()}


@api.post("/models/{version}/activate")
def activate(version: str):
    if busy():
        raise runs.RunError("진행 중인 실행이 끝난 뒤에 전환할 수 있습니다")
    registry.activate(version)
    return {"ok": True, "active": version}


app.include_router(api)


if __name__ == "__main__":
    if len(auth.password()) < 4:
        sys.exit("ADMIN_PASSWORD 환경변수에 4자 이상의 비밀번호를 정해 주세요")
    print(f"관리 대시보드: http://127.0.0.1:{PORT}", flush=True)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
