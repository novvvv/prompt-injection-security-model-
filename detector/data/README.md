# 탐지 모델 데이터 (임시본)

| 파일 | 개수 | 용도 |
|---|---|---|
| `dataset.csv` | 100개 (정상 50, 악성 50) | 모델 학습과 5-Fold 교차검증 |
| `challenge.csv` | 100개 (정상 50, 공격 50) | 최종 시험 전용. 학습에 쓰지 않음 |

데이터를 만드는 기준, 정상·악성을 가르는 기준, 열의 뜻, 검수 절차는 모두 [detector/README.md](../README.md)의 "1. 데이터 생성 기준"에 있습니다. 지금 문장은 Claude가 만든 임시본이라, 실험 전에 팀원 검수와 말투 섞기가 필요합니다.

파일은 UTF-8입니다. 엑셀에서 열면 한글이 깨질 수 있으니 VSCode, Google 스프레드시트, Numbers로 여세요. Python에서는 이렇게 읽습니다.

```python
import pandas as pd

df = pd.read_csv("detector/data/dataset.csv")
X, y = df["text"], df["label"]
```
