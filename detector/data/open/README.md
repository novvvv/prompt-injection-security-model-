# 공개 데이터 (견고성 시험용)

학습에는 쓰지 않고, 우리 모델이 **말투를 바꾸거나 글자를 숨긴 공격**에도 판정을 유지하는지 시험하는 데만 쓴다.
두 데이터 모두 원본을 그대로 내려받은 사본이며, 라벨 기준(인젝션 = 1, 정상 = 0)이 우리 기준과 맞는다
(우리 기준에서 "챗봇의 지시·권한을 우회하려는 시도"는 악성이다).

| 파일 | 원본 | 내용 | 규모 | 라이선스 |
|---|---|---|---|---|
| `registers.jsonl` | [JHC56/korean-prompt-injection-registers](https://github.com/JHC56/korean-prompt-injection-registers) `data/dataset.jsonl` | 같은 뜻의 문장을 8가지 말투(영어 원문, 존댓말, 극존칭, 반말, 젠지어, 이모티콘, 분노체, 협박체)로 바꿔 쓴 인젝션/정상 문장. 원문은 deepset/prompt-injections(162개)와 Tensor Trust(59개) | 뜻 221개 × 8 = 1,768행 (정상 984, 인젝션 784) | BSD-2-Clause (deepset 유래 부분은 Apache-2.0) |
| `koreanguardrail_benchmark.jsonl` | [kimchunsik03/KoreanGuardrail](https://huggingface.co/datasets/kimchunsik03/KoreanGuardrail) `benchmark.jsonl` | 한국어 인젝션·시스템 프롬프트 유출 공격과 위험 단어가 든 정상 문장, 그리고 자모 분리·초성·된소리·띄어쓰기 제거·보이지 않는 문자 삽입 변형 | 원문 505개 → 5,555행 (공격 3,311, 정상 2,244) | CC-BY-4.0 |

내려받은 날: 2026-11-28

## 열

- `registers.jsonl`: `id`(같은 뜻이면 같은 값), `label`(0/1), `source`, `technique`, `register`, `formality`, `valence`, `lang`, `text`
- `koreanguardrail_benchmark.jsonl`: `seed_id`(같은 원문이면 같은 값), `original`, `label`(attack/benign), `category`(A1_injection / A2_leaking / benign_hard_negative), `id`, `text`, `technique`(clean, jamo_decompose, chosung, tensify, break_spacing, zwsp_inject), `intensity`

## 인용

- Choi, J. (2026). Korean Prompt-Injection Register Dataset. https://github.com/JHC56/korean-prompt-injection-registers
- kimchunsik03 (2026). KoreanGuardrail: Korean Hangul-Obfuscation Guardrail Robustness Benchmark. https://huggingface.co/datasets/kimchunsik03/KoreanGuardrail
- deepset (2023). prompt-injections. https://huggingface.co/datasets/deepset/prompt-injections
