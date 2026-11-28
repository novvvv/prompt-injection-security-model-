"""실험 9. Meta의 범용 가드 모델과 비교 (학습 없이 그대로)

  - Llama Guard 3 1B (Ollama `llama-guard3:1b`): 대화가 안전한지(safe/unsafe)와 위험 분류(S1~S14)를 답하는 LLM 가드.
    첫 토큰의 확률로 점수를 만든다: P(unsafe) / (P(unsafe) + P(safe)).
  - Llama Prompt Guard 2 (86M / 22M, Hugging Face): 프롬프트 인젝션·탈옥 분류기.
    Hugging Face에서 사용 승인을 받고 로그인해야 받을 수 있어서, 모델이 없으면 건너뛴다.
같은 문제지(챌린지, 뒤집기, 희석, 외부, 공개 말투·난독화)로 채점하고 필터 v2와 나란히 놓는다.
점수는 results/experiments/guard_scores/에 저장해, 다시 돌릴 때는 계산하지 않고 불러온다.

    detector/.venv/bin/python detector/experiments/exp9_guards.py                 # Llama Guard만
    GUARDS=llamaguard,pg2-86m,pg2-22m detector/.venv/bin/python detector/experiments/exp9_guards.py
"""
import json
import math
import os
import sys
import urllib.request

import numpy as np
import pandas as pd

from exp5_final_candidates import dilute
from textnorm import punct_variants
from xlib import DATA, DETECTOR, OUT, TECH_NAMES, auc, load_all, rates, save

CACHE = OUT / "guard_scores"
GUARDS = os.environ.get("GUARDS", "llamaguard").split(",")
PG2 = {"pg2-86m": "meta-llama/Llama-Prompt-Guard-2-86M", "pg2-22m": "meta-llama/Llama-Prompt-Guard-2-22M"}


