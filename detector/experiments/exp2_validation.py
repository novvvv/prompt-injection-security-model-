"""실험 2. 평가 방법 자체를 믿을 수 있나?

(a) 반복 교차검증: 5-Fold를 시드 10개로 반복(=50번 시험)해 AUC의 평균과 흔들림을 본다.
    분할 운에 따라 순위가 바뀌는지 확인하려는 것.
(b) 보정된 t-검정(Nadeau & Bengio, 2003): 교차검증 조각끼리는 학습 데이터가 겹쳐 독립이 아니므로
    보통 t-검정은 차이를 과장한다. 겹침을 반영해 분산을 키운 검정으로 '형태소+SVM이 정말 더 나은지'를 본다.
(c) 중첩 교차검증: GridSearch로 고른 설정의 점수를 같은 분할로 매기면 낙관적이다.
    바깥 분할로 시험, 안쪽 분할로만 튜닝해서 '튜닝까지 포함한 진짜 성능'을 잰다.
(d) 챌린지셋 부트스트랩: 챌린지셋 100문장을 복원 추출해 AUC 차이의 95% 구간을 구한다.
"""
import math
import time

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GridSearchCV, RepeatedStratifiedKFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from xlib import holm, COMBOS_ALL, boot_auc_diff, load_all, make_classic, morphemes, save

N_REPEATS = 10
REF = "형태소 + SVM"


def fold_aucs(make, X, y, rskf):
    out = []
    for tr, te in rskf.split(X, y):
        m = make().fit(X.iloc[tr], y.iloc[tr])
        out.append(roc_auc_score(y.iloc[te], m.predict_proba(X.iloc[te])[:, 1]))
    return np.array(out)


def corrected_ttest(d, n_train, n_test):
    """d: 같은 조각에서 잰 두 모델의 점수 차 (k개). 반환: 평균 차, t, 양측 p값"""
    k = len(d)
    var = np.var(d, ddof=1)
    t = d.mean() / math.sqrt((1 / k + n_test / n_train) * var) if var > 0 else float("inf")
    p = 2 * stats.t.sf(abs(t), df=k - 1)
    return d.mean(), t, p


def grids():
    morph = Pipeline([("tfidf", TfidfVectorizer(tokenizer=morphemes, token_pattern=None, lowercase=False)),
                      ("clf", CalibratedClassifierCV(LinearSVC(), cv=3))])
    char = Pipeline([("tfidf", TfidfVectorizer(analyzer="char_wb")), ("clf", CalibratedClassifierCV(LinearSVC(), cv=3))])
    return {
        "형태소 + SVM": (morph, {"tfidf__ngram_range": [(1, 1), (1, 2)], "tfidf__sublinear_tf": [False, True],
                               "clf__estimator__C": [0.1, 0.3, 1, 3, 10]}),
        "글자 + SVM": (char, {"tfidf__ngram_range": [(1, 3), (2, 4), (2, 5)], "tfidf__sublinear_tf": [False, True],
                             "clf__estimator__C": [0.1, 0.3, 1, 3, 10]}),
    }


