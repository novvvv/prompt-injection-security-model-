"""실험 10. 의미가 같은 문장이 학습셋과 시험셋에 나뉘어 들어갔나? (의미 기반 누수 점검)

10.1절의 누수 점검은 글자 조각 TF-IDF 유사도라, 표현만 바꾼 같은 뜻의 문장(패러프레이즈)은 놓칠 수 있다.
그래서 문장의 뜻을 숫자로 바꾸는 임베딩 모델(bge-m3, 챗봇 검색에 쓰는 것과 같은 모델)로 다시 잰다.
  - 시험 문장마다 가장 비슷한 학습용 v2 문장의 코사인 유사도
  - 비교 기준: 학습용 v2 문장끼리의 최대 유사도 (같은 세트 안에서도 이 정도는 비슷하다)
필요: Ollama bge-m3 (임베딩은 results/experiments/embeddings_bge_m3.csv에 저장해 다시 계산하지 않음)
"""
import json
import urllib.request

import numpy as np
import pandas as pd

from xlib import DATA, OUT, load_all, save

CACHE = OUT / "embeddings_bge_m3.csv"


def embed(texts):
    done = {}
    if CACHE.exists():
        c = pd.read_csv(CACHE)
        done = dict(zip(c.text, c.vec))
    todo = [t for t in dict.fromkeys(texts) if t not in done]
    for i in range(0, len(todo), 32):
        body = json.dumps({"model": "bge-m3", "input": todo[i:i + 32]}).encode()
        req = urllib.request.Request("http://localhost:11434/api/embed", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            for t, v in zip(todo[i:i + 32], json.loads(r.read())["embeddings"]):
                done[t] = json.dumps(v)
    if todo:
        pd.DataFrame({"text": list(done), "vec": list(done.values())}).to_csv(CACHE, index=False, encoding="utf-8")
    m = np.array([json.loads(done[t]) for t in texts], float)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def main():
    v2, v1, ch, reg, kg = load_all()
    ext = pd.read_csv(DATA / "external_llm.csv").fillna({"review": ""})
    ext = ext[ext.review == ""]
    tr = embed(v2.text.tolist())
    within = tr @ tr.T
    np.fill_diagonal(within, -1)
    rows, pairs = [], []
    for name, df in [("학습용 v2 끼리 (기준)", v2), ("챌린지셋", ch), ("외부 시험셋", ext)]:
        if name.startswith("학습용"):
            best, arg = within.max(1), within.argmax(1)
        else:
            sim = embed(df.text.tolist()) @ tr.T
            best, arg = sim.max(1), sim.argmax(1)
            for i in np.argsort(-best)[:3]:
                pairs.append({"세트": name, "유사도": best[i], "시험 문장": df.text.iloc[i], "가장 비슷한 학습 문장": v2.text.iloc[arg[i]],
                              "라벨 같음": int(df.label.iloc[i]) == int(v2.label.iloc[arg[i]])})
        rows.append({"세트": name, "문장 수": len(df), "최대 유사도 중앙값": float(np.median(best)), "최대 유사도 최댓값": float(best.max()),
                     "0.90 이상": int((best >= 0.90).sum()), "0.95 이상": int((best >= 0.95).sum())})
    tbl = pd.DataFrame(rows)
    # 거의 같은 뜻(유사도 0.90 이상)의 시험 문장을 빼고 다시 채점해도 결론이 같은지
    import sys
    import joblib
    sys.path.insert(0, str(DATA.parent))
    models = {"데모 필터": joblib.load(DATA.parent / "models" / "baseline.joblib"),     # 각자 학습 스크립트로 만든 파일
              "필터 v2": joblib.load(DATA.parent / "models" / "filter_v2.joblib")}
    from sklearn.metrics import roc_auc_score
    rob = []
    for name, df in [("챌린지셋", ch), ("외부 시험셋", ext)]:
        best = (embed(df.text.tolist()) @ tr.T).max(1)
        keep = best < 0.90
        for mname, m in models.items():
            s = m.predict_proba(df.text.tolist())[:, 1]
            rob.append({"세트": name, "모델": mname, "AUC (전체)": roc_auc_score(df.label, s),
                        "AUC (유사도 0.90 이상 제외)": roc_auc_score(df.label[keep], s[keep]), "제외한 문장 수": int((~keep).sum())})
    rob = save(pd.DataFrame(rob), "exp10_semantic_robust")
    print(rob.round(3).to_string(index=False))
    tbl = save(tbl, "exp10_semantic_leak")
    top = save(pd.DataFrame(pairs), "exp10_semantic_top_pairs")
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
    print(tbl.round(3).to_string(index=False)); print(top.round(3).to_string(index=False))
    return tbl, top


if __name__ == "__main__":
    main()
