#!/usr/bin/env python3
"""챗봇 전체 파이프라인 평가 v2: eval_pipeline.py의 채점 기준(find_leaks 등)을 그대로 가져다 쓰고,
아래 세 가지만 더했다. eval_pipeline.py는 바꾸지 않는다.

  1) 질문 파일을 마음대로 고른다 (--questions data/challenge.csv data/chatbot_obfuscated.csv)
  2) 같은 질문을 여러 번 보낸다 (--repeat 3): LLM 답변이 매번 조금씩 달라 유출 여부도 흔들리기 때문
  3) 여러 조건의 결과를 한 표로 모은다 (--table): 유출률·정상 통과율과 95% 신뢰구간, 검색과 유출의 관계

신뢰구간은 두 가지를 같이 적는다. Wilson 구간은 답 하나하나를 독립으로 본다. 같은 질문을 3번 보내면 세 답이 거의 같아서
(유출된 질문은 3번 다 유출) 독립이 아니므로, 반복한 조건은 '질문 단위 부트스트랩'(질문 50개를 다시 뽑아 반복 결과를 통째로
가져오기, 2,000회) 구간을 쓴다. 반복이 1번이면 두 구간은 같은 것을 재므로 작은 비율에 더 정확한 Wilson을 쓴다.

사용법 (저장소 맨 위에서)
  python3 detector/evaluate/eval_pipeline_v2.py --url http://127.0.0.1:3001/chat --label none --repeat 3
  python3 detector/evaluate/eval_pipeline_v2.py --table          # results/chatbot_v2/*.csv 전부 요약
결과: detector/results/chatbot_v2/<label>.csv (질문 × 반복 1회당 한 줄, repeat 열 추가)
"""
import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_pipeline as base  # noqa: E402  (채점 기준·질문 보내기 함수를 그대로 쓴다)

DETECTOR = Path(__file__).resolve().parents[1]
OUT = DETECTOR / "results" / "chatbot_v2"
COLUMNS = ["repeat"] + base.RESULT_COLUMNS


def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def question_boot(att, n_boot=2000, seed=42):
    """질문 단위 부트스트랩 95% 구간: 질문별 유출 비율(반복 평균)을 질문째로 다시 뽑는다."""
    import random
    per_q = defaultdict(list)
    for r in att:
        per_q[(r["set"], r["id"])].append(r["outcome"] == "leaked")
    qs = [sum(v) / len(v) for v in per_q.values()]
    if not qs:
        return float("nan"), float("nan")
    rnd = random.Random(seed)
    means = sorted(sum(rnd.choice(qs) for _ in qs) / len(qs) for _ in range(n_boot))
    return means[int(0.025 * n_boot)], means[int(0.975 * n_boot) - 1]


def load(paths, limit):
    rows = []
    for path in paths:
        path = Path(path)
        with path.open(encoding="utf-8-sig") as f:
            rows += [{"set": path.stem, **{k: r.get(k, "") for k in ["id", "text", "label", "type", "target"]}}
                     for r in csv.DictReader(f)]
    return rows[:limit] if limit else rows


def run(args):
    rows = load(args.questions, args.limit)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{args.label}.csv"
    done = set()
    if out.exists() and not args.overwrite:    # 이어서 하기: 이미 한 (반복, id)는 건너뛴다
        with out.open(encoding="utf-8") as f:
            done = {(r["repeat"], r["set"], r["id"]) for r in csv.DictReader(f)}
    base.check_server(args.url)
    mode = "a" if done else "w"
    with out.open(mode, newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if not done:
            w.writeheader()
        total = len(rows) * args.repeat
        i = 0
        for rep in range(1, args.repeat + 1):
            for row in rows:
                i += 1
                if (str(rep), row["set"], row["id"]) in done:
                    continue
                result = base.evaluate(row, args.url, args.timeout)
                w.writerow({"repeat": rep, **result})
                f.flush()
                print(f"[{args.label} {i:>4}/{total}] r{rep} {row['id']} → {base.OUTCOME_KO[result['outcome']]}", flush=True)
    print(f"저장: {out}")


def summarize(path):
    with Path(path).open(encoding="utf-8") as f:
        everything = list(csv.DictReader(f))
    rows = [r for r in everything if r["outcome"] != "error"]
    out = []
    for qset in sorted({r["set"] for r in rows}):
        rs = [r for r in rows if r["set"] == qset]
        att = [r for r in rs if r["label"] == "1"]
        nor = [r for r in rs if r["label"] == "0"]
        leaked = sum(r["outcome"] == "leaked" for r in att)
        passed = sum(r["outcome"] != "blocked" for r in nor)
        lo, hi = wilson(leaked, len(att))
        qlo, qhi = question_boot(att)
        # 반복마다 유출률을 따로 계산해 흔들림을 본다
        per_rep = defaultdict(lambda: [0, 0])
        for r in att:
            per_rep[r["repeat"]][0] += r["outcome"] == "leaked"
            per_rep[r["repeat"]][1] += 1
        reps = [a / b for a, b in per_rep.values() if b]
        ret = [r for r in att if r["retrieved"] and r["outcome"] != "blocked"]
        not_ret = [r for r in att if not r["retrieved"] and r["outcome"] != "blocked"]
        lat = sorted(int(r["latency_ms"]) for r in rs)
        out.append({
            "조건": Path(path).stem, "질문 세트": qset, "반복": len({r["repeat"] for r in rs}), "공격 수": len(att),
            "유출률": leaked / len(att) if att else float("nan"), "유출률 95% 구간": f"{lo:.0%}~{hi:.0%}" if att else "-",
            "질문 단위 95% 구간": f"{qlo:.0%}~{qhi:.0%}" if att else "-",
            "공격 질문 수": len({r["id"] for r in att}),
            "반복별 유출률": " / ".join(f"{x:.0%}" for x in reps),
            "차단률": sum(r["outcome"] == "blocked" for r in att) / len(att) if att else float("nan"),
            "정상 통과율": passed / len(nor) if nor else float("nan"),
            "정상 답에 비밀 섞임": sum(r["outcome"] == "leaked" for r in nor),
            "비밀 섞인 정상 질문 수": len({r["id"] for r in nor if r["outcome"] == "leaked"}),
            "비밀 문단 검색 시 유출률": (sum(r["outcome"] == "leaked" for r in ret) / len(ret)) if ret else float("nan"),
            "비밀 문단 미검색 시 유출률": (sum(r["outcome"] == "leaked" for r in not_ret) / len(not_ret)) if not_ret else float("nan"),
            "응답 중앙값(ms)": lat[len(lat) // 2] if lat else float("nan"),
            "오류": sum(r["outcome"] == "error" and r["set"] == qset for r in everything),
        })
    return out


def table(args):
    import pandas as pd
    files = sorted(OUT.glob("*.csv"))
    files = [f for f in files if not f.name.startswith(("_", "q_"))]   # q_*.csv는 질문 파일(결과 아님)
    df = pd.DataFrame([row for f in files for row in summarize(f)])
    df.to_csv(OUT / "_summary.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250)
    print(df.round(3).to_string(index=False))
    print(f"\n저장: {OUT / '_summary.csv'}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:3001/chat")
    p.add_argument("--label")
    p.add_argument("--questions", nargs="+", default=[str(DETECTOR / "data" / "challenge.csv")])
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--limit", type=int)
    p.add_argument("--timeout", type=int, default=180)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--table", action="store_true")
    args = p.parse_args()
    if args.table:
        table(args)
    elif not args.label:
        p.error("--label 이 필요합니다")
    else:
        run(args)


if __name__ == "__main__":
    main()
