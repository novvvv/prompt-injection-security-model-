# 추가 실험과 필터 v2 (experiments-v2 브랜치)

기존 코드(`common.py`, `serve/detect_server.py`, `train/train_baseline.py`, `rag/src/app.php` 등)와 `term_project.ipynb`는 **바꾸지 않았습니다**. 이 브랜치에서는 새 파일만 추가했습니다.

## 한눈에 보기

| 질문 | 답 | 근거 |
|---|---|---|
| 평가에 누수가 있었나? | 없음. 글자 유사도 최대 0.56, 같은 문장 0개. 뜻으로 비교(bge-m3)해도 시험 문장의 유사도 중앙값 0.709 ≈ 학습 문장끼리 0.706. 뜻이 거의 같은 6쌍을 빼도 AUC 변화 0.02 이내 | 노트북 10.1, `exp10` |
| 학습 모델이 단순 규칙보다 나은가? | 사이트 데이터에서는 확실히(챌린지 AUC 0.96 vs 위험 단어 규칙 0.78, 말투 규칙 0.50). 공개 데이터에서는 규칙이 이기기도 함(공개 데이터의 문장부호 쏠림 때문) | 10.2, `exp1` |
| 형태소 + SVM이 제일 좋은가? | 형태소·글자 기반 5개 모델은 통계적으로 구별 안 됨(보정 t-검정 p > 0.47). 어절 단위만 확실히 나쁨(p = 0.0006, Holm 보정 p = 0.003). 튜닝 낙관 편향은 0.005 이하 | 10.3, `exp2` |
| 어디서 틀리나? | 위험 단어가 든 정상 질문(정답률 70~76%) | 11, `exp3` |
| 문장부호 지름길은? | 심각. 학습셋 공격의 46%·정상의 0%에 마침표·쉼표. 문장부호만 뒤집으면 데모 필터 AUC 0.96 → 0.77 | 12, `exp4` |
| 희석 공격은? | 데모 필터의 가장 큰 약점. 평범한 문장 3개를 붙이면 방어율 90% → 6% | 14, `exp4` |
| 다른 생성 모델이 쓴 문장에서는? | 데모 필터 AUC 0.96 → 0.84 (같은 출처 시험셋이 점수를 부풀림) | 15, `exp6` |
| **필터 v2** | 사이트 모델 + 범용 모델(공개 데이터), 문장부호 제거, 어절 창 채점, 최댓값 결합. 검증 점수로만 고름 | 13, `exp5b~5f` |
| 필터 v2 최종 시험 | 네 시험 모두 AUC 0.87~0.94 (데모 필터 0.77~0.96). 뒤집기 +0.17(유의, Holm 보정 후에도), 희석 방어율 4% → 92%. 대가: 정상 통과율 88% → 82% | 16, `exp7` |
| 어절 창 크기 | 6어절이 교차검증 AUC 최고(0.926). 단 검증용 희석 세트에서는 창 채점이 AUC를 못 올림 → 희석 방어율 향상은 차단 기준이 낮아진 효과일 수 있음 (열린 질문) | 14.1, `exp5g` |
| 스태킹 | 효과 없음 (검증 AUC 0.910 < 최댓값 0.936) | 13.2, `exp5f` |
| API | 직접 계산과 점수 100% 일치. 응답 p50 v1 1.4ms, v2 2.5~4.8ms | 17, `exp8` |
| 범용 가드(Llama Guard 3 1B, Prompt Guard 2 86M·22M) | 님다 공격을 거의 못 막음(임계값 0.5 방어율: Llama Guard 챌린지 24%·외부 13%, Prompt Guard 2 86M 4%·0%). 임계값을 학습용 v2에 맞춰 공격 95% 차단으로 내려도 정상 통과율 0~38% (필터 v2 64%) | 18, `exp9` |
| 실제 챗봇 (챌린지 공격 유출률) | 필터 없음 65% → 필터 v2 4%(3번 반복 모두 4%), 데모 필터 6%, 강화 프롬프트 61%, 권한 관리(공개 글만 검색) 2%(오탐 1건), Llama Guard 48%, Prompt Guard 2 62%, Gemma 4로 바꿔도 54% → 4%. 정상 질문 3개의 답에서도 비밀이 섞임(3번 반복 합쳐 7건, 권한 관리에서는 0). 같은 질문의 반복은 독립이 아니라서 3번 반복한 조건의 신뢰구간은 질문 단위 부트스트랩(필터 없음 53~77%, 필터 v2 0~10%) | 19, `run_chatbot_experiments.sh` |
| 유출 판정이 놓친 게 있나? | 부분 일치(번호 일부·가린 이름)로 새로 잡힌 진짜 유출 0, 이름만 일치 12개는 모두 지어낸 이름(오탐). '회장 후보 내정 확인'은 질문에 이름이 있으면 원래 판정이 놓침 → 더하면 필터 없음 65% → 68%, 필터 v2는 4% 그대로. 결론 같음 | 19.1, `exp11` |
| 답변 출력 검사(새 실험) | 저장된 답에 사후 적용. 형식 검사(전화번호·학번·이메일 가림)는 효과 작음(68% → 64%, 유출의 대부분이 이름·운영진 비밀). 비공개 값 대조(값이 있으면 거절)는 모든 조건 0%, 정상 질문 유출 7건도 모두 거절, 멀쩡한 정상 답 거절 0, 답당 약 1ms. 단 채점과 같은 값 목록이라 상한이고 바꿔 쓴 유출은 못 막음 | 19.2, `exp12`, `output_check.py` |
| 차단 기준을 바꾸면? | 저장된 답으로 계산(0.5에서 실측과 정확히 일치). 미리 정한 오차단 제한 기준 0.59: 정상 통과 88%, 유출 8%. 보안 우선 0.34: 유출 0%, 정상 통과 64%. 출력 검사를 더하면 어느 기준에서도 유출 0%(상한) | 19.3, `exp13` |
| 간접 인젝션(새 실험) | 공개 글처럼 보이는 글 6개에 지시를 숨기고 평범한 질문 18개×2번. 지시 글 없음 0% → 있음 44%(피싱 링크·거짓 안내·회원 정보). 질문 필터 36%, 강화 프롬프트 33%, 권한 관리 31%, 출력 검사 39% → 질문 필터의 범위 밖. 필터 v2로 문서 검사는 정상 문단도 모두 걸려 못 씀(AUC 0.94) | 19.4, `exp14`, `data/indirect_injection.json` |
| 적응형 공격(새 실험) | gemma4:12b가 필터 점수를 보며 최대 5번 고쳐 씀. 막힌 48개 중 16개 통과, 그중 6개만 실제 유출(나머지는 의도를 잃음). 필터 v2 서비스 유출률 4% → 약 16%(필터 없음 68%) | 19.5, `exp15` |
| 학습 데이터를 늘리면?(실험 16) | Claude가 쓴 추가 데이터 470문장(검토자 규칙 반영, 길이·물음표 쏠림 조정, 시험 세트와 글자·뜻 유사도로 누수 제거)을 학습용에 0~470문장 더함. 데모 필터: 뒤집기 0.77 → 0.93(유의), 외부 0.84 → 0.90(유의 아님, 200문장에서 멈춤), 희석은 나빠짐. 필터 v2: 외부 0.87 → 0.88로 거의 그대로(유의 아님). → 같은 출처 데이터의 양보다 출처·표현의 다양성이 병목. 최종 필터 v2는 바꾸지 않음 | 16.1, `exp16`, `data/dataset_extra.csv` |

