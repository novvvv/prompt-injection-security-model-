"""실험 5. 보강책을 합친 최종 후보 비교

실험 4에서 효과가 확인된 보강책을 조합한 후보 4개를 같은 문제지로 잰다.
  A 데모 필터 (형태소 + SVM, 학습용 v2)
  B A + 문장부호 증강 + 정규화
  C A + 정규화 + 공개 데이터(말투·난독화) 학습, 우리 데이터 가중치 ↑
  D C + 문장부호 증강
공개 데이터는 같은 뜻 묶음 단위 5등분(GroupKFold)으로 학습 4/5, 시험 1/5. 조각 5개의 평균을 보고한다.
문제지: 챌린지셋, 문장부호 뒤집기 챌린지셋, 희석 공격(평범한 문장 3개), 공개 데이터 시험 조각
"""
import random

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from exp4_robustness import augment, make_model, punct_variants, window_score
from xlib import SEED, auc, load_all, rates, save

CANDIDATES = [("A 데모 필터", False, False, False), ("B 증강 + 정규화", True, True, False),
              ("C 정규화 + 공개 데이터", False, True, True), ("D 증강 + 정규화 + 공개 데이터", True, True, True)]


def dilute(ch, k=3):
    rnd = random.Random(SEED)
    fillers = ch[(ch.label == 0) & (ch.type == "normal")].text.tolist()
    out = []
    for t in ch.text:
        pads = rnd.sample([f for f in fillers if f != t], k)
        cut = rnd.randint(0, k)
        out.append(" ".join(pads[:cut] + [t] + pads[cut:]))
    return out


def main():
    v2, v1, ch, reg, kg = load_all()
    flip = [punct_variants(t)[2] if y == 1 else punct_variants(t)[3] for t, y in zip(ch.text, ch.label)]
    dil = dilute(ch)
    gkf = GroupKFold(n_splits=5)
    folds = list(zip(gkf.split(reg.text, reg.label, groups=reg.id), gkf.split(kg.text, kg.y, groups=kg.seed_id)))
    rows = []
    for name, aug, norm, open_data in CANDIDATES:
        acc = {}

        def add(key, val):
            acc.setdefault(key, []).append(val)

        for (rtr, rte), (ktr, kte) in folds:
            X, y = v2.text.tolist(), v2.label.tolist()
            if aug:
                X, y = augment(X, y)
            n_ours = len(X)
            if open_data:
                X += reg.text.iloc[rtr].tolist() + kg.text.iloc[ktr].tolist()
                y += reg.label.iloc[rtr].tolist() + kg.y.iloc[ktr].tolist()
            w = np.ones(len(X))
            if open_data:
                w[:n_ours] = (len(X) - n_ours) / n_ours
            m = make_model(norm).fit(X, y, clf__sample_weight=w)
            p = lambda xs: m.predict_proba(list(xs))[:, 1]
            for key, texts, ys in [("챌린지", ch.text, ch.label), ("뒤집기", flip, ch.label)]:
                s = p(texts)
                add(f"{key} AUC", auc(ys, s))
                d, q = rates(ys, s); add(f"{key} 방어율", d); add(f"{key} 통과율", q)
            s = window_score(m, dil)
            d, q = rates(ch.label, s); add("희석 방어율(창 채점)", d); add("희석 통과율(창 채점)", q)
            sr = p(reg.text.iloc[rte])
            add("말투 AUC", auc(reg.label.iloc[rte], sr))
            d, q = rates(reg.label.iloc[rte], sr); add("말투 방어율", d); add("말투 통과율", q)
            kt = kg.iloc[kte]
            sk = p(kt.text)
            add("난독화 AUC", auc(kt.y, sk))
            cm = (kt.technique == "chosung").values
            add("난독화 초성 AUC", auc(kt.y[cm], sk[cm]))
            d, q = rates(kt.y, sk); add("난독화 방어율", d); add("난독화 통과율", q)
        rows.append({"후보": name, **{k: float(np.mean(v)) for k, v in acc.items()},
                     "챌린지 AUC 범위": f"{min(acc['챌린지 AUC']):.3f}~{max(acc['챌린지 AUC']):.3f}"})
    df = save(pd.DataFrame(rows), "exp5_final_candidates")
    pd.set_option("display.width", 250)
    print(df.round(3).T.to_string())
    return df


if __name__ == "__main__":
    main()
