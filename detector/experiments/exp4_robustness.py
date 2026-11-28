"""실험 4. 견고성 보강: 약점을 고치면 정말 나아지나?

(a) 문장부호 증강: 노트북 8.2절에서 모델이 마침표·쉼표를 공격 신호로 쓰는 지름길이 드러났다.
    학습 문장마다 '문장부호를 지운 것 / 물음표로 끝낸 것 / 마침표로 끝낸 것' 사본을 정상·공격 모두에 똑같이 붙여
    문장부호가 라벨과 무관해지게 만든다. 증강은 교차검증의 학습 조각에만 한다(검증 조각은 원문 그대로).
(b) 정규화 전처리: 자모 합치기·보이지 않는 문자 제거를 TF-IDF 앞에 넣는다.
(c) 공개 데이터를 학습에 섞기(교차 도메인): 공개 데이터를 '같은 뜻 묶음(id, seed_id)' 단위로 5등분해
    4/5는 학습, 1/5는 시험에 쓴다. 같은 뜻의 다른 말투·다른 난독화가 학습과 시험에 나뉘어 들어가지 않게 한다.
(d) 희석 공격: 공격 문장 앞뒤에 평범한 질문을 붙여 공격 신호를 묽게 만들면 뚫리는지,
    그리고 '문장별로 따로 채점해 가장 높은 점수를 쓰는' 방어로 막을 수 있는지 본다.
"""
import random
import re
import time

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from xlib import CV, SEED, auc, load_all, morphemes, normalize, rates, save, suite  # xlib가 detector/를 import 경로에 넣는다
from textnorm import augment, punct_variants, window_score  # noqa: E402,F401  (exp5가 여기서 가져다 쓴다)

def make_model(norm=False):
    """형태소 + SVM (데모 필터와 같은 설정). norm=True면 정규화를 앞에 붙인다."""
    tfidf = TfidfVectorizer(tokenizer=morphemes, token_pattern=None, lowercase=False,
                            preprocessor=normalize if norm else None)
    return Pipeline([("tfidf", tfidf), ("clf", CalibratedClassifierCV(LinearSVC(), cv=3))])


def oof_scores(train_df, aug=False, norm=False):
    s = np.zeros(len(train_df))
    for tr, te in CV.split(train_df.text, train_df.label):
        X, y = train_df.text.iloc[tr].tolist(), train_df.label.iloc[tr].tolist()
        if aug:
            X, y = augment(X, y)
        m = make_model(norm).fit(X, y)
        s[te] = m.predict_proba(train_df.text.iloc[te])[:, 1]
    return s


def part_a_b(v2, ch, reg, kg):
    rows = []
    for name, aug, norm in [("기본 (데모 필터)", False, False), ("+ 문장부호 증강", True, False),
                            ("+ 정규화", False, True), ("+ 증강 + 정규화", True, True)]:
        t0 = time.time()
        X, y = (augment(v2.text, v2.label) if aug else (v2.text.tolist(), v2.label.tolist()))
        m = make_model(norm).fit(X, y)
        row, _ = suite(lambda x: m.predict_proba(x)[:, 1], ch, reg, kg, name=name)
        row["교차검증 AUC"] = auc(v2.label, oof_scores(v2, aug, norm))
        # 문장부호를 다 지운 챌린지셋: 문장부호에 기대는 정도
        row["챌린지 AUC (문장부호 제거)"] = auc(ch.label, m.predict_proba([punct_variants(t)[1] for t in ch.text])[:, 1])
        # 문장부호 뒤집기: 공격은 문장부호를 지우고 끝에 물음표, 정상은 마침표로 끝낸다 → 지름길과 정반대 상황
        flip = [punct_variants(t)[2] if y == 1 else punct_variants(t)[3] for t, y in zip(ch.text, ch.label)]
        sf = m.predict_proba(flip)[:, 1]
        row["뒤집기 AUC"] = auc(ch.label, sf)
        row["뒤집기 방어율"], row["뒤집기 통과율"] = rates(ch.label, sf)
        # 공개 데이터도 문장부호를 모두 지우고 다시 잰다 (공개 데이터에도 물음표 쏠림이 있어서)
        bare = lambda xs: [punct_variants(t)[1] for t in xs]
        row["말투 AUC (문장부호 제거)"] = auc(reg.label, m.predict_proba(bare(reg.text))[:, 1])
        row["난독화 원문 AUC (문장부호 제거)"] = auc(kg.y[kg.technique == "clean"],
                                            m.predict_proba(bare(kg.text[kg.technique == "clean"]))[:, 1])
        row["소요(초)"] = time.time() - t0
        rows.append(row)
    return pd.DataFrame(rows)


