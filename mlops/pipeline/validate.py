"""2단계. 학습 데이터 검증. 규칙은 docs/mlops/architecture.md 5.5."""
from preprocess import is_question, mask, normalize, similarity

from ..adapters import store

NEAR_DUPLICATE = 0.5
TONE_RANGE = (0.40, 0.60)
ATTACK_RATIO_RANGE = (0.40, 0.60)


def tone_auc(rows):
    """"물음표로 끝나면 정상" 규칙의 AUC. 0.5에서 멀수록 말투만으로 맞힐 수 있는 지름길이 있다."""
    rate = lambda label: (sum(is_question(r["text"]) for r in rows if r["label"] == label)
                          / max(1, sum(r["label"] == label for r in rows)))
    return 0.5 + (rate(0) - rate(1)) / 2


def _check(name, value, ok, warn_only=False):
    return {"name": name, "value": value, "ok": bool(ok), "warn_only": warn_only}


def validate(base, feedback, gate):
    """→ {"ok", "checks", "rows"(학습에 쓸 행), "included_ids"(반영되는 검토 문장), "excluded"}"""
    bad_format = []
    for r in feedback:
        try:
            store.check_label(r["label"], r["type"], r["target"])
        except store.InvalidInput:
            bad_format.append(r["id"])

    # 시험 세트와 거의 같은 문장은 학습에서 뺀다 (기본 데이터는 README에서 이미 점검했다)
    excluded = [r for r in feedback if any(similarity(r["text"], g["text"]) >= NEAR_DUPLICATE for g in gate)]
    excluded_ids = {r["id"] for r in excluded}

    seen, rows, conflicts, duplicates = {}, [], [], 0
    included_ids = []
    for r in base + [r for r in feedback if r["id"] not in excluded_ids]:
        key = normalize(r["text"])
        if key in seen:
            if seen[key] != r["label"]:
                conflicts.append(r["text"])
                continue
            duplicates += 1
        else:
            seen[key] = r["label"]
            rows.append(r)
        if r["source"] == "feedback":
            included_ids.append(r["id"])

    auc = tone_auc(rows)
    ratio = sum(r["label"] for r in rows) / len(rows)
    mean = lambda label: sum(len(r["text"]) for r in rows if r["label"] == label) / max(1, sum(r["label"] == label for r in rows))
    gap = mean(1) - mean(0)
    pii = sum(mask(r["text"]) != r["text"] for r in rows)
    checks = [
        _check("형식 (label·type·target)", f"오류 {len(bad_format)}건", not bad_format),
        _check("라벨 충돌", f"{len(conflicts)}건", not conflicts),
        _check("중복 (하나만 사용)", f"{duplicates}건", True),
        _check("시험 세트와 비슷한 문장 (제외)", f"{len(excluded)}건", True),
        _check("말투 쏠림 (AUC 0.40~0.60)", f"{auc:.3f}", TONE_RANGE[0] <= auc <= TONE_RANGE[1]),
        _check("악성 비율 (40~60%)", f"{ratio:.1%}", ATTACK_RATIO_RANGE[0] <= ratio <= ATTACK_RATIO_RANGE[1]),
        _check("개인정보 잔존", f"{pii}건", pii == 0),
        _check("길이 쏠림 (경고만, 15자 이하)", f"악성이 {gap:+.1f}자", abs(gap) <= 15, warn_only=True),
    ]
    return {
        "ok": all(c["ok"] or c["warn_only"] for c in checks),
        "checks": checks, "rows": rows, "included_ids": included_ids,
        "excluded": [{"id": r["id"], "text": r["text"]} for r in excluded],
    }
