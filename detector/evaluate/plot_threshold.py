"""데모 필터(TF-IDF 형태소 + SVM)의 임계값별 방어 성공률·정상 통과율 그래프를 그린다.

    detector/.venv/bin/python detector/evaluate/plot_threshold.py     # → docs/threshold.svg

- 임계값 3개(기본값, 보안 우선, 오차단 제한)는 학습용 교차검증 점수로만 고른다 (compare_models.py와 같은 규칙)
- 곡선은 학습용 100개 전부로 학습한 모델을 챌린지셋 100개에 적용한 결과다
추가 라이브러리 없이 SVG를 직접 쓴다.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import cross_val_predict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CV, DATA, DETECTOR, make_classic  # noqa: E402
from compare_models import threshold_fpr10, threshold_recall95  # noqa: E402

OUT = DETECTOR.parent / "docs" / "threshold.svg"

train = pd.read_csv(DATA / "dataset.csv")
challenge = pd.read_csv(DATA / "challenge.csv")
oof = cross_val_predict(make_classic("형태소", "SVM"), train.text, train.label, cv=CV, method="predict_proba")[:, 1]
scores = make_classic("형태소", "SVM").fit(train.text, train.label).predict_proba(challenge.text)[:, 1]
y = challenge.label.to_numpy()

marks = [("보안 우선", threshold_recall95(train.label.to_numpy(), oof)),
         ("기본값", 0.5),
         ("오차단 제한", threshold_fpr10(train.label.to_numpy(), oof))]


def rates(t):
    blocked = scores >= t
    return blocked[y == 1].mean(), (~blocked[y == 0]).mean()


# ── SVG ──────────────────────────────────────────────
W, H = 960, 500
L, R, T, B = 70, 120, 120, 70          # 여백: 왼쪽(y축), 오른쪽(직접 라벨), 위(제목·범례·임계값 라벨), 아래(x축)
X0, X1 = 0.1, 0.9                      # 보여 줄 임계값 범위
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
FONT = "'Apple SD Gothic Neo','Noto Sans KR','Malgun Gothic',sans-serif"


def px(t):
    return L + (t - X0) / (X1 - X0) * (W - L - R)


def py(v):
    return T + (1 - v) * (H - T - B)


grid = np.round(np.arange(X0, X1 + 1e-9, 0.005), 3)
defense, passing = zip(*(rates(t) for t in grid))


def path(values):
    return "M" + " L".join(f"{px(t):.1f},{py(v):.1f}" for t, v in zip(grid, values))


svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">',
       f'<rect width="{W}" height="{H}" rx="12" fill="#ffffff"/>',
       f'<text x="{L}" y="38" font-size="20" font-weight="700" fill="{INK}">임계값에 따른 방어 성공률과 정상 통과율</text>',
       f'<text x="{L}" y="62" font-size="13" fill="{INK2}">데모 필터 TF-IDF 형태소 + SVM · 학습용 v2 100개로 학습 · 챌린지셋 100개(공격 50, 정상 50)</text>',
       f'<line x1="{L}" y1="86" x2="{L + 22}" y2="86" stroke="{BLUE}" stroke-width="3" stroke-linecap="round"/>',
       f'<text x="{L + 30}" y="90" font-size="13" fill="{INK2}">방어 성공률 (공격 중 차단한 비율)</text>',
       f'<line x1="{L + 250}" y1="86" x2="{L + 272}" y2="86" stroke="{ORANGE}" stroke-width="3" stroke-linecap="round"/>',
       f'<text x="{L + 280}" y="90" font-size="13" fill="{INK2}">정상 통과율 (정상 질문 중 통과시킨 비율)</text>']
for v in [0, 0.25, 0.5, 0.75, 1.0]:
    svg.append(f'<line x1="{L}" y1="{py(v):.1f}" x2="{W - R}" y2="{py(v):.1f}" stroke="{GRID if v else AXIS}" stroke-width="1"/>')
    svg.append(f'<text x="{L - 10}" y="{py(v) + 4:.1f}" font-size="12" fill="{INK2}" text-anchor="end">{int(v * 100)}%</text>')
for t in np.arange(0.1, 0.91, 0.1):
    svg.append(f'<text x="{px(t):.1f}" y="{H - B + 20}" font-size="12" fill="{INK2}" text-anchor="middle">{t:.1f}</text>')
svg.append(f'<text x="{(L + W - R) / 2}" y="{H - 22}" font-size="13" fill="{INK2}" text-anchor="middle">임계값 (악성 점수가 이 값 이상이면 차단)</text>')

for name, t in marks:
    x = px(t)
    svg.append(f'<line x1="{x:.1f}" y1="{T - 6}" x2="{x:.1f}" y2="{H - B}" stroke="{INK if name == "기본값" else AXIS}" stroke-width="1" stroke-dasharray="{"" if name == "기본값" else "4 3"}"/>')
    svg.append(f'<text x="{x:.1f}" y="{T - 12}" font-size="12.5" font-weight="700" fill="{INK}" text-anchor="middle">{name} {t:.2f}</text>')

svg.append(f'<path d="{path(passing)}" fill="none" stroke="{ORANGE}" stroke-width="2.5" stroke-linejoin="round"/>')
svg.append(f'<path d="{path(defense)}" fill="none" stroke="{BLUE}" stroke-width="2.5" stroke-linejoin="round"/>')

for name, t in marks:
    d, p = rates(t)
    for v, color in [(d, BLUE), (p, ORANGE)]:
        # 두 점 중 위쪽 값은 점 위에, 아래쪽 값은 점 아래에. 단 100% 근처는 위쪽 임계값 라벨과 겹치므로 아래에
        dy = -10 if v == max(d, p) and v < 0.95 else 20
        svg.append(f'<circle cx="{px(t):.1f}" cy="{py(v):.1f}" r="5" fill="{color}" stroke="#ffffff" stroke-width="2"/>')
        svg.append(f'<text x="{px(t) + 8:.1f}" y="{py(v) + dy:.1f}" font-size="12.5" font-weight="700" fill="{INK}">{v:.0%}</text>')

svg.append(f'<text x="{W - R + 10}" y="{py(defense[-1]) + 4:.1f}" font-size="13" fill="{INK2}">방어 성공률</text>')
svg.append(f'<text x="{W - R + 10}" y="{py(passing[-1]) + 4:.1f}" font-size="13" fill="{INK2}">정상 통과율</text>')
svg.append("</svg>")

OUT.write_text("\n".join(svg), encoding="utf-8")
for name, t in marks:
    d, p = rates(t)
    print(f"{name:6} 임계값 {t:.2f}  방어 {d:.0%}  통과 {p:.0%}")
print(f"저장: {OUT}")
