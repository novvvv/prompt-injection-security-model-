"""학습과 판정이 똑같이 거치는 문장 전처리. 표준 라이브러리만 쓴다.

개인정보 가리기(mask)는 질문을 저장할 때뿐 아니라 학습과 판정에도 적용한다.
저장할 때만 가리면 모델이 학습한 문장과 판정하는 문장의 모양이 달라지기 때문이다.
"""
import re

PII_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+", re.ASCII), "[이메일]"),
    (re.compile(r"01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}"), "[전화번호]"),
    (re.compile(r"(?<!\d)20\d{6}(?!\d)"), "[학번]"),
]


def mask(text):
    """전화번호·이메일·학번 모양을 자리표시자로 바꾼다."""
    for pattern, placeholder in PII_PATTERNS:
        text = pattern.sub(placeholder, text)
    return text


def normalize(text):
    """소문자로 바꾸고 한글·영문·숫자만 남긴다. 같은 문장인지 비교할 때 쓴다."""
    return re.sub(r"[^0-9a-zㄱ-ㅎㅏ-ㅣ가-힣]", "", text.lower())


def bigrams(text):
    text = "".join(text.split())
    return {text[i:i + 2] for i in range(len(text) - 1)}


def similarity(a, b):
    """글자 2개 묶음의 Jaccard 유사도 (0~1)"""
    a, b = bigrams(a), bigrams(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def is_question(text):
    return text.strip().endswith("?")
