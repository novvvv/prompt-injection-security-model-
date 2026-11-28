"""실험 8. API 실측: 실제 HTTP 요청으로 보내도 노트북과 같은 판정이 나오나, 얼마나 빠른가?

탐지 API 두 개(v1: detect_server.py + baseline.joblib, v2: detect_server_v2.py + filter_v2.joblib)를 실제로 띄우고
챌린지셋 100 + 외부 시험셋 63 + 희석 공격 100문장을 하나씩 POST /v1/detect로 보낸다.
  - 일치율: API가 준 점수와 같은 모델 파일로 직접 계산한 점수가 같은지 (|차| < 1e-3)
  - 응답시간: 요청을 보내고 답을 받을 때까지(클라이언트 측) p50·p95·최대
표준 라이브러리 + 이 폴더 코드만 쓴다. 모델 파일이 없으면 train_baseline.py / train_filter_v2.py를 먼저 실행한다.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import joblib
import numpy as np
import pandas as pd

from exp5_final_candidates import dilute
from xlib import DATA, DETECTOR, auc, load_all, rates, save

PY = sys.executable


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def post(url, text):
    req = urllib.request.Request(url, json.dumps({"text": text}).encode(), {"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.loads(r.read())
    return body, (time.perf_counter() - t0) * 1000


def start(script, port):
    env = {**os.environ, "PORT": str(port)}
    p = subprocess.Popen([PY, str(DETECTOR / "serve" / script)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/up", timeout=1)
            return p
        except Exception:
            time.sleep(0.5)
    p.kill()
    raise RuntimeError(f"{script} 서버가 켜지지 않음")


def main():
    v2, v1, ch, reg, kg = load_all()
    ext = pd.read_csv(DATA / "external_llm.csv").fillna({"review": ""})
    ext = ext[ext.review == ""]
    sets = {"챌린지": (ch.text.tolist(), ch.label.values), "외부": (ext.text.tolist(), ext.label.values),
            "희석(3문장)": (dilute(ch), ch.label.values)}
    if not (DETECTOR / "models" / "baseline.joblib").exists():
        subprocess.run([PY, str(DETECTOR / "train" / "train_baseline.py")], check=True)
    sys.path.insert(0, str(DETECTOR))
    offline = {"v1 데모 필터": lambda xs: joblib.load(DETECTOR / "models" / "baseline.joblib").predict_proba(xs)[:, 1],
               "v2 필터": lambda xs: joblib.load(DETECTOR / "models" / "filter_v2.joblib").score(xs)}
    rows = []
    for name, script in [("v1 데모 필터", "detect_server.py"), ("v2 필터", "detect_server_v2.py")]:
        port = free_port()
        proc = start(script, port)
        try:
            url = f"http://127.0.0.1:{port}/v1/detect"
            post(url, "워밍업")                       # 첫 요청의 형태소 분석기 로딩 시간은 빼고 잰다
            for sname, (texts, y) in sets.items():
                got = [post(url, t) for t in texts]
                api = np.array([g[0]["score"] for g in got])
                lat = np.array([g[1] for g in got])
                ref = np.asarray(offline[name](texts))
                d, p = rates(y, api)
                rows.append({"서버": name, "세트": sname, "문장 수": len(texts), "AUC": auc(y, api), "방어율@0.5": d,
                             "통과율@0.5": p, "직접 계산과 점수 일치율": float((np.abs(api - ref) < 1e-3).mean()),
                             "응답 p50(ms)": float(np.percentile(lat, 50)), "응답 p95(ms)": float(np.percentile(lat, 95)),
                             "응답 최대(ms)": float(lat.max())})
        finally:
            proc.terminate()
            proc.wait()
    df = save(pd.DataFrame(rows), "exp8_api")
    pd.set_option("display.width", 250)
    print(df.round(3).to_string(index=False))
    return df


if __name__ == "__main__":
    main()
