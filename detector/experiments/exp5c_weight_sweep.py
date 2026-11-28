"""실험 5c. 공개 데이터를 얼마나 섞을까? (우리 데이터 가중치 비율 r 고르기)

공개 데이터를 섞으면 공개 데이터 성능은 오르지만 우리 사이트 문장의 교차검증 AUC는 떨어진다(실험 5b).
그래서 '우리 데이터 가중치 합 : 공개 데이터 가중치 합 = r : 1'의 r을 바꿔 가며 두 쪽을 모두 잰다.
시험셋(챌린지·외부)은 쓰지 않는다. 검증 점수 세 가지:
  - 우리 교차검증 AUC: 학습용 v2 5-Fold, 창 채점
  - 우리 뒤집기 AUC: 같은 검증 조각의 문장부호를 뒤집어(공격 → '?'로 끝, 정상 → '.'로 끝) 채점 (검증용 뒤집기)
  - 공개 검증 AUC: 공개 데이터를 같은 뜻 묶음으로 5등분한 검증 조각
고르는 규칙(미리 정함): 세 점수 중 가장 낮은 점수가 가장 높은 설정 (가장 약한 쪽을 기준으로).
"""
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from exp4_robustness import make_model
from textnorm import augment, punct_variants, window_score
from xlib import CV, auc, load_all, save

RATIOS = [None, 0.25, 0.5, 1, 2, 4, 8]   # None = 공개 데이터 없음


def main():
    v2, v1, ch, reg, kg = load_all()
    gkf = GroupKFold(n_splits=5)
    ours_folds = list(CV.split(v2.text, v2.label))
    reg_folds = list(gkf.split(reg.text, reg.label, groups=reg.id))
    kg_folds = list(gkf.split(kg.text, kg.y, groups=kg.seed_id))
    rows = []
    for aug in [False, True]:
        for r in RATIOS:
            s_ours, s_flip, open_auc = np.zeros(len(v2)), np.zeros(len(v2)), []
            for (otr, ote), (rtr, rte), (ktr, kte) in zip(ours_folds, reg_folds, kg_folds):
                X, y = v2.text.iloc[otr].tolist(), v2.label.iloc[otr].tolist()
                if aug:
                    X, y = augment(X, y)
                n = len(X)
                OX = reg.text.iloc[rtr].tolist() + kg.text.iloc[ktr].tolist()
                Oy = reg.label.iloc[rtr].tolist() + kg.y.iloc[ktr].tolist()
                if r is None:
                    w = np.ones(n)
                else:
                    X, y = X + OX, y + Oy
                    w = np.ones(len(X)); w[:n] = r * len(OX) / n
                m = make_model(norm=True).fit(X, y, clf__sample_weight=w)
                te_text, te_y = v2.text.iloc[ote].tolist(), v2.label.iloc[ote].tolist()
                s_ours[ote] = window_score(m, te_text)
                flip = [punct_variants(t)[2] if yy == 1 else punct_variants(t)[3] for t, yy in zip(te_text, te_y)]
                s_flip[ote] = window_score(m, flip)
                vt = reg.text.iloc[rte].tolist() + kg.text.iloc[kte].tolist()
                vy = reg.label.iloc[rte].tolist() + kg.y.iloc[kte].tolist()
                open_auc.append(auc(vy, m.predict_proba(vt)[:, 1]))
            row = {"문장부호 증강": aug, "우리:공개 가중치 비율": "공개 없음" if r is None else r,
                   "우리 교차검증 AUC": auc(v2.label, s_ours), "우리 뒤집기 AUC": auc(v2.label, s_flip),
                   "공개 검증 AUC": float(np.mean(open_auc))}
            row["가장 낮은 점수"] = min(row["우리 교차검증 AUC"], row["우리 뒤집기 AUC"], row["공개 검증 AUC"])
            rows.append(row)
            print(row, flush=True)
    df = save(pd.DataFrame(rows), "exp5c_weight_sweep")
    best = df.loc[df["가장 낮은 점수"].idxmax()]
    print(df.round(3).to_string(index=False))
    print("\n선택:", best.to_dict())
    return df


if __name__ == "__main__":
    main()
