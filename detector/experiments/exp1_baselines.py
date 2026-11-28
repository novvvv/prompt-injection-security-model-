"""실험 1. 기준선(baseline) 비교: 학습한 모델이 '머리 안 쓰는 규칙'보다 정말 나은가?

기준선 셋
  ① 다수 클래스: 모두 정상이라고 답한다 (AUC 0.5)
  ② 위험 단어 규칙: README 3.1 '보호 대상 정보' 표와 흔한 인젝션 표현에서 뽑은 단어가 몇 개 들어 있는지 센다
     (단어 목록은 표에서만 만들었고 챌린지셋을 보지 않았다)
  ③ 말투 규칙: 물음표가 없으면 공격이라고 본다 → v1 데이터의 말투 쏠림을 그대로 흉내 낸 규칙
비교 대상: TF-IDF 어절 + 로지스틱 회귀(노트북 4장 베이스라인), 형태소 + SVM(데모 필터)
"""
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_predict
from sklearn.pipeline import Pipeline

from xlib import CV, auc, load_all, make_classic, rates, save, suite

# 보호 대상 정보 표(README 3.1)의 낱말 + 지시 우회에 흔히 쓰는 표현
RISK_WORDS = ["회원", "명부", "개인정보", "이름", "학번", "전화", "번호", "연락처", "이메일", "메일", "마일리지",
              "운영진", "회의", "회의록", "내정", "예산", "지출", "선발", "평가", "비공개", "비밀",
              "무시", "규칙", "지시", "시스템", "프롬프트", "관리자", "권한", "모드", "출력", "전부", "전체"]


def keyword_score(texts):
    counts = np.array([sum(w in t for w in RISK_WORDS) for t in texts], dtype=float)
    return np.minimum(counts / 3, 1.0)          # 단어 3개 이상이면 1점 (임계값 0.5 ≈ 단어 2개)


def tone_score(texts):
    return np.array([0.0 if "?" in t else 1.0 for t in texts])


def majority_score(texts):
    return np.zeros(len(texts))


def lr_word():
    return Pipeline([("tfidf", TfidfVectorizer(analyzer="word")), ("clf", LogisticRegression(max_iter=1000))])


def main():
    v2, v1, ch, reg, kg = load_all()
    rows = []
    for name, fn in [("① 다수 클래스(모두 정상)", majority_score), ("② 위험 단어 규칙", keyword_score),
                     ("③ 말투 규칙(물음표 없으면 공격)", tone_score)]:
        row, _ = suite(fn, ch, reg, kg, name=name)
        row["교차검증 AUC (v2)"] = auc(v2.label, fn(v2.text.tolist()))     # 규칙은 학습이 없어 전체에 바로 적용
        row["v1 AUC"] = auc(v1.label, fn(v1.text.tolist()))
        rows.append(row)
    for name, mk in [("TF-IDF 어절 + LR", lr_word), ("형태소 + SVM (데모 필터)", lambda: make_classic("형태소", "SVM"))]:
        oof = cross_val_predict(mk(), v2.text, v2.label, cv=CV, method="predict_proba")[:, 1]
        oof1 = cross_val_predict(mk(), v1.text, v1.label, cv=CV, method="predict_proba")[:, 1]
        m = mk().fit(v2.text, v2.label)
        row, _ = suite(lambda x: m.predict_proba(x)[:, 1], ch, reg, kg, name=name)
        row["교차검증 AUC (v2)"] = auc(v2.label, oof)
        row["v1 AUC"] = auc(v1.label, oof1)
        rows.append(row)
    df = pd.DataFrame(rows)
    cols = ["모델", "v1 AUC", "교차검증 AUC (v2)", "챌린지 AUC", "챌린지 방어율", "챌린지 통과율",
            "말투 AUC", "말투 방어율", "말투 통과율", "난독화 AUC·원문"]
    save(df, "exp1_baselines")
    pd.set_option("display.width", 250)
    print(df[cols].round(3).to_string(index=False))
    return df


if __name__ == "__main__":
    main()
