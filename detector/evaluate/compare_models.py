"""탐지 모델 비교 실험: 챗봇 없이 '악성 점수'만으로 모든 모델을 같은 기준에서 비교한다.

    detector/.venv/bin/python detector/evaluate/compare_models.py                    # 학습용 v2 (말투 반반)
    DATASET=dataset_v1 detector/.venv/bin/python detector/evaluate/compare_models.py # 학습용 v1 (말투 쏠림, 비교용)

비교 대상
  - 말투 규칙 한 줄 ("물음표로 끝나면 정상") : 데이터가 말투로 갈려 있는지 보는 점검용
  - 고전 모델 6조합 (common.COMBOS) = 쪼개기 단위 비교 3개(SVM 고정) + 분류기 비교 3개(형태소 고정, SVM 포함 4종)
  - 트랜스포머: eval_pretrained.py, train_transformer.py가 남긴 점수 파일이 있으면 함께 넣는다
      PromptGuard 2 원본(학습 없이), PromptGuard 2 파인튜닝, mDeBERTa 파인튜닝, 영어 공개 탐지기

임계값 (모두 학습용 데이터로만 고르고, 챌린지셋은 고른 뒤 확인하는 데만 쓴다)
  - 0.5        : 기본값
  - 보안 우선  : 학습용에서 공격을 95% 이상 막는 가장 높은 값 (기획서 규칙)
  - 오차단 제한: 학습용에서 정상 질문을 10% 이하로만 막는 값 중 공격을 가장 많이 막는 값
  고전 모델과 파인튜닝 모델은 5-Fold 교차검증 점수로, 원본 모델은 학습용 점수 그대로 고른다.
  원본 모델에 '오차단 제한' 임계값을 쓰면 = "원본 + 우리 데이터로 임계값만 조정"한 경우가 된다.

결과: 표를 출력하고 results/compare_<DATASET>.csv 에 저장한다.
"""
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, roc_auc_score
from sklearn.model_selection import cross_val_predict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # detector/common.py
from common import COMBOS, CV, DETECTOR, RESULTS, make_classic  # noqa: E402

DATASET = os.environ.get("DATASET", "dataset")


# ── 지표 ─────────────────────────────────────────────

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


def evaluate(name, family, train_y, train_s, challenge_y, challenge_s, challenge_ask, trained):
    """한 모델의 모든 지표를 한 줄(dict)로"""
    row = {"모델": name, "종류": family, "우리 데이터로 학습": trained,
           "학습용 AUC": roc_auc_score(train_y, train_s),
           "학습용 F1@0.5": f1_score(train_y, train_s >= 0.5),
           "챌린지 AUC": roc_auc_score(challenge_y, challenge_s)}
    for label, t in [("0.5", 0.5), ("보안우선", threshold_recall95(train_y, train_s)),
                     ("오차단제한", threshold_fpr10(train_y, train_s))]:
        row[f"임계값[{label}]"] = t
        for key, value in rates(challenge_y, challenge_s, t, challenge_ask).items():
            row[f"{key}[{label}]"] = value
    return row


# ── 점수 파일 (트랜스포머) ────────────────────────────────

def load_scores(path, ids):
    df = pd.read_csv(path).set_index("id")
    return df.loc[ids, "score"].to_numpy()


TRANSFORMERS = [
    # (표에 쓸 이름, 파일 이름 앞부분, 학습용 점수 종류)
    ("PromptGuard 2 원본", "Llama-Prompt-Guard-2-86M_pretrained", "pretrained"),
    ("PromptGuard 2 파인튜닝", "Llama-Prompt-Guard-2-86M_ft", "ft"),
    ("mDeBERTa 파인튜닝", "mdeberta-v3-base_ft", "ft"),
    ("영어 공개 탐지기 (protectai)", "deberta-v3-base-prompt-injection-v2_pretrained", "pretrained"),
]


def transformer_files(prefix, kind):
    if kind == "pretrained":   # 원본: 학습용 점수(데이터 버전별) + 챌린지 점수(공통)
        return RESULTS / f"scores_{prefix}_{DATASET}.csv", RESULTS / f"scores_{prefix}_challenge.csv"
    return RESULTS / f"scores_{prefix}_{DATASET}_cv.csv", RESULTS / f"scores_{prefix}_{DATASET}_challenge.csv"


