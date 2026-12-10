#!/usr/bin/env python3
"""허락 파일 감시: company-docs/permits 에 파일이 생기거나 바뀌면 한 줄 찍고 끝남. 실행: python -I tools/session/permit_watch.py --until 18:00 분류: session 조건: 벤치 중 가능
기본 출력: 한 줄 `허락 파일 생김|바뀜: <파일 이름>` rc 0, 끝 시각까지 변화가 없으면 `허락 감시 끝 <HH:MM>` rc 3
README.md 는 안 봄. 끝 시각(--until, 오늘 로컬 HH:MM)은 필수, 이미 지난 시각이면 바로 rc 3, 인자 오류는 rc 2
띄우는 법: Bash run_in_background 로 앞에 timeout 30000 을 붙여 부르고 명령 끝에 #bg-ok. 끝나면 도구가 알림을 보냄
"""
import argparse
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PERMITS = os.path.join(HERE, "..", "..", "company-docs", "permits")


def snapshot(path):
    """README.md 뺀 .md 파일의 이름 -> 수정 시각"""
    try:
        names = [n for n in os.listdir(path) if n.endswith(".md") and n != "README.md"]
    except OSError:
        return {}
    return {n: os.stat(os.path.join(path, n)).st_mtime_ns for n in names}


def change(before, after):
    """처음 본 파일이나 수정 시각이 달라진 파일의 (이름, 생김|바뀜), 없으면 None"""
    for name in sorted(after):
        if name not in before:
            return name, "생김"
        if after[name] != before[name]:
            return name, "바뀜"
    return None


def deadline(hhmm, now=None):
    """오늘 로컬 HH:MM 의 epoch 초"""
    now = now or datetime.now()
    h, m = (int(x) for x in hhmm.split(":"))
    return now.replace(hour=h, minute=m, second=0, microsecond=0).timestamp()


def main(argv=None):
    ap = argparse.ArgumentParser(description="허락 파일 감시, 끝 시각 필수")
    ap.add_argument("--until", required=True, metavar="HH:MM", help="이 시각까지만 봄(오늘 로컬 시각)")
    ap.add_argument("--dir", default=PERMITS, help="감시할 폴더, 기본 company-docs/permits")
    ap.add_argument("--every", type=float, default=5.0, help="확인 간격 초")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        end = deadline(a.until)
    except ValueError:
        sys.exit(f"--until 은 HH:MM 이어야 함: {a.until}")
    before = snapshot(a.dir)
    while time.time() < end:
        got = change(before, snapshot(a.dir))
        if got:
            print(f"허락 파일 {got[1]}: {got[0]}")
            return 0
        time.sleep(a.every)
    print(f"허락 감시 끝 {a.until}")
    return 3


if __name__ == "__main__":
    sys.exit(main())