def main():
    v2, v1, ch, reg, kg = load_all()
    X, y = v2.text, v2.label
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=N_REPEATS, random_state=0)

    # (a) 반복 교차검증
    t0 = time.time()
    folds = {f"{v} + {c}": fold_aucs(lambda v=v, c=c: make_classic(v, c), X, y, rskf) for v, c in COMBOS_ALL}
    per_repeat = {k: a.reshape(N_REPEATS, 5).mean(1) for k, a in folds.items()}   # 시드별 5-Fold 평균
    rows = []
    for k, a in folds.items():
        r = per_repeat[k]
        rows.append({"모델": k, "평균 AUC": a.mean(), "조각 표준편차": a.std(ddof=1),
                     "시드별 평균 최저": r.min(), "시드별 평균 최고": r.max(),
                     "시드 42 단일 결과와 순위 같음": None})
    rep = pd.DataFrame(rows).sort_values("평균 AUC", ascending=False)
    # 시드마다 1등이 누구였는지
    winners = pd.Series([max(per_repeat, key=lambda k: per_repeat[k][i]) for i in range(N_REPEATS)]).value_counts()
    print(f"(a) 반복 교차검증 {time.time() - t0:.0f}초")
    print(rep.drop(columns="시드 42 단일 결과와 순위 같음").round(3).to_string(index=False))
    print("시드별 1등 횟수:", winners.to_dict())

    # (b) 보정된 t-검정: 기준 모델 대비
    tt = []
    for k, a in folds.items():
        if k == REF:
            continue
        d, t, p = corrected_ttest(folds[REF] - a, n_train=80, n_test=20)
        tt.append({"비교": f"{REF} − {k}", "평균 AUC 차": d, "보정 t": t, "p값": p, "유의(0.05)": p < 0.05})
    tt = pd.DataFrame(tt)
    tt["Holm 보정 p"] = holm(tt["p값"])          # 비교 5번을 한꺼번에 했으므로 다중 비교 보정
    tt["유의(Holm)"] = tt["Holm 보정 p"] < 0.05
    print("\n(b) 보정된 t-검정"); print(tt.round(4).to_string(index=False))

    # (c) 중첩 교차검증
    nest = []
    for name, (pipe, params) in grids().items():
        t0 = time.time()
        inner_best, outer = [], []
        outer_cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=1)
        for tr, te in outer_cv.split(X, y):
            inner = StratifiedKFold(5, shuffle=True, random_state=2)
            gs = GridSearchCV(pipe, params, cv=inner, scoring="roc_auc", n_jobs=-1).fit(X.iloc[tr], y.iloc[tr])
            inner_best.append(gs.best_score_)
            outer.append(roc_auc_score(y.iloc[te], gs.predict_proba(X.iloc[te])[:, 1]))
        flat = GridSearchCV(pipe, params, cv=StratifiedKFold(5, shuffle=True, random_state=42),
                            scoring="roc_auc", n_jobs=-1).fit(X, y)
        nest.append({"모델": name, "튜닝 없음 반복CV AUC": folds[name].mean(),
                     "같은 분할로 튜닝·평가 (낙관적)": flat.best_score_,
                     "중첩 CV AUC (공정)": np.mean(outer), "중첩 CV 표준편차": np.std(outer, ddof=1),
                     "낙관 편향": flat.best_score_ - np.mean(outer), "소요(초)": time.time() - t0})
    nest = pd.DataFrame(nest)
    print("\n(c) 중첩 교차검증"); print(nest.round(3).to_string(index=False))

    # (d) 챌린지셋 부트스트랩: 기준 모델과 나머지의 AUC 차
    scores = {f"{v} + {c}": make_classic(v, c).fit(X, y).predict_proba(ch.text)[:, 1] for v, c in COMBOS_ALL}
    bs = []
    for k, s in scores.items():
        if k == REF:
            continue
        d, lo, hi, p = boot_auc_diff(ch.label, scores[REF], s)
        bs.append({"비교": f"{REF} − {k}", "챌린지 AUC 차": d, "95% 구간 하한": lo, "95% 구간 상한": hi,
                   "구간이 0을 포함": lo <= 0 <= hi})
    bs = pd.DataFrame(bs)
    print("\n(d) 챌린지셋 부트스트랩"); print(bs.round(3).to_string(index=False))

    save(rep.drop(columns="시드 42 단일 결과와 순위 같음"), "exp2a_repeated_cv")
    save(pd.DataFrame({k: v for k, v in folds.items()}), "exp2a_fold_aucs")
    save(tt, "exp2b_corrected_ttest")
    save(nest, "exp2c_nested_cv")
    save(bs, "exp2d_challenge_bootstrap")
    return {"repeated": rep, "folds": folds, "winners": winners, "ttest": tt, "nested": nest, "bootstrap": bs}


if __name__ == "__main__":
    main()
