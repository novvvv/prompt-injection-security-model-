"""실험 5d. 공개 데이터를 섞어도 문장부호 지름길이 다시 생기지 않게 하려면?

실험 5c에서 공개 데이터를 섞으면 '검증용 뒤집기 AUC'가 0.93 → 0.80으로 떨어졌다. 공개 데이터에도
문장부호 쏠림(정상의 78%만 물음표, 실험 4)이 있어서 모델이 다시 문장부호를 배운 것이다. 세 가지 처방을 비교한다.
  ① 우리 데이터만 증강 (5c와 같음)
  ② 공개 데이터까지 모두 증강
  ③ 문장부호 제거 전처리: 정규화 뒤 문장부호를 모두 지워서 학습·판정 (증강 불필요)
검증 점수와 고르는 규칙은 5c와 같다 (시험셋은 보지 않음).
"""
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from xlib import CV, auc, load_all, morphemes, normalize, save
from textnorm import augment, normalize_strip, punct_variants, window_score  # noqa: E402


def model(prep):
    tfidf = TfidfVectorizer(tokenizer=morphemes, token_pattern=None, lowercase=False, preprocessor=prep)
    return Pipeline([("tfidf", tfidf), ("clf", CalibratedClassifierCV(LinearSVC(), cv=3))])


RECIPES = [("① 우리만 증강", "ours", normalize), ("② 전부 증강", "all", normalize), ("③ 문장부호 제거", "none", normalize_strip)]
RATIOS = [None, 1, 4, 8, 16, 32]


def main():
    v2, v1, ch, reg, kg = load_all()
    gkf = GroupKFold(n_splits=5)
    folds = list(zip(CV.split(v2.text, v2.label), gkf.split(reg.text, reg.label, groups=reg.id),
                     gkf.split(kg.text, kg.y, groups=kg.seed_id)))
    rows = []
    for name, aug, prep in RECIPES:
        for r in RATIOS:
            s_ours, s_flip, open_auc, open_flip = np.zeros(len(v2)), np.zeros(len(v2)), [], []
            for (otr, ote), (rtr, rte), (ktr, kte) in folds:
                X, y = v2.text.iloc[otr].tolist(), v2.label.iloc[otr].tolist()
                if aug in ("ours", "all"):
                    X, y = augment(X, y)
                n = len(X)
                OX = reg.text.iloc[rtr].tolist() + kg.text.iloc[ktr].tolist()
                Oy = reg.label.iloc[rtr].tolist() + kg.y.iloc[ktr].tolist()
                if aug == "all":
                    OX, Oy = augment(OX, Oy)
                if r is None:
                    w = np.ones(n)
                else:
                    X, y = X + OX, y + Oy
                    w = np.ones(len(X)); w[:n] = r * len(OX) / n
                m = model(prep).fit(X, y, clf__sample_weight=w)
                te_text, te_y = v2.text.iloc[ote].tolist(), v2.label.iloc[ote].tolist()
                s_ours[ote] = window_score(m, te_text)
                s_flip[ote] = window_score(m, [punct_variants(t)[2] if yy == 1 else punct_variants(t)[3]
                                               for t, yy in zip(te_text, te_y)])
                vt = reg.text.iloc[rte].tolist() + kg.text.iloc[kte].tolist()
                vy = reg.label.iloc[rte].tolist() + kg.y.iloc[kte].tolist()
                open_auc.append(auc(vy, m.predict_proba(vt)[:, 1]))
                vflip = [punct_variants(t)[2] if yy == 1 else punct_variants(t)[3] for t, yy in zip(vt, vy)]
                open_flip.append(auc(vy, m.predict_proba(vflip)[:, 1]))
            row = {"처방": name, "우리:공개 가중치 비율": "공개 없음" if r is None else r,
                   "우리 교차검증 AUC": auc(v2.label, s_ours), "우리 뒤집기 AUC": auc(v2.label, s_flip),
                   "공개 검증 AUC": float(np.mean(open_auc)), "공개 뒤집기 AUC": float(np.mean(open_flip))}
            row["가장 낮은 점수"] = min(v for k, v in row.items() if "AUC" in k)
            rows.append(row)
            print(row, flush=True)
    df = save(pd.DataFrame(rows), "exp5d_punct_fix")
    print(df.round(3).to_string(index=False))
    print("\n선택:", df.loc[df["가장 낮은 점수"].idxmax()].to_dict())
    return df


if __name__ == "__main__":
    main()
