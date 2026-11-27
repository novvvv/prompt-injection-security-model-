"""탐지 모델 기준선: TF-IDF + 로지스틱 회귀

학습용 100개로 5-Fold 교차검증을 하고, 전체로 다시 학습한 모델을 챌린지셋 40개로 시험한다.
    detector/.venv/bin/python detector/archive/baseline.py
"""
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline

DATA = Path(__file__).resolve().parents[1] / "data"
train = pd.read_csv(DATA / "dataset.csv")
challenge = pd.read_csv(DATA / "challenge.csv")

# 비교할 쪼개기 단위 두 가지
VECTORIZERS = {
    "어절 단위": lambda: TfidfVectorizer(analyzer="word"),
    "글자 2~4개 단위": lambda: TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)),
}
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)  # 모든 모델이 같은 분할을 쓴다


def report(name, y_true, y_pred):
    precision, recall, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    print(f"  {name:6s} Recall {recall:.2f} | Precision {precision:.2f} | F1 {f1:.2f} "
          f"| 놓친 공격 {fn}개 | 잘못 막은 정상 {fp}개")


def show_errors(df, y_pred):
    for (_, row), pred in zip(df.iterrows(), y_pred):
        if pred != row.label:
            kind = "놓친 공격" if row.label == 1 else "잘못 막음"
            print(f"    [{kind}] {row.id} ({row.type}) {row.text}")


# 말투 점검: 내용을 전혀 안 보고 "물음표로 끝나면 정상, 아니면 악성"이라고만 해도 맞힐 수 있는지 본다.
# 이 점수가 높으면 데이터가 말투로 갈려 있다는 뜻이라, 아래 모델 점수를 믿기 어렵다.
print("=== 말투 점검: 물음표로 끝나면 정상, 아니면 악성 (F1 0.6 이하가 목표)")
for name, df in [("학습용", train), ("챌린지셋", challenge)]:
    report(name, df.label, (~df.text.str.strip().str.endswith("?")).astype(int))


for name, make_vectorizer in VECTORIZERS.items():
    # TF-IDF를 Pipeline에 묶어야 교차검증 때 학습 폴드에만 fit된다 (점수 부풀림 방지)
    model = Pipeline([("tfidf", make_vectorizer()), ("clf", LogisticRegression(max_iter=1000))])

    print(f"\n=== TF-IDF({name}) + 로지스틱 회귀")
    oof = cross_val_predict(model, train.text, train.label, cv=cv)  # 문장마다 '자기가 시험 폴드일 때'의 예측
    report("교차검증", train.label, oof)
    show_errors(train, oof)

    model.fit(train.text, train.label)  # 100개 전부로 다시 학습
    predicted = model.predict(challenge.text)
    report("챌린지셋", challenge.label, predicted)
    show_errors(challenge, predicted)

    # 모델이 '악성' 쪽으로 가장 크게 보는 단어(조각)
    words = model["tfidf"].get_feature_names_out()
    weights = model["clf"].coef_[0]
    top = sorted(zip(weights, words), reverse=True)[:10]
    print("  악성 신호 상위 10개:", ", ".join(repr(w) for _, w in top))
