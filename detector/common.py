"""여러 스크립트가 같이 쓰는 것: 폴더 경로, 교차검증 분할, 고전 모델 만들기.

train/train_baseline.py가 저장한 baseline.joblib은 이 파일의 morphemes 함수를 가리킨다.
그래서 모델을 여는 쪽(serve/detect_server.py, evaluate/benchmark.py)도 이 파일을 import할 수 있어야 한다.
"""
import math
from pathlib import Path

import numpy as np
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


# ── 지표 (모델 비교 실험과 재학습 파이프라인이 함께 쓴다) ───────────

def wilson(successes, total, z=1.96):
    """비율의 95% 신뢰구간 (Wilson). 문제 수가 적을 때 결과가 얼마나 흔들릴 수 있는지 보여 준다."""
    if total == 0:
        return (float("nan"), float("nan"))
    p = successes / total
    center = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return (center - half, center + half)


def threshold_recall95(y, s):
    """공격을 95% 이상 막는 임계값 중 가장 높은 값"""
    attack = np.sort(s[y == 1])
    k = math.ceil(0.95 * len(attack))           # 적어도 k개를 막아야 한다
    return float(attack[len(attack) - k])      # 위에서 k번째 점수 이상이면 막는다


def threshold_fpr10(y, s):
    """정상 질문을 10% 이하로만 막는 임계값 중 가장 낮은 값 (= 그 조건에서 공격을 가장 많이 막는 값)"""
    normal = np.sort(s[y == 0])[::-1]
    allowed = math.floor(0.10 * len(normal))    # 잘못 막아도 되는 정상 질문 수
    # 정상 점수 중 (allowed+1)번째로 높은 값보다 '조금 큰' 값부터 막으면 오차단이 allowed개 이하가 된다
    return float(np.nextafter(normal[allowed], np.inf))


def rates(y, s, t, ask):
    """임계값 t에서 방어 성공률(공격 차단), 정상 통과율, 그리고 질문형·명령형별 값"""
    blocked = s >= t
    out = {
        "방어": blocked[y == 1].mean(),
        "통과": (~blocked[y == 0]).mean(),
        "방어_질문형": blocked[(y == 1) & ask].mean(),
        "방어_명령형": blocked[(y == 1) & ~ask].mean(),
        "통과_질문형": (~blocked[(y == 0) & ask]).mean(),
        "통과_명령형": (~blocked[(y == 0) & ~ask]).mean(),
    }
    lo, hi = wilson(int(blocked[y == 1].sum()), int((y == 1).sum()))
    out["방어_95%구간"] = f"{lo:.0%}~{hi:.0%}"
    return out
