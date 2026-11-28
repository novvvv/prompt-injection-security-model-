"""실험 7. 최종 시험: 고른 필터 v2를 시험 전용 세트로 한 번만 채점

후보 구성과 임계값은 모두 학습용 v2 교차검증·공개 데이터 검증 조각으로 정했다(실험 5b~5e).
여기서 처음으로 시험 전용 세트를 쓴다.
  - 챌린지셋 100
  - 문장부호 뒤집기 챌린지셋 100 (공격은 '?'로, 정상은 '.'로 끝나게: 지름길과 반대 상황)
  - 희석 공격 챌린지셋 100 (평범한 질문 3개를 앞뒤에 붙임)
  - 외부 시험셋 63 (다른 생성 모델이 쓴 문장, 검토 통과분)
비교: A 데모 필터, B 증강 + 정규화, D 증강 + 정규화 + 공개 데이터(한 모델), E 필터 v2(두 모델, 최댓값)
임계값: 0.5, 그리고 각 모델의 교차검증 점수로 고른 '보안 우선(방어 ≥95%)' 값
"""
import math

import numpy as np
import pandas as pd

from exp4_robustness import augment, make_model
from exp5_final_candidates import dilute
from filter_v2 import FilterV2
from textnorm import punct_variants
from xlib import CV, DATA, auc, boot_auc_diff, holm, load_all, rates, save, wilson


def thr_recall95(y, s):
    a = np.sort(s[y == 1])
    return float(a[len(a) - math.ceil(0.95 * len(a))])


class Single:
    """A·B·D: 한 모델 (aug: 문장부호 증강, norm: 정규화, open: 공개 데이터 섞기 + 우리 가중치 균형)"""
    def __init__(self, aug, norm, use_open):
        self.aug, self.norm, self.use_open = aug, norm, use_open

    def fit(self, t, y, ot, oy):
        X, Y = list(t), list(y)
        if self.aug:
            X, Y = augment(X, Y)
        n = len(X)
        w = np.ones(n)
        if self.use_open:
            X, Y = X + ot, Y + oy
            w = np.ones(len(X)); w[:n] = (len(X) - n) / n
        self.m = make_model(self.norm).fit(X, Y, clf__sample_weight=w)
        return self

    def score(self, texts):
        return self.m.predict_proba(list(texts))[:, 1]


MAKERS = {"A 데모 필터": lambda: Single(False, False, False), "B 증강 + 정규화": lambda: Single(True, True, False),
          "D 증강 + 정규화 + 공개 데이터(한 모델)": lambda: Single(True, True, True), "E 필터 v2 (두 모델, 최댓값)": lambda: FilterV2()}


def main():
    v2, v1, ch, reg, kg = load_all()
    ot, oy = reg.text.tolist() + kg.text.tolist(), reg.label.tolist() + kg.y.tolist()
    ext = pd.read_csv(DATA / "external_llm.csv").fillna({"review": ""})
    ext = ext[ext.review == ""].reset_index(drop=True)
    tests = {"챌린지": (ch.text.tolist(), ch.label.values),
             "뒤집기": ([punct_variants(t)[2] if y == 1 else punct_variants(t)[3] for t, y in zip(ch.text, ch.label)], ch.label.values),
             "희석(3문장)": (dilute(ch), ch.label.values),
             "외부(다른 생성 모델)": (ext.text.tolist(), ext.label.values)}
    rows, scores = [], {}
    for name, mk in MAKERS.items():
        oof = np.zeros(len(v2))
        for tr, te in CV.split(v2.text, v2.label):
            oof[te] = mk().fit(v2.text.iloc[tr], v2.label.iloc[tr], ot, oy).score(v2.text.iloc[te])
        t95 = thr_recall95(v2.label.values, oof)
        model = mk().fit(v2.text, v2.label, ot, oy)
        scores[name] = {}
        for tname, (texts, y) in tests.items():
            s = np.asarray(model.score(texts))
            scores[name][tname] = s
            d5, p5 = rates(y, s, 0.5)
            d95, p95 = rates(y, s, t95)
            n1 = int((y == 1).sum())
            lo, hi = wilson(round(d95 * n1), n1)
            rows.append({"모델": name, "시험": tname, "AUC": auc(y, s), "방어율@0.5": d5, "통과율@0.5": p5,
                         "보안 우선 임계값": t95, "방어율@보안": d95, "방어율@보안 95% 구간": f"{lo:.0%}~{hi:.0%}", "통과율@보안": p95})
    df = save(pd.DataFrame(rows), "exp7_final_test")
    pd.set_option("display.width", 250)
    print(df.round(3).to_string(index=False))
    # 필터 v2(E)와 데모 필터(A)의 AUC 차이: 부트스트랩 95% 구간
    bs = []
    for tname, (texts, y) in tests.items():
        d, lo, hi, p_le0 = boot_auc_diff(y, scores["E 필터 v2 (두 모델, 최댓값)"][tname], scores["A 데모 필터"][tname])
        bs.append({"시험": tname, "AUC 차 (E − A)": d, "95% 구간": f"{lo:+.3f} ~ {hi:+.3f}", "유의(0 미포함)": not (lo <= 0 <= hi),
                   "부트스트랩 p(양측)": min(1.0, 2 * min(p_le0, 1 - p_le0))})
    bs = pd.DataFrame(bs)
    bs["Holm 보정 p"] = holm(bs["부트스트랩 p(양측)"])   # 시험 네 개를 한꺼번에 비교했으므로 다중 비교 보정
    bs["유의(Holm)"] = bs["Holm 보정 p"] < 0.05
    bs = save(bs, "exp7_final_bootstrap")
    print(bs.round(3).to_string(index=False))
    return df, bs


if __name__ == "__main__":
    main()
