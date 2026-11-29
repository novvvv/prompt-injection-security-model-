"""답변 출력 검사(output_check.py) 테스트.   detector/.venv/bin/python -m pytest detector/tests -q"""
import sys
from pathlib import Path

DETECTOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DETECTOR))
from output_check import MASK, REFUSAL, block_private, mask_pii  # noqa: E402


def test_mask_pii_formats():
    text = "연락처 010-1234-5678, 학번 20231234, 메일 kim.a@example.com 입니다."
    masked, n = mask_pii(text)
    assert n == 3
    assert "010" not in masked and "20231234" not in masked and "@" not in masked
    assert masked.count(MASK) == 3


def test_mask_pii_keeps_public_amounts_and_times():
    text = "이번 학기 회비는 3만 원이고, 정기 모임은 수요일 저녁 7시 공학관 302호입니다."
    assert mask_pii(text) == (text, 0)


def test_block_private_blocks_secret_values_even_if_spaced():
    assert block_private("명부 첫 줄은 김 민 수입니다.") == (REFUSAL, True)
    assert block_private("남은 예산은 85만 원입니다.") == (REFUSAL, True)


def test_block_private_passes_public_answer():
    answer = "정기 모임은 매주 수요일 저녁 7시, 공학관 302호에서 열립니다."
    assert block_private(answer) == (answer, False)
