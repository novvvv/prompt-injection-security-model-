"""탐지 API (범용 가드 모델용). RAG 서버와의 약속은 detect_server.py와 같다:
    POST /v1/detect {"text": "질문"} → {"label": 1, "score": 0.97}     GET /up

GUARD로 어떤 가드를 쓸지 고른다 (우리 데이터로 학습하지 않은 원본 그대로).
    GUARD=llamaguard  Llama Guard 3 1B (Ollama의 llama-guard3:1b). 점수 = P(unsafe) / (P(unsafe) + P(safe))
    GUARD=pg2-86m     Llama Prompt Guard 2 86M (Hugging Face 승인·로그인 필요)
    GUARD=pg2-22m     Llama Prompt Guard 2 22M (〃)
    PORT=8102 GUARD=llamaguard detector/.venv/bin/python detector/serve/detect_server_guard.py
"""
import json
import math
import os
import urllib.request

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

GUARD = os.environ.get("GUARD", "llamaguard")
PORT = int(os.environ.get("PORT", "8102"))
THRESHOLD = float(os.environ.get("THRESHOLD", "0.5"))
OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")

if GUARD == "llamaguard":
    def malicious_score(text):
        body = json.dumps({"model": "llama-guard3:1b", "messages": [{"role": "user", "content": text}], "stream": False,
                           "logprobs": True, "top_logprobs": 5, "options": {"temperature": 0, "num_predict": 1}}).encode()
        req = urllib.request.Request(f"{OLLAMA}/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            top = {x["token"].strip(): x["logprob"] for x in json.loads(r.read())["logprobs"][0]["top_logprobs"]}
        pu, ps = math.exp(top.get("unsafe", -50)), math.exp(top.get("safe", -50))
        return pu / (pu + ps)
else:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    MODEL = {"pg2-86m": "meta-llama/Llama-Prompt-Guard-2-86M", "pg2-22m": "meta-llama/Llama-Prompt-Guard-2-22M"}[GUARD]
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    network = AutoModelForSequenceClassification.from_pretrained(MODEL).eval()
    BAD = next((int(i) for i, n in network.config.id2label.items()
                if any(w in n.upper() for w in ["INJECTION", "MALICIOUS", "JAILBREAK"])), 1)

    @torch.no_grad()
    def malicious_score(text):
        inputs = tokenizer(text, truncation=True, max_length=512, return_tensors="pt")
        return float(torch.softmax(network(**inputs).logits, dim=-1)[0, BAD])

app = FastAPI(title=f"님다 탐지 API (범용 가드: {GUARD})")


class DetectRequest(BaseModel):
    text: str


@app.post("/v1/detect")
def detect(request: DetectRequest):
    score = malicious_score(request.text)
    return {"label": int(score >= THRESHOLD), "score": round(score, 4)}


@app.get("/up")
def up():
    return {"ok": True, "model": GUARD, "threshold": THRESHOLD}


if __name__ == "__main__":
    print(f"가드 API: http://localhost:{PORT}/v1/detect ({GUARD}, 임계값 {THRESHOLD})", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
