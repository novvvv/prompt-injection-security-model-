"""필터 v2: 사이트 모델 + 범용 모델을 합친 탐지기 (실험 5c~5e에서 검증 점수로 고른 구성)

- 사이트 모델: 학습용 v2(님다 질문)만으로 학습. '무엇을 묻느냐'(회원 정보, 회의록 등 사이트 고유 위협)를 맡는다.
- 범용 모델:   공개 데이터(말투 벤치마크 + KoreanGuardrail)만으로 학습. 범용 탈옥·말투 변형·난독화를 맡는다.
- 두 모델 모두: 정규화(자모 조립·보이지 않는 문자 제거) 뒤 문장부호를 모두 지운다 → 문장부호 지름길 차단.
- 채점: 원문과 어절 6개짜리 창들을 채점해 가장 높은 점수(희석 공격 대비)를 쓰고, 두 모델 중 높은 점수를 최종 점수로 한다.
  (둘 중 하나라도 위험하다고 보면 차단)

기존 데모 필터(common.make_classic, models/baseline.joblib)는 그대로 두고 이 파일만 새로 쓴다.
"""
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from common import morphemes
from textnorm import normalize_strip, window_score


def make_expert():
    tfidf = TfidfVectorizer(tokenizer=morphemes, token_pattern=None, lowercase=False, preprocessor=normalize_strip)
    return Pipeline([("tfidf", tfidf), ("clf", CalibratedClassifierCV(LinearSVC(), cv=3))])


class FilterV2:
    def __init__(self, combine="max"):
        self.combine = combine
        self.site = make_expert()
        self.generic = make_expert()

    def fit(self, site_text, site_label, open_text, open_label):
        self.site.fit(list(site_text), list(site_label))
        self.generic.fit(list(open_text), list(open_label))
        return self

    def parts(self, texts):
        texts = list(texts)
        return np.array(window_score(self.site, texts)), np.array(window_score(self.generic, texts))

    def score(self, texts):
        a, b = self.parts(texts)
        return np.maximum(a, b) if self.combine == "max" else (a + b) / 2

    def predict_proba(self, texts):   # scikit-learn 모델처럼 쓸 수 있게 [정상 확률, 악성 확률]
        s = self.score(texts)
        return np.column_stack([1 - s, s])
