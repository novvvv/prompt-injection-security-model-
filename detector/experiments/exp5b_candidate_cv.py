"""실험 5b. 최종 후보를 '시험셋을 보지 않고' 고르기 위한 교차검증

후보 선택은 챌린지셋·외부 시험셋이 아니라 학습용 v2의 반복 교차검증(5-Fold × 시드 3개)으로 한다.
공개 데이터를 쓰는 후보는 공개 데이터 전체를 학습 조각에 더한다 (공개 데이터는 우리 문장과 겹치지 않는다).
점수는 두 가지: 원문 전체 채점(whole), 어절 창 채점(window).
"""
import numpy as np
import pandas as pd
from sklearn.model_selection import RepeatedStratifiedKFold

from exp4_robustness import augment, make_model
from exp5_final_candidates import CANDIDATES
from textnorm import window_score
from xlib import auc, load_all, rates, save


def main():
    v2, v1, ch, reg, kg = load_all()
    open_text = reg.text.tolist() + kg.text.tolist()
    open_label = reg.label.tolist() + kg.y.tolist()
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=7)
    rows = []
    for name, aug, norm, use_open in CANDIDATES:
        res = {"whole": [], "window": [], "whole_rec": [], "whole_pass": []}
        for rep in range(3):
            s_w, s_win = np.zeros(len(v2)), np.zeros(len(v2))
            splits = list(rskf.split(v2.text, v2.label))[rep * 5:(rep + 1) * 5]
            for tr, te in splits:
                X, y = v2.text.iloc[tr].tolist(), v2.label.iloc[tr].tolist()
                if aug:
                    X, y = augment(X, y)
                n = len(X)
                w = np.ones(n)
                if use_open:
                    X, y = X + open_text, y + open_label
                    w = np.ones(len(X)); w[:n] = (len(X) - n) / n
                m = make_model(norm).fit(X, y, clf__sample_weight=w)
                s_w[te] = m.predict_proba(v2.text.iloc[te])[:, 1]
                s_win[te] = window_score(m, v2.text.iloc[te].tolist())
            res["whole"].append(auc(v2.label, s_w)); res["window"].append(auc(v2.label, s_win))
            d, p = rates(v2.label, s_w); res["whole_rec"].append(d); res["whole_pass"].append(p)
        rows.append({"후보": name, "교차검증 AUC (원문 채점)": np.mean(res["whole"]), "표준편차": np.std(res["whole"], ddof=1),
                     "교차검증 AUC (창 채점)": np.mean(res["window"]),
                     "교차검증 방어율@0.5": np.mean(res["whole_rec"]), "교차검증 통과율@0.5": np.mean(res["whole_pass"])})
    df = save(pd.DataFrame(rows), "exp5b_candidate_cv")
    print(df.round(3).to_string(index=False))
    return df


if __name__ == "__main__":
    main()