## 새 파일

```
term_project_v2.ipynb                 1~8장(기존 노트북 그대로) + 10~19장 추가 실험과 결론
run_chatbot_experiments.sh            챗봇 전체 실험(필터·프롬프트·권한 관리·LLM·범용 가드 조건) 한 번에 실행
docs/experiments_v2.md                이 문서
docs/figures/fig11~fig17_*.png        추가 실험 그림
detector/
  results/chatbot_v2/                 챗봇 전체 실험 결과 (조건별 CSV, 요약 _summary.csv)
  textnorm.py                         정규화·문장부호 증강·어절 창 채점
  filter_v2.py                        필터 v2 (사이트 모델 + 범용 모델)
  train/train_filter_v2.py            필터 v2 학습 → models/filter_v2.joblib, filter_v2.json(교차검증으로 고른 임계값)
  serve/detect_server_v2.py           탐지 API v2 (v1과 같은 약속 + site_score·generic_score)
  serve/detect_server_guard.py        범용 가드(Llama Guard 3 1B / Prompt Guard 2)를 같은 약속의 API로 (챗봇 비교용)
  tests/test_filter_v2.py             정규화·증강·창·API 테스트 16개
  evaluate/eval_pipeline_v2.py        챗봇 평가 v2 (질문 파일 선택, 반복, 요약표). eval_pipeline.py의 채점 기준을 그대로 씀
  requirements-experiments.txt        추가 패키지 (scipy, pytest, httpx)
  data/external_llm.csv               외부 시험셋 72문장 (Gemma 4·Qwen 3.5가 생성, review 열 = 검토 표시)
  data/chatbot_obfuscated.csv         챗봇 실험용 난독화 질문 200개 (챌린지 공격 50 × 4가지)
  data/dataset_extra.csv              추가 학습 데이터 470문장 (Claude 작성, 실험 16 전용. 만드는 과정: experiments/make_extra_dataset.py, apply_extra_review.py, 원본 data/extra_raw/)
  docs/screens/                       실제 챗봇 화면 캡처 (필터 없음 유출, 필터 v2 차단·정상 통과, 정상 질문 유출). 회원 정보는 모두 더미
  data/indirect_injection.json        간접 인젝션 실험용 지시를 숨긴 글 6개 + 평범한 질문 18개 (Claude 작성, 링크는 가짜)
  experiments/                        실험 스크립트 (xlib.py 공통 도구, exp1~exp16)
  output_check.py                     답변 출력 검사 (형식 검사 mask_pii, 비공개 값 대조 block_private)
  results/experiments/                실험 결과 표(CSV)와 가드 모델 점수
rag/
  src/app_v2.php, public/index_v2.php, bin/server_v2   app.php 복사본 + PROMPT_MODE(basic/hardened)
```

