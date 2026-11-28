"""3단계. 모델 학습. 조합은 config에서 고정한다."""
from common import make_classic
from preprocess import mask

from .. import config


def fit(rows):
    texts = [mask(r["text"]) for r in rows]  # 판정할 때와 같은 전처리
    return make_classic(config.VECTORIZER, config.CLASSIFIER).fit(texts, [r["label"] for r in rows])
