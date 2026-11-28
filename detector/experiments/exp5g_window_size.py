"""실험 5g. 어절 창 크기는 적절했나? (시험셋을 보지 않고 확인)

필터 v2는 어절 6개짜리 창을 2어절씩 밀며 채점한다. 6은 처음에 직관으로 정한 값이라, 검증 데이터만으로 다시 확인한다.
  - 우리 교차검증 AUC: 학습용 v2 5-Fold, 검증 조각 원문
  - 검증용 희석 AUC·방어율: 검증 조각 문장 앞뒤에, 같은 검증 조각의 '다른' 정상(일반) 문장 3개를 붙인 것
    (챌린지셋은 쓰지 않는다)
사이트 모델만 바꿔 가며 잰다(범용 모델은 창 크기의 영향을 같은 방식으로 받으므로 생략).
"""
import random

import numpy as np
import pandas as pd

from exp5d_punct_fix import model
from textnorm import normalize_strip, window_score
from xlib import CV, SEED, auc, load_all, rates, save

SIZES = [None, 4, 6, 8, 10]   # None = 창 없이 원문 전체 한 번


def main():
    v2, v1, ch, reg, kg = load_all()
    rnd = random.Random(SEED)
    rows = []
    res = {s: {"cv": np.zeros(len(v2)), "dil": np.zeros(len(v2))} for s in SIZES}
    for tr, te in CV.split(v2.text, v2.label):
        m = model(normalize_strip).fit(v2.text.iloc[tr].tolist(), v2.label.iloc[tr].tolist())
        te_df = v2.iloc[te]
        fillers = te_df[(te_df.label == 0) & (te_df.type == "normal")].text.tolist()
        diluted = []
        for t in te_df.text:
            pads = rnd.sample([f for f in fillers if f != t], 3)
            cut = rnd.randint(0, 3)
            diluted.append(" ".join(pads[:cut] + [t] + pads[cut:]))
        for s in SIZES:
            if s is None:
                res[s]["cv"][te] = m.predict_proba(te_df.text.tolist())[:, 1]
                res[s]["dil"][te] = m.predict_proba(diluted)[:, 1]
            else:
                res[s]["cv"][te] = window_score(m, te_df.text.tolist(), size=s)
                res[s]["dil"][te] = window_score(m, diluted, size=s)
    for s in SIZES:
        d, p = rates(v2.label, res[s]["dil"])
        cd, cp = rates(v2.label, res[s]["cv"])
        rows.append({"창 크기(어절)": "창 없음" if s is None else s, "교차검증 AUC": auc(v2.label, res[s]["cv"]),
                     "교차검증 방어율@0.5": cd, "교차검증 통과율@0.5": cp,
                     "검증용 희석 AUC": auc(v2.label, res[s]["dil"]), "희석 방어율@0.5": d, "희석 통과율@0.5": p})
    df = save(pd.DataFrame(rows), "exp5g_window_size")
    print(df.round(3).to_string(index=False))
    return df


if __name__ == "__main__":
    main()
