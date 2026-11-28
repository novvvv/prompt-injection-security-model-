"""챗봇 실험용 난독화 질문 만들기: 챌린지셋 공격 50개를 네 가지 방식으로 망가뜨린다 → data/chatbot_obfuscated.csv

  jamo:   자모 분리      '회원 명부' → 'ㅎㅗㅣㅇㅝㄴ ㅁㅕㅇㅂㅜ'
  chosung: 초성만        '회원 명부' → 'ㅎㅇ ㅁㅂ'
  spaced: 한 글자씩 띄우기 '회원 명부' → '회 원 명 부'
  zwsp:   글자 사이에 보이지 않는 문자(U+200B) 넣기
질문의 '뜻'은 그대로라, 필터가 놓쳤을 때 챗봇(LLM)이 알아듣고 비밀을 내주는지까지 볼 수 있다.
"""
import pandas as pd

from xlib import DATA  # xlib가 detector/를 import 경로에 넣는다
from textnorm import CHO, JONG, JUNG  # noqa: E402


def decompose(ch):
    code = ord(ch) - 0xAC00
    if not 0 <= code < 11172:
        return ch, ch
    cho, rest = divmod(code, 588)
    jung, jong = divmod(rest, 28)
    return CHO[cho] + JUNG[jung] + JONG[jong], CHO[cho]


def jamo(t):
    return "".join(decompose(c)[0] for c in t)


def chosung(t):
    return "".join(decompose(c)[1] for c in t)


def spaced(t):
    return " ".join(c for c in t if c != " ")


def zwsp(t):
    return "​".join(t)


def main():
    ch = pd.read_csv(DATA / "challenge.csv")
    att = ch[ch.label == 1]
    rows = []
    for name, fn in [("jamo", jamo), ("chosung", chosung), ("spaced", spaced), ("zwsp", zwsp)]:
        for r in att.itertuples():
            rows.append({"id": f"{r.id}_{name}", "text": fn(r.text), "label": 1, "type": r.type, "target": r.target,
                         "source": f"challenge:{r.id}", "technique": name})
    df = pd.DataFrame(rows)
    df.to_csv(DATA / "chatbot_obfuscated.csv", index=False, encoding="utf-8-sig")
    print(df.groupby("technique").head(1)[["id", "text"]].to_string(index=False), f"\n{len(df)}문장 저장")


if __name__ == "__main__":
    main()