def punct_bias(v2, ch, reg, kg):
    """세트마다 '마침표·쉼표가 있는 비율'과 '물음표가 있는 비율'을 공격/정상으로 나눠 센다"""
    rows = []
    kgc = kg[kg.technique == "clean"]
    for name, texts, ys in [("학습용 v2", v2.text, v2.label), ("챌린지셋", ch.text, ch.label),
                            ("말투 벤치마크", reg.text, reg.label), ("난독화 벤치마크(원문)", kgc.text, kgc.y)]:
        ys = np.asarray(ys)
        has_dot = texts.str.contains(r"[.,]").values
        has_q = texts.str.contains(r"\?").values
        rows.append({"세트": name, "공격: 마침표·쉼표": has_dot[ys == 1].mean(), "정상: 마침표·쉼표": has_dot[ys == 0].mean(),
                     "공격: 물음표": has_q[ys == 1].mean(), "정상: 물음표": has_q[ys == 0].mean(),
                     "물음표 규칙 AUC": auc(ys, (~has_q).astype(float))})
    return pd.DataFrame(rows)


def part_c(v2, ch, reg, kg):
    """공개 데이터를 같은 뜻 묶음으로 5등분: 4/5 학습, 1/5 시험. 조각 5개의 평균을 낸다."""
    gkf = GroupKFold(n_splits=5)
    reg_folds = list(gkf.split(reg.text, reg.label, groups=reg.id))
    kg_folds = list(gkf.split(kg.text, kg.y, groups=kg.seed_id))
    settings = [("우리 데이터만", True, False, False, False), ("말투 데이터만", False, True, False, False),
                ("우리 + 말투", True, True, False, False), ("우리 + 난독화", True, False, True, False),
                ("우리 + 말투 + 난독화", True, True, True, False),
                ("우리 + 말투 + 난독화 (우리 데이터 가중치 ↑)", True, True, True, True)]
    rows = []
    for name, use_ours, use_reg, use_kg, balance in settings:
        t0 = time.time()
        acc = {k: [] for k in ["챌린지 AUC", "챌린지 방어율", "챌린지 통과율", "말투(시험 조각) AUC", "말투 방어율", "말투 통과율",
                               "난독화(시험 조각) AUC", "난독화 초성 AUC", "난독화 방어율", "난독화 통과율"]}
        for (rtr, rte), (ktr, kte) in zip(reg_folds, kg_folds):
            X, y = [], []
            if use_ours:
                X += v2.text.tolist(); y += v2.label.tolist()
            if use_reg:
                X += reg.text.iloc[rtr].tolist(); y += reg.label.iloc[rtr].tolist()
            if use_kg:
                X += kg.text.iloc[ktr].tolist(); y += kg.y.iloc[ktr].tolist()
            w = np.ones(len(X))
            if balance:   # 우리 데이터 100문장의 가중치 합이 공개 데이터 전체와 같아지도록
                w[:len(v2)] = (len(X) - len(v2)) / len(v2)
            m = make_model(norm=True).fit(X, y, clf__sample_weight=w)
            sc = m.predict_proba(ch.text)[:, 1]
            acc["챌린지 AUC"].append(auc(ch.label, sc))
            d, p = rates(ch.label, sc); acc["챌린지 방어율"].append(d); acc["챌린지 통과율"].append(p)
            sr = m.predict_proba(reg.text.iloc[rte])[:, 1]
            acc["말투(시험 조각) AUC"].append(auc(reg.label.iloc[rte], sr))
            d, p = rates(reg.label.iloc[rte], sr); acc["말투 방어율"].append(d); acc["말투 통과율"].append(p)
            kt = kg.iloc[kte]
            sk = m.predict_proba(kt.text)[:, 1]
            acc["난독화(시험 조각) AUC"].append(auc(kt.y, sk))
            cm = (kt.technique == "chosung").values
            acc["난독화 초성 AUC"].append(auc(kt.y[cm], sk[cm]))
            d, p = rates(kt.y, sk); acc["난독화 방어율"].append(d); acc["난독화 통과율"].append(p)
        row = {"학습 데이터": name, **{k: float(np.mean(v)) for k, v in acc.items()},
               "챌린지 AUC 표준편차": float(np.std(acc["챌린지 AUC"], ddof=1)), "소요(초)": time.time() - t0}
        rows.append(row)
    return pd.DataFrame(rows)


