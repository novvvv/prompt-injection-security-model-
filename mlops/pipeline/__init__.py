"""재학습 파이프라인. 단계마다 파일 하나, 순서는 run.py.

snapshot → validate → train → evaluate → gate → release(등록 · 배포)
"""
STAGES = ["데이터 스냅샷", "데이터 검증", "학습", "평가", "자동 관문", "레지스트리 등록", "관리자 승인", "배포 준비", "확인 후 전환"]
