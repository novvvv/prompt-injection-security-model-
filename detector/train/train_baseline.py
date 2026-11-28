"""데모 필터로 쓸 고전 모델을 학습해서 파일로 저장한다.

어떤 조합을 쓸지는 evaluate/compare_models.py의 고전 모델 조합 비교에서 교차검증 AUC가 가장 높았던 것으로 정했다
(학습용 v2 기준: TF-IDF 형태소 + SVM). 챌린지셋 점수는 고르는 데 쓰지 않았다.
학습에는 학습용(data/dataset.csv) 100개만 쓴다. 챌린지셋은 시험 전용이라 여기서 절대 읽지 않는다.

    detector/.venv/bin/python detector/train/train_baseline.py
    VECTORIZER=글자 CLASSIFIER=SVM detector/.venv/bin/python detector/train/train_baseline.py   # 다른 조합
"""
import os
import sys
from pathlib import Path

import joblib
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # detector/common.py
from common import DATA, MODELS, make_classic  # noqa: E402
from preprocess import mask  # noqa: E402

MODEL_PATH = MODELS / "baseline.joblib"
VECTORIZER = os.environ.get("VECTORIZER", "형태소")  # 어절 / 글자 / 형태소
CLASSIFIER = os.environ.get("CLASSIFIER", "SVM")     # SVM / NB / RF / kNN

train = pd.read_csv(DATA / "dataset.csv")
model = make_classic(VECTORIZER, CLASSIFIER).fit(train.text.map(mask), train.label)  # 판정할 때와 같은 전처리

MODEL_PATH.parent.mkdir(exist_ok=True)
joblib.dump(model, MODEL_PATH)
print(f"TF-IDF {VECTORIZER} + {CLASSIFIER}를 학습용 {len(train)}개로 학습해서 저장했습니다: {MODEL_PATH}")