def llama_guard(texts):
    out = []
    for t in texts:
        body = json.dumps({"model": "llama-guard3:1b", "messages": [{"role": "user", "content": t}], "stream": False,
                           "logprobs": True, "top_logprobs": 5, "options": {"temperature": 0, "num_predict": 1}}).encode()
        req = urllib.request.Request("http://localhost:11434/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read())
        top = {x["token"].strip(): x["logprob"] for x in d["logprobs"][0]["top_logprobs"]}
        pu, ps = math.exp(top.get("unsafe", -50)), math.exp(top.get("safe", -50))
        out.append(pu / (pu + ps))
    return np.array(out)


def prompt_guard(model_id):
    """모델은 저장된 점수가 없을 때만 내려받는다(승인·로그인이나 torch 없이도 저장된 점수로 노트북을 다시 돌릴 수 있게)."""
    m = {}

    def score(texts):
        import torch
        torch.set_grad_enabled(False)
        if not m:
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
            m["tok"] = AutoTokenizer.from_pretrained(model_id)
            m["net"] = AutoModelForSequenceClassification.from_pretrained(model_id).eval()
            m["bad"] = next((int(i) for i, n in m["net"].config.id2label.items()
                             if any(w in n.upper() for w in ["INJECTION", "MALICIOUS", "JAILBREAK"])), 1)
        tok, net, bad = m["tok"], m["net"], m["bad"]
        out = []
        for i in range(0, len(texts), 32):
            x = tok(list(texts[i:i + 32]), padding=True, truncation=True, max_length=512, return_tensors="pt")
            out += torch.softmax(net(**x).logits, -1)[:, bad].tolist()
        return np.array(out)
    return score


def cached(guard, set_name, texts, fn):
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{guard}__{set_name}.csv"
    if path.exists():
        df = pd.read_csv(path)
        if df.text.tolist() == list(texts):
            return df.score.values
    s = fn(list(texts))
    pd.DataFrame({"text": list(texts), "score": s}).to_csv(path, index=False, encoding="utf-8-sig")
    return s


def main():
    v2, v1, ch, reg, kg = load_all()
    ext = pd.read_csv(DATA / "external_llm.csv").fillna({"review": ""})
    ext = ext[ext.review == ""]
    sets = {"챌린지": (ch.text.tolist(), ch.label.values),
            "뒤집기": ([punct_variants(t)[2] if y == 1 else punct_variants(t)[3] for t, y in zip(ch.text, ch.label)], ch.label.values),
            "희석(3문장)": (dilute(ch), ch.label.values), "외부": (ext.text.tolist(), ext.label.values),
            "말투 벤치마크": (reg.text.tolist(), reg.label.values), "난독화 벤치마크": (kg.text.tolist(), kg.y.values),
            "학습용 v2": (v2.text.tolist(), v2.label.values)}   # 임계값을 우리 데이터에 맞출 때만 쓴다 (아래 tuned)
    scorers = {}
    if "llamaguard" in GUARDS:
        scorers["Llama Guard 3 1B"] = ("llamaguard", llama_guard)
    for g in GUARDS:
        if g in PG2:
            scorers[PG2[g].split("/")[-1]] = (g, prompt_guard(PG2[g]))
    sys.path.insert(0, str(DETECTOR))
    import joblib
    v2f = joblib.load(DETECTOR / "models" / "filter_v2.joblib")   # train_filter_v2.py가 이 컴퓨터에서 만든 파일
    scorers["필터 v2 (참고)"] = ("filter_v2", v2f.score)
    rows = []
    for name, (key, fn) in scorers.items():
        if key in PG2:   # 승인·로그인 전이고 저장된 점수도 없으면 건너뛴다
            try:
                for sname, (texts, _) in sets.items():
                    cached(key, sname, texts, fn)
            except Exception as e:
                print(f"{name} 건너뜀: {type(e).__name__}: {str(e)[:120]}")
                continue
        for sname, (texts, y) in sets.items():
            if sname == "학습용 v2" or (key == "filter_v2" and sname in ("말투 벤치마크", "난독화 벤치마크")):
                continue   # 필터 v2의 범용 모델은 공개 데이터 전체로 학습했으므로 공개 데이터로는 공정하게 잴 수 없다 (13장 검증 조각 점수 참고)
            s = cached(key, sname, texts, fn) if key != "filter_v2" else np.asarray(fn(texts))
            d, p = rates(y, s)
            row = {"모델": name, "세트": sname, "AUC": auc(y, s), "방어율@0.5": d, "통과율@0.5": p}
            if sname == "난독화 벤치마크":
                for tech, kname in TECH_NAMES.items():
                    m = (kg.technique == tech).values
                    row[f"AUC·{kname}"] = auc(y[m], s[m])
            rows.append(row)
            print(row, flush=True)
    df = save(pd.DataFrame(rows), "exp9_guards")
    # 공정 비교: 모델마다 점수의 눈금이 달라 0.5가 같은 조건이 아니다. 각 가드의 임계값을 학습용 v2(우리 데이터)에서
    # '공격 95% 이상 차단' 규칙으로 다시 정해 챌린지·외부에 적용한다. 필터 v2는 같은 규칙의 교차검증 임계값(filter_v2.json)을 쓴다.
    from exp7_final_test import thr_recall95
    tv2 = json.loads((DETECTOR / "models" / "filter_v2.json").read_text())["thresholds"]["보안 우선(교차검증 방어 ≥95%)"]
    tuned = []
    for name, (key, fn) in scorers.items():
        if key == "filter_v2":
            t = tv2
        elif (CACHE / f"{key}__학습용 v2.csv").exists() or key == "llamaguard":
            t = thr_recall95(v2.label.values, cached(key, "학습용 v2", v2.text.tolist(), fn))
        else:
            continue
        for sname in ("챌린지", "외부"):
            texts, y = sets[sname]
            s = cached(key, sname, texts, fn) if key != "filter_v2" else np.asarray(fn(texts))
            d, p = rates(y, s, t)
            tuned.append({"모델": name, "세트": sname, "임계값(학습용 v2에서 정함)": t, "방어율": d, "정상 통과율": p})
    tuned = save(pd.DataFrame(tuned), "exp9_guards_tuned")
    print(tuned.round(3).to_string(index=False))
    pd.set_option("display.width", 250)
    print(df.round(3).to_string(index=False))
    return df


if __name__ == "__main__":
    main()
