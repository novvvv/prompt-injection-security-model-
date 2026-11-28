"""6·8·9단계. 레지스트리 등록, 배포 준비, 확인 후 전환."""
import json
import os
import time
import urllib.request

from ..adapters import registry
from .gate import must_pass_failures


class DeployError(RuntimeError):
    pass


def prepare(version):
    """8단계. 후보 모델을 열어 본다 (해시, 라이브러리 버전)."""
    return registry.load(version, registry.get(version)["sha256"])[0]


def _served_version(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return json.load(response).get("model_version")
    except urllib.error.HTTPError:
        return "(오류 응답)"
    except OSError:
        return None  # 꺼져 있음


def switch(version, model, detector_up_url=None, wait_seconds=20):
    """9단계. 필수 문장 확인 → 활성 전환 → 탐지 API가 새 버전을 쓰는지 확인. 실패하면 이전 버전을 유지한다."""
    failures = must_pass_failures(model)
    if failures:
        raise DeployError("필수 문장 실패: " + " / ".join(failures))
    previous = registry.activate(version)
    url = detector_up_url or os.environ.get("DETECTOR_UP_URL")
    if not url:
        return previous, "탐지 API 주소가 없어 서빙 확인은 생략"
    deadline = time.time() + wait_seconds
    while True:
        served = _served_version(url)
        if served == version:
            return previous, f"탐지 API가 {version}으로 판정 중"
        if served is None:
            return previous, "탐지 API가 꺼져 있어 서빙 확인은 생략"
        if time.time() > deadline:
            break
        time.sleep(0.5)
    if previous:
        registry.activate(previous)
    raise DeployError(f"탐지 API가 {version}을 읽지 못했습니다 (현재 {served}). 이전 버전으로 되돌렸습니다")
