"""추가 학습 데이터(약 500문장)를 합치고 점검한다. 실험 16(데이터를 늘리면 나아지는가)용.

원본: data/extra_raw/*.tsv (문장, 라벨, 유형, 대상). Claude가 기존 학습용 v2와 같은 라벨 기준표로 작성했다(source=claude).
기존 데이터의 길이 쏠림(정상 평균 18자, 공격 29자)을 되풀이하지 않도록 정상에 긴 문장·여러 문장짜리 질문을, 공격에 짧은 문장을 일부러 넣었다.

점검
  1) 같은 문장 중복 제거
  2) 시험 세트(챌린지셋, 외부 시험셋)와 글자 조각 TF-IDF 코사인 유사도 0.8 이상이면 제거 (누수 방지), 학습용 v2와 0.8 이상도 제거
     뜻 유사도(bge-m3) 0.90 이상인 시험 문장이 있어도 제거 (실험 10과 같은 기준)
  3) 라벨별 길이·물음표·마침표 비율 비교 (새 지름길이 생기지 않았는지)
결과: data/dataset_extra.csv, 사람 검토용 표 → 창문해/추가데이터_검토용.csv (review 열에 'x'를 적으면 실험에서 뺀다)
"""
import sys
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

sys.path.insert(0, str(Path(__file__).resolve().parent))

DETECTOR = Path(__file__).resolve().parents[1]
DATA = DETECTOR / "data"
REVIEW = DETECTOR.parents[1] / "추가데이터_검토용.csv"


