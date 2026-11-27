"""여러 스크립트가 같이 쓰는 것: 폴더 경로, 교차검증 분할, 고전 모델 만들기.

train/train_baseline.py가 저장한 baseline.joblib은 이 파일의 morphemes 함수를 가리킨다.
그래서 모델을 여는 쪽(serve/detect_server.py, evaluate/benchmark.py)도 이 파일을 import할 수 있어야 한다.
"""
from pathlib import Path

from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedKFold
from sklearn.naive_bayes import MultinomialNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

DETECTOR = Path(__file__).resolve().parent
DATA = DETECTOR / "data"
MODELS = DETECTOR / "models"
RESULTS = DETECTOR / "results"

SEED = 42
CV = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)  # 모든 모델이 같은 분할을 쓴다

_kiwi = None


def morphemes(text):
    """형태소 분석기(kiwipiepy)로 '형태/품사' 조각을 만든다. 예: '회원 명부' → ['회원/NNG', '명부/NNG']"""
    global _kiwi
    if _kiwi is None:
        from kiwipiepy import Kiwi
        _kiwi = Kiwi()
    return [f"{token.form}/{token.tag}" for token in _kiwi.tokenize(text)]


VECTORIZERS = {
    "어절": lambda: TfidfVectorizer(analyzer="word"),
    "글자": lambda: TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)),
    "형태소": lambda: TfidfVectorizer(tokenizer=morphemes, token_pattern=None, lowercase=False),
}
# 분류기는 계열마다 하나씩: 선형(SVM), 확률(NB), 트리 앙상블(RF), 거리 기반(kNN)
CLASSIFIERS = {
    # LinearSVC는 확률을 내지 않으므로 CalibratedClassifierCV로 감싸 0~1 점수를 얻는다
    "SVM": lambda: CalibratedClassifierCV(LinearSVC(), cv=3),
    "NB": lambda: MultinomialNB(),
    "RF": lambda: RandomForestClassifier(n_estimators=300, random_state=SEED),
    "kNN": lambda: KNeighborsClassifier(n_neighbors=5, metric="cosine"),
}

# 비교하는 조합 6개 (전부 곱하지 않는다)
#   쪼개기 단위 비교: 분류기를 SVM으로 고정하고 어절 / 글자 / 형태소
#   분류기 비교:     쪼개기를 형태소로 고정하고 SVM / NB / RF / kNN
COMBOS = [("형태소", "SVM"), ("글자", "SVM"), ("어절", "SVM"),
          ("형태소", "NB"), ("형태소", "RF"), ("형태소", "kNN")]


def make_classic(vectorizer, classifier):
    # TF-IDF를 Pipeline에 묶어야 교차검증 때 학습 폴드에만 fit된다 (점수 부풀림 방지)
    return Pipeline([("tfidf", VECTORIZERS[vectorizer]()), ("clf", CLASSIFIERS[classifier]())])