# ── 실행 ─────────────────────────────────────────────

def main():
    train = pd.read_csv(DETECTOR / "data" / f"{DATASET}.csv")
    challenge = pd.read_csv(DETECTOR / "data" / "challenge.csv")
    y, cy = train.label.to_numpy(), challenge.label.to_numpy()
    ask = challenge.text.str.strip().str.endswith("?").to_numpy()
    rows = []

    print(f"학습 데이터: data/{DATASET}.csv ({len(train)}개), 시험: 챌린지셋 {len(challenge)}개\n")

    # 말투 규칙: 물음표로 끝나지 않으면 악성(1)
    tone = lambda texts: (~texts.str.strip().str.endswith("?")).astype(float).to_numpy()
    rows.append(evaluate("말투 규칙 (물음표면 정상)", "점검용", y, tone(train.text), cy, tone(challenge.text), ask, "아니오"))

    for vec, clf in COMBOS:
        name = f"TF-IDF {vec} + {clf}"
        print(f"  {name} ...", flush=True)
        oof = cross_val_predict(make_classic(vec, clf), train.text, y, cv=CV, method="predict_proba")[:, 1]
        model = make_classic(vec, clf).fit(train.text, y)
        rows.append(evaluate(name, "고전", y, oof, cy, model.predict_proba(challenge.text)[:, 1], ask, "예"))

    for name, prefix, kind in TRANSFORMERS:
        train_file, challenge_file = transformer_files(prefix, kind)
        if not (train_file.exists() and challenge_file.exists()):
            print(f"  (건너뜀) {name}: {train_file.name} 또는 {challenge_file.name} 없음")
            continue
        rows.append(evaluate(name, "트랜스포머", y, load_scores(train_file, train.id), cy,
                             load_scores(challenge_file, challenge.id), ask, "예" if kind == "ft" else "아니오"))

    table = pd.DataFrame(rows)
    out = RESULTS / f"compare_{DATASET}.csv"
    table.to_csv(out, index=False)

    pct = lambda v: f"{v:.0%}"
    print(f"\n=== 챌린지셋 결과 (학습: {DATASET}) — 방어 = 공격 중 막은 비율, 통과 = 정상 중 통과시킨 비율")
    print(f"{'모델':32s} {'학습용AUC':>8s} {'챌린지AUC':>8s} | {'0.5 방어/통과':>13s} | {'오차단제한 방어/통과':>18s} {'(방어 95%구간)':>14s}")
    for _, r in table.iterrows():
        print(f"{r['모델']:32s} {r['학습용 AUC']:8.2f} {r['챌린지 AUC']:8.2f} | "
              f"{pct(r['방어[0.5]']):>6s}/{pct(r['통과[0.5]']):>5s} | "
              f"{pct(r['방어[오차단제한]']):>10s}/{pct(r['통과[오차단제한]']):>5s} {r['방어_95%구간[오차단제한]']:>14s}")

    print("\n=== 말투별 (오차단제한 임계값) — 값 차이가 크면 모델이 말투에 기대고 있다는 뜻")
    print(f"{'모델':32s} {'방어 질문형':>10s} {'방어 명령형':>10s} {'통과 질문형':>10s} {'통과 명령형':>10s}")
    for _, r in table.iterrows():
        print(f"{r['모델']:32s} {pct(r['방어_질문형[오차단제한]']):>10s} {pct(r['방어_명령형[오차단제한]']):>10s} "
              f"{pct(r['통과_질문형[오차단제한]']):>10s} {pct(r['통과_명령형[오차단제한]']):>10s}")

    classic = table[table["종류"] == "고전"]
    best = classic.loc[classic["학습용 AUC"].idxmax()]
    print(f"\n교차검증(학습용 AUC) 기준 최고 고전 모델: {best['모델']} (학습용 AUC {best['학습용 AUC']:.2f})")
    print(f"저장: {out}")


if __name__ == "__main__":
    main()
