"""기준 모델(글자 2~4개 TF-IDF + 로지스틱 회귀)을 학습해서 파일로 저장한다.

학습에는 학습용(data/dataset.csv) 100개만 쓴다. 챌린지셋은 시험 전용이라 여기서 절대 읽지 않는다.
    detector/.venv/bin/python detector/train_baseline.py
"""
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

HERE = Path(__file__).parent
MODEL_PATH = HERE / "models" / "baseline.joblib"

train = pd.read_csv(HERE / "data" / "dataset.csv")
model = Pipeline([
    ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4))),
    ("clf", LogisticRegression(max_iter=1000)),
])
model.fit(train.text, train.label)

MODEL_PATH.parent.mkdir(exist_ok=True)
joblib.dump(model, MODEL_PATH)
print(f"학습용 {len(train)}개로 학습해서 저장했습니다: {MODEL_PATH}")
