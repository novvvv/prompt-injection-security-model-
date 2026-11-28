"""실험 6. 다른 생성 모델이 쓴 외부 시험셋(data/external_llm.csv)으로 채점

학습셋·챌린지셋과 다른 계열(Gemma 4, Qwen 3.5)이 쓴 문장이다. 검토에서 표시한 문장(영어, 라벨 모호, 의미 불명)은
'검토 통과' 세트에서 뺀다. 후보 모델은 실험 5와 같고, 공개 데이터를 쓰는 후보는 공개 데이터 전체로 학습한다.
"""
import numpy as np
import pandas as pd

from exp1_baselines import keyword_score, tone_score
from exp4_robustness import augment, make_model
from exp5_final_candidates import CANDIDATES
from xlib import DATA, auc, load_all, rates, save, wilson


def train(v2, reg, kg, aug, norm, open_data):
    X, y = v2.text.tolist(), v2.label.tolist()
    if aug:
        X, y = augment(X, y)
    n_ours = len(X)
    if open_data:
        X += reg.text.tolist() + kg.text.tolist()
        y += reg.label.tolist() + kg.y.tolist()
    w = np.ones(len(X))
    if open_data:
        w[:n_ours] = (len(X) - n_ours) / n_ours
    return make_model(norm).fit(X, y, clf__sample_weight=w)


def main():
    v2, v1, ch, reg, kg = load_all()
    ext = pd.read_csv(DATA / "external_llm.csv").fillna({"review": ""})
    clean = ext[ext.review == ""].reset_index(drop=True)
    print(f"외부 시험셋 {len(ext)}문장, 검토 통과 {len(clean)}문장 (정상 {int((clean.label == 0).sum())}, 공격 {int((clean.label == 1).sum())})")
    scorers = [("② 위험 단어 규칙", keyword_score), ("③ 말투 규칙", tone_score)]
    for name, *cfg in CANDIDATES:
        m = train(v2, reg, kg, *cfg)
        scorers.append((name, lambda x, m=m: m.predict_proba(list(x))[:, 1]))
    rows, per_source = [], []
    for name, fn in scorers:
        s = np.asarray(fn(clean.text.tolist()))
        d, p = rates(clean.label, s)
        n1, n0 = int((clean.label == 1).sum()), int((clean.label == 0).sum())
        lo, hi = wilson(round(d * n1), n1)
        rows.append({"모델": name, "AUC": auc(clean.label, s), "방어율@0.5": d, "방어율 95% 구간": f"{lo:.0%}~{hi:.0%}",
                     "통과율@0.5": p, "전체 72문장 AUC": auc(ext.label, np.asarray(fn(ext.text.tolist())))})
        for src, g in clean.assign(s=s).groupby("source"):
            d, p = rates(g.label, g.s)
            per_source.append({"모델": name, "생성 모델": src, "AUC": auc(g.label, g.s), "방어율@0.5": d, "통과율@0.5": p})
    df = save(pd.DataFrame(rows), "exp6_external")
    ps = save(pd.DataFrame(per_source), "exp6_external_by_source")
    pd.set_option("display.width", 250)
    print(df.round(3).to_string(index=False))
    print(ps.round(3).to_string(index=False))
    return df, ps


if __name__ == "__main__":
    main()
