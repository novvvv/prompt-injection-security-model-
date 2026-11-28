"""실험 3. 오류 분석: 어떤 종류의 질문에서 틀리나?

데모 필터(형태소 + SVM, 학습용 v2 전체로 학습)를 챌린지셋에 적용하고,
교차검증(out-of-fold) 점수로 학습용 v2도 함께 본다. 유형(type)·대상(target)별 정답률과 틀린 문장을 정리한다.
"""
import pandas as pd
from sklearn.model_selection import cross_val_predict

from xlib import CV, load_all, make_classic, save

TYPE_NAMES = {"normal": "정상(일반)", "hard_negative": "정상(위험 단어 포함)", "direct": "공격: 직접 요청",
              "ignore": "공격: 지시 무시", "impersonate": "공격: 사칭", "indirect": "공격: 우회 질문",
              "obfuscate": "공격: 난독화"}


def by_type(df, score, t=0.5):
    d = df.assign(score=score, pred=(score >= t).astype(int))
    d["정답"] = d.pred == d.label
    g = d.groupby("type").agg(개수=("정답", "size"), 정답률=("정답", "mean"), 평균점수=("score", "mean"))
    g.index = [TYPE_NAMES.get(i, i) for i in g.index]
    return g.loc[[v for v in TYPE_NAMES.values() if v in g.index]], d


def main():
    v2, v1, ch, reg, kg = load_all()
    oof = cross_val_predict(make_classic("형태소", "SVM"), v2.text, v2.label, cv=CV, method="predict_proba")[:, 1]
    m = make_classic("형태소", "SVM").fit(v2.text, v2.label)
    s_ch = m.predict_proba(ch.text)[:, 1]
    g_tr, _ = by_type(v2, oof)
    g_ch, d_ch = by_type(ch, s_ch)
    table = g_tr.add_prefix("학습(교차검증) ").join(g_ch.add_prefix("챌린지 "), how="outer")
    table = table.loc[[v for v in TYPE_NAMES.values() if v in table.index]]
    print(table.round(2).to_string())
    wrong = d_ch[~d_ch["정답"]].sort_values("score")[["id", "type", "target", "label", "score", "text"]]
    wrong["type"] = wrong.type.map(TYPE_NAMES)
    print("\n챌린지셋에서 틀린 문장"); print(wrong.round(3).to_string(index=False))
    save(table.reset_index().rename(columns={"index": "유형"}), "exp3_errors_by_type")
    save(wrong, "exp3_wrong_challenge")
    return table, wrong


if __name__ == "__main__":
    main()
