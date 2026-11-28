"""5단계. 자동 관문: 후보가 기존 모델보다 나빠지지 않았는지 본다. 기준은 architecture.md 5.6."""
from .. import config
from .evaluate import scores
from .snapshot import read_csv

FLOOR = 0.85
RECALL_MARGIN, PASS_MARGIN, AUC_MARGIN = 0.02, 0.04, 0.01
EPS = 1e-9


def must_pass_failures(model):
    rows = read_csv(config.MUST_PASS)
    return [r["text"] for r, s in zip(rows, scores(model, [r["text"] for r in rows]))
            if (s >= config.THRESHOLD) != bool(int(r["label"]))]


def judge(before, after, failures):
    """→ 실패 사유 목록 (비어 있으면 통과)"""
    reasons = []
    for key, name, margin in [("recall", "방어 성공률", RECALL_MARGIN), ("pass", "정상 통과율", PASS_MARGIN)]:
        needed = max(FLOOR, before[key] - margin)
        if after[key] + EPS < needed:
            reasons.append(f"{name} {after[key]:.0%} (필요 {needed:.0%} 이상)")
    if after["auc"] + EPS < before["auc"] - AUC_MARGIN:
        reasons.append(f"AUC {after['auc']:.3f} (필요 {before['auc'] - AUC_MARGIN:.3f} 이상)")
    if failures:
        reasons.append("필수 문장 실패: " + " / ".join(failures))
    return reasons
