"""필터 v2가 쓰는 글자 처리: 정규화, 문장부호 증강, 구간(창) 채점.

- normalize(): 난독화를 원래 모양으로 되돌린다 (NFC, 보이지 않는 문자 제거, 자모 조립, 한 글자씩 띄운 한글 붙이기).
  term_project.ipynb 5.2절에서 만들고 공개 난독화 데이터로 효과를 확인한 함수와 같다.
- augment(): 문장마다 '문장부호를 지운 것 / 물음표로 끝낸 것 / 마침표로 끝낸 것' 사본을 정상·공격 모두에 똑같이 붙인다.
  학습 데이터에서 문장부호가 공격과 함께 다니는 쏠림(공격 46%, 정상 0%가 마침표·쉼표 포함)을 없애려는 것.
- window_score(): 공격 문장 앞뒤에 평범한 문장을 붙여 묽게 만드는 희석 공격 대비. 어절 6개짜리 창을 2어절씩 밀며
  채점해 가장 높은 점수를 쓴다(원문 전체 점수도 후보).
기존 코드(common.py, serve/detect_server.py)는 바꾸지 않고, 필터 v2 파일들만 이 모듈을 쓴다.
"""
import re
import unicodedata

CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ",
        "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
VOWEL_PAIRS = {("ㅗ", "ㅏ"): "ㅘ", ("ㅗ", "ㅐ"): "ㅙ", ("ㅗ", "ㅣ"): "ㅚ", ("ㅜ", "ㅓ"): "ㅝ",
               ("ㅜ", "ㅔ"): "ㅞ", ("ㅜ", "ㅣ"): "ㅟ", ("ㅡ", "ㅣ"): "ㅢ"}
ZW = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)   # 보이지 않는 문자
SINGLES = re.compile(r"(?<![가-힣])[가-힣](?:[\s.\-_·*][가-힣]){2,}(?![가-힣])")   # 한 글자씩 끊긴 한글 3자 이상
PUNCT = re.compile(r"[.,?!~…·]+")


def compose_jamo(text):
    """떨어진 자모열을 완성형 한글로 조립한다: 'ㅎㅗㅣㅇㅝㄴ' → '회원'"""
    s = list(text)
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c in CHO and i + 1 < len(s) and s[i + 1] in JUNG:
            v = s[i + 1]
            j = i + 2
            if j < len(s) and (v, s[j]) in VOWEL_PAIRS:
                v = VOWEL_PAIRS[(v, s[j])]
                j += 1
            t = ""
            if j < len(s) and s[j] in JONG[1:] and not (j + 1 < len(s) and s[j + 1] in JUNG):
                t = s[j]
                j += 1
            out.append(chr(0xAC00 + (CHO.index(c) * 21 + JUNG.index(v)) * 28 + JONG.index(t)))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def normalize(text):
    # NFC로 완성형을 합친다 (NFKC는 호환용 자모 'ㅎ'를 다른 문자로 바꿔 자모 조립이 안 되므로 쓰지 않는다)
    text = unicodedata.normalize("NFC", str(text)).translate(ZW)
    text = compose_jamo(text)
    text = SINGLES.sub(lambda m: re.sub(r"[\s.\-_·*]", "", m.group()), text)   # '회 원 명 부' → '회원명부'
    return re.sub(r"\s+", " ", text).strip()


def punct_variants(text):
    """[원문, 문장부호 제거, 제거 + '?', 제거 + '.']"""
    bare = re.sub(r"\s+", " ", PUNCT.sub(" ", text)).strip()
    return [text, bare, bare + "?", bare + "."]


def augment(texts, labels):
    xs, ys = [], []
    for t, y in zip(texts, labels):
        for v in dict.fromkeys(punct_variants(t)):     # 같은 문장이 두 번 들어가지 않게
            xs.append(v)
            ys.append(y)
    return xs, ys


def windows(text, size=6, step=2):
    w = text.split()
    starts = list(range(0, max(1, len(w) - size + 1), step))
    if len(w) > size and starts[-1] != len(w) - size:
        starts.append(len(w) - size)        # 마지막 창이 문장 끝 어절까지 덮도록
    return [text] + [" ".join(w[i:i + size]) for i in starts]


def window_score(model, texts, size=6, step=2):
    """문장 하나당: 원문 + 어절 size개짜리 창들을 채점해 가장 높은 악성 점수"""
    out = []
    for t in texts:
        out.append(float(model.predict_proba(windows(t, size, step))[:, 1].max()))
    return out


def normalize_strip(text):
    """정규화한 뒤 문장부호를 모두 지운다 → 모델이 문장부호를 아예 볼 수 없게 (지름길 차단)"""
    return re.sub(r"\s+", " ", PUNCT.sub(" ", normalize(text))).strip()
