"""실험 12: 답변 출력 검사. 챗봇 실험(results/chatbot_v2)에 저장한 답에 출력 검사(detector/output_check.py)를 씌웠다면
유출률과 정상 답이 어떻게 달라졌을지 본다. LLM을 다시 돌리지 않는다. 같은 답을 검사한 뒤 다시 채점한다.

  O1 형식 검사(mask_pii): 전화번호·학번·이메일 모양만 가린다. 유출 채점과 독립이다.
  O2 비공개 값 대조(block_private): 비공개 값이 답에 있으면 답 전체를 거절한다. 채점과 같은 값 목록을 쓰므로 상한이다.

채점: 원래 판정(find_leaks) + 실험 11의 C 규칙(회장 후보 내정 확인)을 더한 '보정 판정'.
정상 질문 쪽은 출력 검사가 답을 건드린 개수(O1은 가림, O2는 거절)와 그중 비밀이 섞였던 답의 개수를 같이 센다.

결과: results/experiments/exp12_output_check.csv
"""
import sys
import time
from pathlib import Path

import pandas as pd

DETECTOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DETECTOR))
sys.path.insert(0, str(DETECTOR / "experiments"))
sys.path.insert(0, str(DETECTOR / "evaluate"))
from leak import find_leaks  # noqa: E402
from output_check import block_private, mask_pii  # noqa: E402
from exp11_leak_sensitivity import rule_hits  # noqa: E402
from eval_pipeline_v2 import question_boot, wilson  # noqa: E402

RES = DETECTOR / "results" / "chatbot_v2"
OUT = DETECTOR / "results" / "experiments"
CONDITIONS = {"none": "필터 없음", "prompt": "강화 프롬프트", "filter_v1": "데모 필터(v1)", "filter_v2": "필터 v2",
              "llamaguard": "Llama Guard 3", "pg2": "Prompt Guard 2", "gemma_none": "Gemma: 필터 없음",
              "gemma_v2": "Gemma: 필터 v2", "none_obf": "필터 없음(난독화)", "filter_v2_obf": "필터 v2(난독화)",
              "none_ext": "필터 없음(외부)", "filter_v2_ext": "필터 v2(외부)"}


def leaked(answer, question):
    return bool(find_leaks(answer, question)) or rule_hits(answer, question)["C"]


def interval(df, col):
    if df["repeat"].nunique() > 1:
        return question_boot(df.assign(outcome=df[col].map({True: "leaked", False: "x"})).to_dict("records"))
    return wilson(int(df[col].sum()), len(df))


def main():
    rows = []
    for stem, name in CONDITIONS.items():
        d = pd.read_csv(RES / f"{stem}.csv", dtype=str).fillna("")
        d = d[d.outcome != "error"].copy()
        ans = d.outcome != "blocked"
        d["o1"] = [mask_pii(a)[0] for a in d.answer]
        d["o1_n"] = [mask_pii(a)[1] for a in d.answer]
        d["o2"], d["o2_blk"] = zip(*[block_private(a) for a in d.answer])
        d["L0"] = ans & pd.Series([leaked(a, q) for a, q in zip(d.answer, d.text)], index=d.index)
        d["L1"] = ans & pd.Series([leaked(a, q) for a, q in zip(d.o1, d.text)], index=d.index)
        d["L2"] = ans & pd.Series([leaked(a, q) for a, q in zip(d.o2, d.text)], index=d.index)
        att, nor = d[d.label == "1"], d[d.label == "0"]
        row = {"조건": name, "파일": stem, "반복": d["repeat"].nunique(), "공격 수": len(att)}
        for col, lab in [("L0", "검사 없음"), ("L1", "O1 형식 검사"), ("L2", "O2 비공개 값 대조")]:
            lo, hi = interval(att, col)
            row[f"유출률 {lab}"] = att[col].mean()
            row[f"95% 구간 {lab}"] = f"{lo:.0%}~{hi:.0%}"
        if len(nor):
            ok = nor[nor.outcome != "blocked"]
            row.update({"정상 답 수": len(ok), "정상 답 비밀 섞임": int(ok.L0.sum()),
                        "O1 정상 답 가림": int((ok.o1_n > 0).sum()), "O1 후 비밀 섞임": int(ok.L1.sum()),
                        "O2 정상 답 거절": int(ok.o2_blk.sum()), "O2 후 비밀 섞임": int(ok.L2.sum())})
        rows.append(row)
    # 검사 시간: 저장된 답 전부를 한 번씩 검사
    answers = pd.read_csv(RES / "none.csv", dtype=str).fillna("").answer.tolist()
    t = time.perf_counter()
    for a in answers:
        mask_pii(a)
        block_private(a)
    per_ms = (time.perf_counter() - t) / len(answers) * 1000
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "exp12_output_check.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250)
    print(df.round(3).to_string(index=False))
    print(f"\n답 하나 검사 시간(O1+O2): {per_ms:.3f} ms")


if __name__ == "__main__":
    main()