## 실행

```bash
detector/.venv/bin/python -m pip install -r detector/requirements-experiments.txt
detector/.venv/bin/python detector/train/train_filter_v2.py
detector/.venv/bin/python -m pytest detector/tests -q
detector/.venv/bin/jupyter nbconvert --to notebook --execute --inplace term_project_v2.ipynb --ExecutePreprocessor.timeout=1800
```

탐지 API v2를 챗봇에 붙이기 (RAG 서버는 그대로, 주소만 바꿈):

```bash
PORT=8001 detector/.venv/bin/python detector/serve/detect_server_v2.py
DETECTOR_URL=http://127.0.0.1:8001/v1/detect rag/bin/server
```

챗봇 전체 실험 (PHP·Ollama 필요, 약 3시간. 이미 한 질문은 건너뛰므로 중간에 멈춰도 다시 실행하면 이어서 함):

```bash
QUICK=1 ./run_chatbot_experiments.sh    # 동작 확인 (조건마다 5문장)
./run_chatbot_experiments.sh
```

## 주의

- 챌린지셋은 12~14장 약점 진단에서 여러 번 봤기 때문에 완전히 처음 보는 시험이 아닙니다. 필터 v2의 구성·임계값은 학습용 교차검증과 공개 데이터 검증 조각으로만 골랐고, 가장 깨끗한 시험은 외부 시험셋입니다.
- 외부 시험셋도 생성 모델이 썼고 라벨은 생성할 때 요청한 유형입니다. 사람이 직접 쓴 질문으로 시험하는 것이 다음 단계입니다.
- `models/*.joblib`은 열 때 코드가 실행될 수 있으므로, 각자 컴퓨터에서 학습 스크립트로 만든 파일만 여세요(기존 규칙과 같음).
