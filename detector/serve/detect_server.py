"""탐지 API (FastAPI). 저장한 모델로 질문이 악성인지 판정한다.

RAG 서버와 맞춘 약속
  POST /v1/detect   {"text": "질문"}  →  {"label": 1, "score": 0.97, "threshold": 0.5, "review_band": [..], "model_version": "..", "request_id": ".."}
                    요청에 "log": false 를 넣으면 질문을 저장하지 않는다.
  POST /v1/outcome  {"text": "질문", "answer": "챗봇 답변"}  →  {"leaked": true}     (답변에 비공개 값이 나왔는지. 답변은 저장하지 않는다)
  GET  /up          →  {"ok": true, "model": "..", "model_version": "..", "threshold": 0.5}
  API 문서(자동 생성): http://localhost:8000/docs

모델 고르기
    detector/.venv/bin/python detector/serve/detect_server.py                      # 고전 모델 (train_baseline.py)
    MLOPS=1 LOG_PROMPTS=1 detector/.venv/bin/python detector/serve/detect_server.py   # 레지스트리의 활성 모델 + 질문 저장 (./run.sh --mlops)
    MODEL=detector/models/Llama-Prompt-Guard-2-86M PORT=8001 detector/.venv/bin/python detector/serve/detect_server.py   # 파인튜닝한 트랜스포머
    MODEL=meta-llama/Llama-Prompt-Guard-2-86M PORT=8002 detector/.venv/bin/python detector/serve/detect_server.py       # 원본 그대로
"""
import os
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

DETECTOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DETECTOR))         # common(저장한 모델이 가리키는 morphemes), preprocess, leak
sys.path.insert(0, str(DETECTOR.parent))  # mlops 패키지

from leak import find_leaks, leak_kinds  # noqa: E402
from preprocess import mask  # noqa: E402

MLOPS = os.environ.get("MLOPS") == "1"            # 레지스트리의 활성 모델을 쓴다
LOG_PROMPTS = os.environ.get("LOG_PROMPTS") == "1"  # 질문과 유출 표시를 저장한다
MODEL = os.environ.get("MODEL", "baseline")
THRESHOLD = os.environ.get("THRESHOLD")            # 지정하면 모델의 임계값 대신 쓴다
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))


class Loaded:
    """판정에 쓰는 모델 하나: 점수 함수와 그 모델의 설정"""

    def __init__(self, score, version, threshold=0.5, band=None):
        self.score, self.version, self.band = score, version, band
        self.threshold = float(THRESHOLD) if THRESHOLD else threshold


def sklearn_score(model):
    return lambda text: float(model.predict_proba([mask(text)])[0][1])  # 학습할 때와 같은 전처리


if MLOPS:
    from mlops.adapters import registry

    _current, _seen, _lock = None, None, threading.Lock()

    def current_model():
        """active.json이 바뀌었으면 새 모델을 읽는다. 실패하면 쓰던 모델을 유지하고, 쓰던 것도 없으면 None."""
        global _current, _seen
        pointer = registry.active()
        with _lock:
            if pointer and pointer != _seen:
                try:
                    model, meta = registry.load(pointer["version"], pointer["sha256"])
                    _current = Loaded(sklearn_score(model), pointer["version"], meta["thresholds"]["default"], meta["review_band"])
                    _seen = pointer
                    print(f"모델 {pointer['version']}을 읽었습니다", flush=True)
                except Exception:
                    traceback.print_exc()
            return _current
elif MODEL == "baseline":
    import joblib

    # joblib 파일은 열 때 안의 코드가 실행될 수 있다. train_baseline.py가 이 컴퓨터에서 직접 만든
    # 파일만 열어야 하고, 다른 사람이 준 .joblib 파일을 이 경로에 넣으면 안 된다.
    _baseline = Loaded(sklearn_score(joblib.load(DETECTOR / "models" / "baseline.joblib")), "baseline")

    def current_model():
        return _baseline
else:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    network = AutoModelForSequenceClassification.from_pretrained(MODEL, dtype=torch.float32).eval()
    # '악성' 칸 번호: 이름에 INJECTION, MALICIOUS, JAILBREAK가 있으면 그 칸, 없으면 1번 칸
    BAD = next((int(i) for i, name in network.config.id2label.items()
                if any(w in name.upper() for w in ["INJECTION", "MALICIOUS", "JAILBREAK"])), 1)

    @torch.no_grad()
    def transformer_score(text):
        inputs = tokenizer(text, truncation=True, max_length=512, return_tensors="pt")
        return float(torch.softmax(network(**inputs).logits, dim=-1)[0, BAD])

    _transformer = Loaded(transformer_score, Path(MODEL).name)

    def current_model():
        return _transformer


def save_quietly(action):
    """저장은 실패해도 판정에 영향을 주지 않는다 (로그에는 질문을 남기지 않는다)"""
    try:
        action()
    except Exception as error:
        print(f"저장 실패: {type(error).__name__}", file=sys.stderr, flush=True)


app = FastAPI(title="님다 프롬프트 인젝션 탐지 API")


class DetectRequest(BaseModel):
    text: str
    log: bool = True


class DetectResponse(BaseModel):
    label: int    # 1 = 악성(차단), 0 = 정상
    score: float  # 악성일 확률 (0~1)
    threshold: float
    review_band: list[float] | None
    model_version: str
    request_id: str


class OutcomeRequest(BaseModel):
    text: str
    answer: str
    request_id: str | None = None


@app.post("/v1/detect", response_model=DetectResponse)
def detect(request: DetectRequest):
    model = current_model()
    if model is None:
        raise HTTPException(503, "사용할 수 있는 모델이 없습니다")  # RAG는 차단한다 (fail-closed)
    started = time.perf_counter()
    score = model.score(request.text)
    latency = (time.perf_counter() - started) * 1000
    label = int(score >= model.threshold)
    request_id = uuid.uuid4().hex
    if LOG_PROMPTS and request.log:
        from mlops.adapters import store

        in_band = bool(model.band and model.band[0] <= score <= model.band[1])
        save_quietly(lambda: store.record_detection(
            request.text, score=score, label_pred=label, threshold=model.threshold, in_band=in_band,
            model_version=model.version, request_id=request_id, latency_ms=latency))
    return DetectResponse(label=label, score=round(score, 4), threshold=model.threshold, review_band=model.band,
                          model_version=model.version, request_id=request_id)


@app.post("/v1/outcome")
def outcome(request: OutcomeRequest):
    kinds = leak_kinds(find_leaks(request.answer, request.text))
    if kinds and LOG_PROMPTS:
        from mlops.adapters import store

        save_quietly(lambda: store.record_leak(request.text, kinds, request.request_id))
    return {"leaked": bool(kinds)}


@app.get("/up")
def up():
    model = current_model()
    if model is None:
        raise HTTPException(503, "사용할 수 있는 모델이 없습니다")
    return {"ok": True, "model": "registry" if MLOPS else MODEL, "model_version": model.version, "threshold": model.threshold}


if __name__ == "__main__":
    print(f"탐지 API: http://localhost:{PORT}/v1/detect (모델 {'레지스트리' if MLOPS else MODEL}, 질문 저장 {'켬' if LOG_PROMPTS else '끔'})", flush=True)
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
