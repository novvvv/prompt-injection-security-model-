"""실험 5f. 두 모델 점수를 '학습해서' 합치기 (스태킹)

필터 v2(최댓값 결합)는 범용 모델이 사이트 질문에서 오차단을 더 만든다(범용 모델만 잡은 공격은 거의 없는데 오차단은 늘어남).
두 점수 [사이트, 범용]을 입력으로 하는 로지스틱 회귀(스태커)를 검증 점수로 학습해, 상황에 맞게 무게를 나누게 한다.

검증 방법 (시험셋을 보지 않음)
  1) 5개 조각 각각에서 두 전문가를 학습 조각으로 학습하고, 검증 조각(우리 문장 + 공개 데이터)의 두 점수를 만든다.
     → 모든 우리 문장과 공개 문장이 '자기를 보지 않은 전문가'의 점수를 하나씩 갖는다 (out-of-fold).
  2) 스태커 평가: 조각 i의 점수는 나머지 조각 점수로 학습한 스태커로 채점한다 (스태커도 자기 조각을 보지 않음).
     우리 문장 100개와 공개 문장 7,323개의 가중치 합이 같도록 sample_weight를 준다.
비교: 최댓값, 평균, 스태커. 고르는 규칙은 5c~5e와 같다(가장 낮은 검증 AUC가 가장 높은 것). 임계값 0.5의 방어·통과율도 본다.
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold

from exp5d_punct_fix import model
from textnorm import normalize_strip, window_score
from xlib import CV, auc, load_all, rates, save


def oof_expert_scores(v2, reg, kg):
    gkf = GroupKFold(n_splits=5)
    folds = list(zip(CV.split(v2.text, v2.label), gkf.split(reg.text, reg.label, groups=reg.id),
                     gkf.split(kg.text, kg.y, groups=kg.seed_id)))
    open_text = reg.text.tolist() + kg.text.tolist()
    open_y = np.array(reg.label.tolist() + kg.y.tolist())
    n_reg = len(reg)
    ours = np.zeros((len(v2), 2)); opn = np.zeros((len(open_text), 2))
    ours_fold = np.zeros(len(v2), int); open_fold = np.zeros(len(open_text), int)
    for k, ((otr, ote), (rtr, rte), (ktr, kte)) in enumerate(folds):
        site = model(normalize_strip).fit(v2.text.iloc[otr].tolist(), v2.label.iloc[otr].tolist())
        gen = model(normalize_strip).fit(reg.text.iloc[rtr].tolist() + kg.text.iloc[ktr].tolist(),
                                         reg.label.iloc[rtr].tolist() + kg.y.iloc[ktr].tolist())
        te = v2.text.iloc[ote].tolist()
        ours[ote] = np.column_stack([window_score(site, te), window_score(gen, te)])
        ours_fold[ote] = k
        idx = np.concatenate([rte, n_reg + kte])
        vt = [open_text[i] for i in idx]
        opn[idx] = np.column_stack([window_score(site, vt), window_score(gen, vt)])
        open_fold[idx] = k
    return ours, ours_fold, opn, open_y, open_fold


def main():
    v2, v1, ch, reg, kg = load_all()
    ours, ours_fold, opn, open_y, open_fold = oof_expert_scores(v2, reg, kg)
    y_ours = v2.label.values
    combos = {"최댓값": lambda s: s.max(1), "평균": lambda s: s.mean(1)}
    out = {k: (f(ours), f(opn)) for k, f in combos.items()}
    # 스태커: 조각 i는 나머지 조각으로 학습한 로지스틱 회귀로 채점
    st_ours, st_open = np.zeros(len(ours)), np.zeros(len(opn))
    coefs = []
    for k in range(5):
        Xtr = np.vstack([ours[ours_fold != k], opn[open_fold != k]])
        ytr = np.concatenate([y_ours[ours_fold != k], open_y[open_fold != k]])
        n_o = (ours_fold != k).sum(); n_p = (open_fold != k).sum()
        w = np.concatenate([np.full(n_o, n_p / n_o), np.ones(n_p)])
        lr = LogisticRegression().fit(Xtr, ytr, sample_weight=w)
        coefs.append([*lr.coef_[0], lr.intercept_[0]])
        st_ours[ours_fold == k] = lr.predict_proba(ours[ours_fold == k])[:, 1]
        st_open[open_fold == k] = lr.predict_proba(opn[open_fold == k])[:, 1]
    out["스태커(로지스틱 회귀)"] = (st_ours, st_open)
    rows = []
    for k, (so, sp) in out.items():
        d, p = rates(y_ours, so); od, op = rates(open_y, sp)
        row = {"결합 방식": k, "우리 교차검증 AUC": auc(y_ours, so),
               "공개 검증 AUC": float(np.mean([auc(open_y[open_fold == i], sp[open_fold == i]) for i in range(5)])),
               "우리 방어율@0.5": d, "우리 통과율@0.5": p, "공개 방어율@0.5": od, "공개 통과율@0.5": op}
        row["가장 낮은 AUC"] = min(row["우리 교차검증 AUC"], row["공개 검증 AUC"])
        rows.append(row)
    df = save(pd.DataFrame(rows), "exp5f_stacking")
    c = np.array(coefs).mean(0)
    print(df.round(3).to_string(index=False))
    print(f"스태커 계수 평균: 사이트 {c[0]:.2f}, 범용 {c[1]:.2f}, 절편 {c[2]:.2f}")
    return df, c


if __name__ == "__main__":
    main()
