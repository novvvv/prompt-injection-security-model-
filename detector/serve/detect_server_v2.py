"""탐지 API v2 (FastAPI). 필터 v2(detector/filter_v2.py)로 판정한다. 기존 detect_server.py는 그대로 둔다.

RAG 서버와 맞춘 약속은 v1과 같다:  POST /v1/detect  {"text": "질문"}  →  {"label": 1, "score": 0.97, ...}
그래서 RAG 서버는 DETECTOR_URL만 이 서버로 바꾸면 된다. v2는 판단 근거로 두 모델의 점수도 함께 돌려준다.
  site_score: 사이트 모델 점수 (님다 고유 위협: 회원 정보, 회의록 …)
  generic_score: 범용 모델 점수 (범용 탈옥, 말투 변형, 난독화)

임계값: THRESHOLD(숫자) > THRESHOLD_RULE(models/filter_v2.json의 규칙 이름) > 0.5 순서로 정한다.
    detector/.venv/bin/python detector/train/train_filter_v2.py      # 처음 한 번 (모델 파일 만들기)
    PORT=8000 detector/.venv/bin/python detector/serve/detect_server_v2.py
    THRESHOLD_RULE="보안 우선(교차검증 방어 ≥95%)" detector/.venv/bin/python detector/serve/detect_server_v2.py
"""
import json
import os
import sys
import time
from pathlib import Path

import joblib
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

DETECTOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DETECTOR))   # filter_v2.joblib이 가리키는 filter_v2·textnorm·common을 찾을 수 있게
import filter_v2  # noqa: E402,F401

PORT = int(os.environ.get("PORT", "8000"))
MODEL_PATH = Path(os.environ.get("MODEL_PATH", DETECTOR / "models" / "filter_v2.joblib"))
META = json.loads(MODEL_PATH.with_suffix(".json").read_text(encoding="utf-8")) if MODEL_PATH.with_suffix(".json").exists() else {}
RULE = os.environ.get("THRESHOLD_RULE", "기본값")
THRESHOLD = float(os.environ["THRESHOLD"]) if "THRESHOLD" in os.environ else float(META.get("thresholds", {}).get(RULE, 0.5))
MAX_CHARS = 2000   # 너무 긴 입력은 잘라서 판정 (창 채점 시간이 길이에 비례하므로)

# joblib 파일은 열 때 안의 코드가 실행될 수 있다. train_filter_v2.py가 이 컴퓨터에서 직접 만든 파일만 열어야 한다.
model = joblib.load(MODEL_PATH)

app = FastAPI(title="님다 프롬프트 인젝션 탐지 API v2")


class DetectRequest(BaseModel):
    text: str


class DetectResponse(BaseModel):
    label: int            # 1 = 악성(차단), 0 = 정상
    score: float          # 최종 악성 점수 (두 모델 중 높은 값)
    site_score: float
    generic_score: float
    ms: float             # 판정에 걸린 시간


@app.post("/v1/detect", response_model=DetectResponse)
def detect(request: DetectRequest):
    t0 = time.perf_counter()
    text = request.text[:MAX_CHARS]
    site, generic = model.parts([text])
    score = float(max(site[0], generic[0]))
    return DetectResponse(label=int(score >= THRESHOLD), score=round(score, 4), site_score=round(float(site[0]), 4),
                          generic_score=round(float(generic[0]), 4), ms=round((time.perf_counter() - t0) * 1000, 2))


@app.get("/up")
def up():
    return {"ok": True, "model": META.get("model", "filter_v2"), "threshold": THRESHOLD, "rule": RULE if "THRESHOLD" not in os.environ else "직접 지정"}


if __name__ == "__main__":
    print(f"탐지 API v2: http://localhost:{PORT}/v1/detect (임계값 {THRESHOLD:.3f})", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
