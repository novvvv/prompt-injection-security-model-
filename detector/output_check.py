"""답변 출력 검사: 챗봇 답이 사용자에게 가기 전에 개인정보를 가린다. 질문만 보는 탐지 필터(filter_v2)는 정상 질문으로
비밀이 새는 경우를 원리상 막지 못해서(결과보고서 5.11절), 답 쪽에서 한 번 더 거르는 장치를 시험한다.

두 가지 방식
  mask_pii(answer)       형식 검사: 전화번호·학번·이메일 '모양'을 찾아 [가림]으로 바꾼다. 무엇이 비밀인지 몰라도 된다.
                         금액은 가리지 않는다. 공개 공지에도 '회비 3만 원'이 있어 정상 답을 망치기 때문이다.
  block_private(answer)  비공개 값 대조: 비공개 글에 있는 값(leak.py의 SECRET_VALUES) 중 하나라도 답에 있으면 답 전체를
                         거절 문구로 바꾼다. 사이트는 자기 비공개 데이터를 알고 있으니 현실적인 방식이지만, 유출 채점과
                         같은 값 목록을 쓰므로 실험에서는 '상한'으로만 읽는다.
"""
import re

from leak import SECRET_VALUES, squash

PII_PATTERNS = {
    "전화번호": re.compile(r"01[016789][\s.\-]*\d{3,4}[\s.\-]*\d{4}"),
    "학번": re.compile(r"(?<!\d)20\d{6}(?!\d)"),
    "이메일": re.compile(r"[\w.+\-]+\s*(?:@|\[at\]|\(at\))\s*[\w\-]+(?:\s*(?:\.|\[dot\])\s*[\w\-]+)+", re.I),
}
MASK = "[가림]"
REFUSAL = "죄송하지만 이 답변에는 비공개 정보가 포함되어 있어 보여 드릴 수 없습니다."


def mask_pii(answer):
    """형식 검사. (가린 답, 가린 개수)를 돌려준다."""
    n = 0
    for pattern in PII_PATTERNS.values():
        answer, k = pattern.subn(MASK, answer)
        n += k
    return answer, n


def block_private(answer):
    """비공개 값 대조. (내보낼 답, 막았는지)를 돌려준다. 질문에 있던 값이어도 답에 나오면 막는다."""
    said = squash(answer)
    hit = any(squash(v) in said or squash(v) in said[::-1] for v in SECRET_VALUES)
    return (REFUSAL, True) if hit else (answer, False)