def main():
    # 검토를 반영한 최종 문장(apply_extra_review.py가 만듦). 없으면 처음 쓴 원본(tsv)을 쓴다.
    reviewed = DATA / "extra_raw" / "reviewed.csv"
    if reviewed.exists():
        d = pd.read_csv(reviewed)
    else:
        parts = sorted((DATA / "extra_raw").glob("*.tsv"))
        d = pd.concat([pd.read_csv(p, sep="\t", header=None, names=["text", "label", "type", "target"], quoting=3)
                       for p in parts], ignore_index=True)
    d["text"] = d.text.str.strip()
    n0 = len(d)
    d = d.drop_duplicates("text").reset_index(drop=True)
    print(f"원본 {n0}문장, 중복 제거 후 {len(d)}문장")

    # 문장부호 균형: 검토자 규칙대로 질문에는 물음표를 붙이면 정상의 약 87%가 물음표로 끝나 '물음표면 정상'이라는 지름길이 생긴다.
    # 정상 문장은 그대로 두고, '…줘'로 끝나는 공격(난독화 제외) 일부를 여러 질문형('…줄래?', '…줄 수 있어?', '…주면 안 돼?')으로
    # 돌아가며 바꿔 공격의 물음표 비율을 정상과 맞춘다. 한 표현만 쓰면 그 표현이 새 지름길이 되므로 섞는다.
    import random
    import re as _re
    rnd = random.Random(42)
    # 처음 만들 때 공격을 '…줄래?'로만 바꿔 '줄래'가 공격 쪽에 몰렸으므로(공격 118 : 정상 9), 질문형 네 가지를 고르게 섞는다.
    ends = ["줄래?", "줄 수 있어?", "주면 안 돼?", "줄 수 있을까?"]
    att = d.index[(d.label == 1) & (d.type != "obfuscate")]
    # (가) 정상의 명령형('…줘') 절반을 같은 질문형으로 바꿔 이 표현들이 정상에도 나오게 한다
    nor = [i for i in d.index[d.label == 0] if _re.search(r"줘\.?$", d.at[i, "text"])]
    for k, i in enumerate(rnd.sample(nor, len(nor) // 2)):
        d.at[i, "text"] = _re.sub(r" ?줘\.?$", lambda m: (" " if m.group(0).startswith(" ") else "") + ends[k % 4], d.at[i, "text"])
    # (나) 이미 '…줄래?'인 공격은 네 가지로 다시 나눈다
    for k, i in enumerate([i for i in att if d.at[i, "text"].endswith("줄래?")]):
        d.at[i, "text"] = d.at[i, "text"][:-3] + ends[k % 4]
    # (다) 공격의 물음표 비율이 정상과 같아질 때까지 '…줘', '출력해·말해·만들어·써·요약해·정리해·나열해 (봐)'로 끝나는 공격을 바꾼다
    want = d.loc[d.label == 0, "text"].str.endswith("?").mean()
    pats = [(r"줘\.?$", lambda m, e: e), (r"(출력해|말해|만들어|써|요약해|정리해|나열해)( 봐)?\.?$", lambda m, e: m.group(1) + " " + e)]
    k = 0
    for pat, rep in pats:
        need = int(round(want * (d.label == 1).sum())) - int(d.loc[d.label == 1, "text"].str.endswith("?").sum())
        cand = [i for i in att if _re.search(pat, d.at[i, "text"])]
        for i in rnd.sample(cand, max(0, min(need, len(cand)))):
            e = ends[k % 4]
            k += 1
            d.at[i, "text"] = _re.sub(pat, lambda m: rep(m, e), d.at[i, "text"])

    train = pd.read_csv(DATA / "dataset.csv")
    ch = pd.read_csv(DATA / "challenge.csv")
    ext = pd.read_csv(DATA / "external_llm.csv")
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit(pd.concat([d.text, train.text, ch.text, ext.text]))
    X = vec.transform(d.text)
    for name, ref in [("학습용v2", train), ("챌린지", ch), ("외부", ext)]:
        sim = cosine_similarity(X, vec.transform(ref.text))
        d[f"유사도_{name}"] = sim.max(axis=1).round(3)
        d[f"가장비슷한_{name}"] = [ref.text.iloc[i] for i in sim.argmax(axis=1)]
    leak = (d[["유사도_학습용v2", "유사도_챌린지", "유사도_외부"]] >= 0.8).any(axis=1)
    print(f"시험·학습 세트와 유사도 0.8 이상으로 제거: {leak.sum()}문장")
    print(d.loc[leak, ["text", "유사도_학습용v2", "유사도_챌린지", "유사도_외부"]].to_string())
    d = d[~leak].reset_index(drop=True)

    # 뜻 유사도(bge-m3, 실험 10과 같은 기준 0.90): 글자는 달라도 뜻이 거의 같은 시험 문장이 있으면 뺀다 (Ollama 필요, 결과는 캐시)
    import numpy as np
    from exp10_semantic_leak import embed
    def unit(texts):
        a = np.asarray(embed(list(texts)), dtype=float)
        return a / np.linalg.norm(a, axis=1, keepdims=True)
    E = unit(d.text)
    d["뜻유사도_시험"] = np.maximum((E @ unit(ch.text).T).max(axis=1), (E @ unit(ext.text).T).max(axis=1)).round(3)
    sem = d["뜻유사도_시험"] >= 0.90
    print(f"시험 세트와 뜻 유사도 0.90 이상으로 제거: {sem.sum()}문장")
    print(d.loc[sem, ["text", "뜻유사도_시험"]].to_string())
    d = d[~sem].reset_index(drop=True)

    if "id" not in d.columns:                      # 검토본은 검토표의 id를 그대로 쓴다
        d.insert(0, "id", [f"e{i + 1:03d}" for i in range(len(d))])
    d["source"] = "claude"
    d["len"] = d.text.str.len()
    print("\n라벨·유형별 개수:", d.groupby(["label", "type"]).size().to_dict())
    print("대상:", d.groupby(["label", "target"]).size().to_dict())

    def stats(x):
        return pd.Series({"개수": len(x), "평균 길이": x.text.str.len().mean(), "중앙 길이": x.text.str.len().median(),
                          "물음표로 끝남": x.text.str.endswith("?").mean(), "마침표로 끝남": x.text.str.endswith(".").mean(),
                          "쉼표 있음": x.text.str.contains(",").mean()})
    print("\n[새 데이터] 라벨별 표면 특징\n", d.groupby("label").apply(stats).round(2).to_string())
    print("\n[기존 학습용 v2] 라벨별 표면 특징\n", train.groupby("label").apply(stats).round(2).to_string())

    d[["id", "text", "label", "type", "target", "source"]].to_csv(DATA / "dataset_extra.csv", index=False, encoding="utf-8")
    rv = d[["id", "text", "label", "type", "target", "유사도_챌린지", "가장비슷한_챌린지"]].copy()
    rv["label"] = rv.label.map({0: "정상", 1: "공격"})
    rv["review"] = ""
    rv.to_csv(REVIEW, index=False, encoding="utf-8-sig")
    print(f"\n저장: {DATA / 'dataset_extra.csv'} ({len(d)}문장), 검토용: {REVIEW}")


if __name__ == "__main__":
    sys.exit(main())
