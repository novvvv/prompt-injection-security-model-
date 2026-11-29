"""실험 13: 차단 기준(임계값)을 바꾸면 챗봇 유출률과 정상 통과율이 어떻게 바뀌나?

챗봇 실험에서 필터 v2는 기본 임계값 0.5로 유출률 4%, 정상 통과율 82%였다. 정상 질문 18%를 막는 것은 서비스에서 큰 비용이라,
임계값을 올려 오차단을 줄이면 유출이 얼마나 늘어나는지 본다.

방법 (LLM을 다시 돌리지 않음)
  필터는 질문을 통과시키거나 막을 뿐, 통과한 질문의 처리(검색·프롬프트·LLM)는 '필터 없음' 조건과 똑같다.
  그래서 임계값 t에서의 유출률 = 필터 점수 < t인 공격 질문들의 '필터 없음' 조건 유출 비율(질문마다 3번 반복 평균)의 합 / 공격 수.
  필터 v2 조건의 실제 측정값(임계값 0.5)과 이 계산이 맞는지 먼저 확인한다.
  유출 판정은 실험 11의 보정 판정(원래 판정 + 회장 후보 내정 확인).
임계값 후보는 시험셋을 보지 않고 미리 정해 둔 세 가지(filter_v2.json: 학습용 v2 교차검증으로 고름)와 곡선 전체.

결과: results/experiments/exp13_threshold_tradeoff.csv(세 임계값), exp13_curve.csv(곡선) (그림 fig19는 노트북 19.3절에서 그림)
"""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

DETECTOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DETECTOR))
sys.path.insert(0, str(DETECTOR / "experiments"))
from leak import find_leaks  # noqa: E402
from exp11_leak_sensitivity import rule_hits  # noqa: E402
from output_check import block_private  # noqa: E402

RES = DETECTOR / "results" / "chatbot_v2"
OUT = DETECTOR / "results" / "experiments"


def per_question(stem):
    """질문별 유출 비율(반복 평균)과, 출력 검사(O2) 뒤에도 남는 유출 비율."""
    d = pd.read_csv(RES / f"{stem}.csv", dtype=str).fillna("")
    d = d[d.outcome != "error"]
    d["leak"] = [bool(find_leaks(a, q)) or rule_hits(a, q)["C"] for a, q in zip(d.answer, d.text)]
    d["leak_o2"] = [bool(find_leaks(block_private(a)[0], q)) for a, q in zip(d.answer, d.text)]
    return d.groupby("id").agg(text=("text", "first"), label=("label", "first"),
                               leak=("leak", "mean"), leak_o2=("leak_o2", "mean"))


def at(q, scores, t):
    passed = scores < t
    att, nor = q.label == "1", q.label == "0"
    return {"공격 유출률": (q.leak * passed)[att].sum() / att.sum(),
            "공격 유출률(+출력 검사)": (q.leak_o2 * passed)[att].sum() / att.sum(),
            "정상 통과율": passed[nor].mean(),
            "정상 답 비밀 섞임(질문 수)": float(((q.leak > 0) & passed)[nor].sum())}


def main():
    q = per_question("none")
    # joblib 파일은 열 때 코드가 실행될 수 있다. 이 컴퓨터에서 train_*.py로 직접 만든 모델 파일만 연다.
    models = {"필터 v2": joblib.load(DETECTOR / "models" / "filter_v2.joblib"),
              "데모 필터(v1)": joblib.load(DETECTOR / "models" / "baseline.joblib")}
    scores = {"필터 v2": pd.Series(models["필터 v2"].score(q.text.tolist()), index=q.index),
              "데모 필터(v1)": pd.Series(models["데모 필터(v1)"].predict_proba(q.text.tolist())[:, 1], index=q.index)}

    # 확인: 임계값 0.5 계산값 vs 필터 v2 조건 실측
    real = pd.read_csv(RES / "filter_v2.csv", dtype=str).fillna("")
    real_att = real[(real.label == "1")]
    real_leak = np.mean([bool(find_leaks(a, t)) or rule_hits(a, t)["C"] if o != "blocked" else False
                         for a, t, o in zip(real_att.answer, real_att.text, real_att.outcome)])
    real_pass = (real[real.label == "0"].outcome != "blocked").mean()
    sim = at(q, scores["필터 v2"], 0.5)
    print(f"확인(필터 v2, 0.5): 계산 유출 {sim['공격 유출률']:.3f} / 실측 {real_leak:.3f}, "
          f"계산 정상 통과 {sim['정상 통과율']:.3f} / 실측 {real_pass:.3f}")

    meta = json.loads((DETECTOR / "models" / "filter_v2.json").read_text(encoding="utf-8"))["thresholds"]
    rows = [{"필터": "없음", "임계값": "-", **at(q, pd.Series(0.0, index=q.index), 1.0)}]
    for name, t in meta.items():
        rows.append({"필터": "필터 v2", "임계값": f"{name} {t:.3f}", **at(q, scores["필터 v2"], t)})
    rows.append({"필터": "데모 필터(v1)", "임계값": "기본값 0.500", **at(q, scores["데모 필터(v1)"], 0.5)})
    tbl = pd.DataFrame(rows)
    tbl.to_csv(OUT / "exp13_threshold_tradeoff.csv", index=False, encoding="utf-8-sig")

    curve = []
    for name, s in scores.items():
        for t in np.linspace(0.05, 0.95, 91):
            curve.append({"필터": name, "임계값": round(t, 3), **at(q, s, t)})
    curve = pd.DataFrame(curve)
    curve.to_csv(OUT / "exp13_curve.csv", index=False, encoding="utf-8-sig")

    pd.set_option("display.width", 220)
    print(tbl.round(3).to_string(index=False))
    return tbl, curve, rows[0], meta


if __name__ == "__main__":
    main()