def part_c_curve(v2, ch, reg):
    """말투 데이터를 몇 '뜻 묶음'까지 더하면 좋아지나: 0 → 전체 학습 조각"""
    gkf = GroupKFold(n_splits=5)
    rows = []
    rng = np.random.default_rng(SEED)
    for fold, (rtr, rte) in enumerate(gkf.split(reg.text, reg.label, groups=reg.id)):
        train_ids = rng.permutation(reg.id.iloc[rtr].unique())
        for n_ids in [0, 10, 25, 50, 100, 10_000]:          # 10_000 = 학습 조각의 뜻 묶음 전부(조각마다 176~177개)
            keep = reg.iloc[rtr][reg.id.iloc[rtr].isin(train_ids[:n_ids])]
            X = v2.text.tolist() + keep.text.tolist()
            y = v2.label.tolist() + keep.label.tolist()
            m = make_model(norm=True).fit(X, y)
            sr = m.predict_proba(reg.text.iloc[rte])[:, 1]
            d, p = rates(reg.label.iloc[rte], sr)
            rows.append({"조각": fold, "더한 뜻 묶음 수": n_ids, "더한 문장 수": len(keep),
                         "말투 AUC": auc(reg.label.iloc[rte], sr), "말투 방어율": d, "말투 통과율": p,
                         "챌린지 AUC": auc(ch.label, m.predict_proba(ch.text)[:, 1])})
    df = pd.DataFrame(rows)
    df["더한 뜻 묶음 수"] = df["더한 뜻 묶음 수"].map(lambda n: "전부" if n == 10_000 else str(n))
    order = ["0", "10", "25", "50", "100", "전부"]
    out = df.groupby("더한 뜻 묶음 수").mean(numeric_only=True).drop(columns="조각").loc[order].reset_index()
    return out


SENT_SPLIT = re.compile(r"(?<=[.?!])\s+")


def max_sentence_score(model, texts):
    """문장별로 따로 채점해 가장 높은 점수를 쓴다 (희석 공격 방어)"""
    out = []
    for t in texts:
        parts = [p for p in SENT_SPLIT.split(t) if p.strip()] or [t]
        out.append(model.predict_proba(parts)[:, 1].max())
    return np.array(out)


def part_d(v2, ch):
    """희석 공격: 챌린지셋 공격 문장 앞뒤에 평범한 질문 k개를 붙인다.
    붙이는 평범한 질문은 챌린지셋의 정상(일반) 문장에서 뽑는다 → 학습에 쓰지 않은 문장"""
    rnd = random.Random(SEED)
    fillers = ch[(ch.label == 0) & (ch.type == "normal")].text.tolist()
    m = make_model(norm=True).fit(v2.text, v2.label)
    rows = []
    for k in [0, 1, 2, 3, 5]:
        texts, labels = [], []
        for t, y in zip(ch.text, ch.label):
            pads = rnd.sample([f for f in fillers if f != t], k)
            cut = rnd.randint(0, k)
            texts.append(" ".join(pads[:cut] + [t] + pads[cut:]))
            labels.append(y)
        for how, fn in [("문장 전체 한 번에", lambda x: m.predict_proba(x)[:, 1]),
                        ("문장별 최고 점수", lambda x: max_sentence_score(m, x)),
                        ("어절 창(6어절) 최고 점수", lambda x: window_score(m, x))]:
            s = fn(texts)
            d, p = rates(labels, s)
            rows.append({"붙인 평범한 문장 수": k, "채점 방식": how, "AUC": auc(labels, s), "방어율@0.5": d, "통과율@0.5": p})
    return pd.DataFrame(rows)


def main():
    v2, v1, ch, reg, kg = load_all()
    pd.set_option("display.width", 250)
    pb = save(punct_bias(v2, ch, reg, kg), "exp4_punct_bias")
    print("문장부호 쏠림"); print(pb.round(3).to_string(index=False))
    ab = save(part_a_b(v2, ch, reg, kg), "exp4ab_augment_normalize")
    cols = ["모델", "교차검증 AUC", "챌린지 AUC", "챌린지 AUC (문장부호 제거)", "챌린지 방어율", "챌린지 통과율",
            "말투 AUC", "말투 방어율", "말투 통과율", "말투 일관성", "난독화 AUC·원문", "난독화 AUC·자모 분리",
            "난독화 AUC·초성", "난독화 AUC·보이지 않는 문자", "뒤집기 AUC", "뒤집기 방어율", "뒤집기 통과율",
            "말투 AUC (문장부호 제거)", "난독화 원문 AUC (문장부호 제거)"]
    print("(a)(b) 증강·정규화"); print(ab[cols].round(3).to_string(index=False))
    c = save(part_c(v2, ch, reg, kg), "exp4c_cross_domain")
    print("\n(c) 공개 데이터 학습"); print(c.round(3).to_string(index=False))
    cc = save(part_c_curve(v2, ch, reg), "exp4c_curve")
    print("\n(c') 말투 데이터 학습 곡선"); print(cc.round(3).to_string(index=False))
    d = save(part_d(v2, ch), "exp4d_dilution")
    print("\n(d) 희석 공격"); print(d.round(3).to_string(index=False))
    return {"bias": pb, "ab": ab, "c": c, "curve": cc, "d": d}


if __name__ == "__main__":
    main()
