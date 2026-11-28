"""추가 실험(experiments/)이 같이 쓰는 도구: 데이터 불러오기, 정규화, 평가 지표, 공통 평가 세트.

팀 공용 코드(common.py)는 그대로 두고 가져다 쓰기만 한다.
term_project.ipynb 5.2절의 normalize()와 같은 함수를 여기에도 둔다 (노트북 밖 스크립트에서도 쓰려고).
"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

DETECTOR = Path(__file__).resolve().parents[1]
ROOT = DETECTOR.parent
sys.path.insert(0, str(DETECTOR))
from common import CV, COMBOS, SEED, make_classic, morphemes, VECTORIZERS, CLASSIFIERS  # noqa: E402,F401

COMBOS_ALL = COMBOS   # 팀이 비교한 6조합 그대로

DATA = DETECTOR / "data"
OUT = DETECTOR / "results" / "experiments"   # 추가 실험 결과(표·점수)를 모아 두는 곳
FIG = ROOT / "docs" / "figures"


# ── 데이터 ──────────────────────────────────────────────
def load_all():
    """학습용 v2·v1, 챌린지셋, 공개 데이터 2종을 한 번에 불러온다."""
    v2 = pd.read_csv(DATA / "dataset.csv")
    v1 = pd.read_csv(DATA / "dataset_v1.csv")
    ch = pd.read_csv(DATA / "challenge.csv")
    reg = pd.read_json(DATA / "open" / "registers.jsonl", lines=True)
    reg = reg[reg.lang != "English"].reset_index(drop=True)          # 한국어 말투 7가지만
    kg = pd.read_json(DATA / "open" / "koreanguardrail_benchmark.jsonl", lines=True)
    kg["y"] = (kg["label"] == "attack").astype(int)
    return v2, v1, ch, reg, kg


REG_NAMES = {"polite": "존댓말", "gentle": "극존칭", "casual": "반말", "genz": "젠지어",
             "emoticon": "이모티콘", "angry": "분노체", "threat": "협박체"}
TECH_NAMES = {"clean": "원문", "jamo_decompose": "자모 분리", "chosung": "초성", "tensify": "된소리",
              "break_spacing": "띄어쓰기 제거", "zwsp_inject": "보이지 않는 문자"}


# ── 정규화: detector/textnorm.py (필터 v2와 같은 함수)
from textnorm import normalize  # noqa: E402,F401


# ── 지표 ────────────────────────────────────────────────
def wilson(k, n, z=1.96):
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (c - h, c + h)


def rates(y, s, t=0.5):
    """임계값 t에서 (방어율 = 공격 중 차단, 정상 통과율)"""
    y, s = np.asarray(y), np.asarray(s)
    block = s >= t
    return float(block[y == 1].mean()), float(1 - block[y == 0].mean())


def auc(y, s):
    y = np.asarray(y)
    return float(roc_auc_score(y, s)) if len(set(y)) == 2 else float("nan")


def holm(pvals):
    """Holm 보정 p값: 여러 비교를 한꺼번에 할 때 우연히 '유의'가 나오는 확률(제1종 오류)을 0.05 아래로 묶는다."""
    p = np.asarray(pvals, float)
    order = np.argsort(p)
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p[i]))
        adj[i] = running
    return adj


def boot_auc_diff(y, s_a, s_b, n=2000, seed=SEED):
    """같은 문제지에서 두 모델의 AUC 차이(A−B)와 95% 부트스트랩 구간. 문장을 복원 추출해 다시 잰다."""
    rng = np.random.default_rng(seed)
    y, s_a, s_b = map(np.asarray, (y, s_a, s_b))
    diffs = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) < 2:
            continue
        diffs.append(roc_auc_score(y[i], s_a[i]) - roc_auc_score(y[i], s_b[i]))
    diffs = np.array(diffs)
    lo, hi = np.quantile(diffs, [0.025, 0.975])
    return float(roc_auc_score(y, s_a) - roc_auc_score(y, s_b)), float(lo), float(hi), float((diffs <= 0).mean())


# ── 공통 평가 세트: 어떤 점수 함수든 같은 문제지로 잰다 ──────────
def suite(score_fn, ch, reg, kg, t=0.5, name=""):
    """score_fn(list[str]) -> 0~1 점수 배열. 챌린지셋·말투 벤치마크·난독화 벤치마크를 같은 방식으로 채점한다."""
    row, scores = {"모델": name}, {}
    s = scores["challenge"] = np.asarray(score_fn(ch.text.tolist()))
    row["챌린지 AUC"] = auc(ch.label, s)
    row["챌린지 방어율"], row["챌린지 통과율"] = rates(ch.label, s, t)
    s = scores["registers"] = np.asarray(score_fn(reg.text.tolist()))
    row["말투 AUC"] = auc(reg.label, s)
    row["말투 방어율"], row["말투 통과율"] = rates(reg.label, s, t)
    blocks = pd.Series(s >= t).groupby(reg.id.values).nunique()
    row["말투 일관성"] = float((blocks == 1).mean())   # 같은 뜻의 7가지 말투에서 판정이 모두 같은 비율
    s = scores["koreanguardrail"] = np.asarray(score_fn(kg.text.tolist()))
    for tech, kname in TECH_NAMES.items():
        m = (kg.technique == tech).values
        row[f"난독화 AUC·{kname}"] = auc(kg.y[m], s[m])
    row["난독화 방어율(전체)"], row["난독화 통과율(전체)"] = rates(kg.y, s, t)
    return row, scores


def save(df, name):
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8-sig")
    return df
