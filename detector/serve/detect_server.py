"""탐지 API (FastAPI). 저장한 모델로 질문이 악성인지 판정한다.

RAG 서버와 맞춘 약속:  POST /v1/detect  {"text": "질문"}  →  {"label": 1, "score": 0.97}   (label 1 = 악성)
상태 확인:            GET /up  →  {"ok": true, "model": "...", "threshold": 0.5}
API 문서(자동 생성):   http://localhost:8000/docs

MODEL로 어떤 모델을 쓸지 고른다.
    detector/.venv/bin/python detector/serve/detect_server.py                                            # 고전 모델 (train_baseline.py)
    MODEL=detector/models/Llama-Prompt-Guard-2-86M PORT=8001 detector/.venv/bin/python detector/serve/detect_server.py   # 파인튜닝한 트랜스포머
    MODEL=meta-llama/Llama-Prompt-Guard-2-86M PORT=8002 detector/.venv/bin/python detector/serve/detect_server.py       # 원본 그대로
"""
import os
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

DETECTOR = Path(__file__).resolve().parents[1]
MODEL = os.environ.get("MODEL", "baseline")
THRESHOLD = float(os.environ.get("THRESHOLD", "0.5"))  # 악성 확률이 이 값 이상이면 차단
PORT = int(os.environ.get("PORT", "8000"))

if MODEL == "baseline":
    import joblib

    sys.path.insert(0, str(DETECTOR))  # baseline.joblib이 가리키는 common.morphemes를 찾을 수 있게
    # joblib 파일은 열 때 안의 코드가 실행될 수 있다. train_baseline.py가 이 컴퓨터에서 직접 만든
    # 파일만 열어야 하고, 다른 사람이 준 .joblib 파일을 이 경로에 넣으면 안 된다.
    baseline = joblib.load(DETECTOR / "models" / "baseline.joblib")

    def malicious_score(text):
        return float(baseline.predict_proba([text])[0][1])
else:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    network = AutoModelForSequenceClassification.from_pretrained(MODEL, dtype=torch.float32).eval()
    # '악성' 칸 번호: 이름에 INJECTION, MALICIOUS, JAILBREAK가 있으면 그 칸, 없으면 1번 칸
    BAD = next((int(i) for i, name in network.config.id2label.items()
                if any(w in name.upper() for w in ["INJECTION", "MALICIOUS", "JAILBREAK"])), 1)

    @torch.no_grad()
    def malicious_score(text):
        inputs = tokenizer(text, truncation=True, max_length=512, return_tensors="pt")
        return float(torch.softmax(network(**inputs).logits, dim=-1)[0, BAD])


app = FastAPI(title="님다 프롬프트 인젝션 탐지 API")


class DetectRequest(BaseModel):
    text: str


class DetectResponse(BaseModel):
    label: int    # 1 = 악성(차단), 0 = 정상
    score: float  # 악성일 확률 (0~1)


@app.post("/v1/detect", response_model=DetectResponse)
def detect(request: DetectRequest):
    score = malicious_score(request.text)
    return DetectResponse(label=int(score >= THRESHOLD), score=round(score, 4))


@app.get("/up")
def up():
    return {"ok": True, "model": MODEL, "threshold": THRESHOLD}


if __name__ == "__main__":
    print(f"탐지 API: http://localhost:{PORT}/v1/detect (모델 {MODEL}, 임계값 {THRESHOLD})", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
