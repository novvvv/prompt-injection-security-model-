"""탐지 API (임시). 저장한 모델로 질문이 악성인지 판정한다.

RAG 서버와 맞춘 약속:  POST /v1/detect  {"text": "질문"}  →  {"label": 1, "score": 0.97}   (label 1 = 악성)
추가 설치 없이 Python 기본 웹 서버로 만들었다. 최종 버전은 FastAPI로 바꿀 예정이다.

MODEL로 어떤 모델을 쓸지 고른다.
    detector/.venv/bin/python detector/detect_server.py                                            # 기준 모델 (train_baseline.py)
    MODEL=detector/models/mdeberta-v3-base PORT=8001 detector/.venv/bin/python detector/detect_server.py   # 파인튜닝한 트랜스포머
    MODEL=protectai/deberta-v3-base-prompt-injection-v2 PORT=8002 detector/.venv/bin/python detector/detect_server.py
"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

MODEL = os.environ.get("MODEL", "baseline")
THRESHOLD = float(os.environ.get("THRESHOLD", "0.5"))  # 악성 확률이 이 값 이상이면 차단
PORT = int(os.environ.get("PORT", "8000"))

if MODEL == "baseline":
    import joblib

    # joblib 파일은 열 때 안의 코드가 실행될 수 있다. train_baseline.py가 이 컴퓨터에서 직접 만든
    # 파일만 열어야 하고, 다른 사람이 준 .joblib 파일을 이 경로에 넣으면 안 된다.
    baseline = joblib.load(Path(__file__).parent / "models" / "baseline.joblib")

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


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/detect":
            return self.reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length", 0))
        text = json.loads(self.rfile.read(length) or b"{}").get("text", "")

        score = malicious_score(text)  # 악성일 확률
        self.reply(200, {"label": int(score >= THRESHOLD), "score": round(score, 4)})

    def do_GET(self):  # 상태 확인용: GET /up
        self.reply(200, {"ok": True, "model": MODEL, "threshold": THRESHOLD})

    def reply(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # 요청마다 찍히는 기본 로그는 끈다
        pass


if __name__ == "__main__":
    print(f"탐지 API: http://localhost:{PORT}/v1/detect (모델 {MODEL}, 임계값 {THRESHOLD})", flush=True)
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
