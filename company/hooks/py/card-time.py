#!/usr/bin/env python3
"""카드 첫 줄 시각 훅 (PreToolUse, mcp__ccd_session_mgmt__send_message 와 SendMessage). 실행: python -I tools/hooks/card-time.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
원본: company-docs/rules/session-protocol.md 카드 형식 "카드에 적는 시각은 그 턴에 date +%T 로 찍은 값".
막음: 본문 첫 줄의 카드 시각(HH:MM:SS 나 HH:MM)이 지금 시각과 2 분 넘게 다를 때. 막으면 permissionDecision deny 와 "date +%T 로 다시 재서 보낸다" 안내.
카드 시각 고르기: 첫 줄을 | 로 갈라 둘째 항목부터 시각으로 시작하는 항목이 있으면 그 시각. 없으면 첫 줄에서 처음 나오는 시각(괄호 안, 앞이 "~" 나 "대표", 뒤가 "~" 인 것은 인용이라 건너뜀).
  본문 둘째 줄부터와 제목 항목의 시각(예정, 인용)은 안 본다. 시각이 없으면 통과.
비교: HH:MM 만 적으면 그 분 전체(HH:MM:00 부터 HH:MM:59)와 지금의 거리를 잰다. 어제와 오늘 두 날짜 중 가까운 쪽으로 재서 자정을 넘겨도 맞는다.
시험용: 환경 변수 CARD_TIME_NOW(ISO 시각)가 있으면 지금 대신 쓴다. 실패와 깨진 JSON 은 rc 0 무출력으로 통과.
"""

import datetime
import json
import os
import re
import sys

CARD_TOOLS = ("mcp__ccd_session_mgmt__send_message", "SendMessage")
LIMIT_S = 120
TM = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?::(\d{2}))?(?![\d:])")
SEG_HEAD = re.compile(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?(?![\d:])")


def now():
    v = os.environ.get("CARD_TIME_NOW")
    if v:
        try:
            return datetime.datetime.fromisoformat(v)
        except ValueError:
            pass
    return datetime.datetime.now()


def valid(h, m, s):
    return 0 <= h <= 23 and 0 <= m <= 59 and (s is None or 0 <= s <= 59)


def header_time(first_line):
    """첫 줄에서 카드 시각 (시, 분, 초 또는 None) 을 고른다. 없으면 None."""
    for seg in first_line.split("|")[1:]:
        m = SEG_HEAD.match(seg)
        if m and valid(int(m[1]), int(m[2]), int(m[3]) if m[3] else None):
            return int(m[1]), int(m[2]), int(m[3]) if m[3] else None
    for m in TM.finditer(first_line):
        before, after = first_line[:m.start()], first_line[m.end():]
        if before.count("(") > before.count(")") or before.rstrip().endswith(("~", "대표")) or after.lstrip().startswith("~"):
            continue
        if valid(int(m[1]), int(m[2]), int(m[3]) if m[3] else None):
            return int(m[1]), int(m[2]), int(m[3]) if m[3] else None
    return None


def gap_seconds(t, at):
    """카드 시각 t=(시,분,초|None) 와 지금 at 의 거리(초). 분만 적었으면 그 분 구간과의 거리. 어제, 오늘, 내일 중 가까운 쪽."""
    h, mi, s = t
    best = None
    for dd in (-1, 0, 1):
        base = datetime.datetime.combine(at.date() + datetime.timedelta(days=dd), datetime.time(h, mi, s or 0))
        lo, hi = base, base + datetime.timedelta(seconds=0 if s is not None else 59)
        d = 0.0 if lo <= at <= hi else min(abs((at - lo).total_seconds()), abs((at - hi).total_seconds()))
        best = d if best is None else min(best, d)
    return best


def problem(message, at=None):
    if not isinstance(message, str):
        return None
    first = next((ln for ln in message.splitlines() if ln.strip()), "")
    t = header_time(first)
    if t is None:
        return None
    at = at or now()
    d = gap_seconds(t, at)
    if d <= LIMIT_S:
        return None
    s = f"{t[0]:02d}:{t[1]:02d}" + (f":{t[2]:02d}" if t[2] is not None else "")
    return f"카드 첫 줄 시각 {s} 이 지금 {at:%H:%M:%S} 와 {d / 60:.1f}분 어긋난다. date +%T 로 다시 재서 보낸다."


def run(event):
    if not isinstance(event, dict) or event.get("tool_name") not in CARD_TOOLS:
        return
    ti = event.get("tool_input")
    if not isinstance(ti, dict):
        return
    why = problem(ti.get("message"))
    if not why:
        return
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                  "permissionDecisionReason": why}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def main():
    try:
        run(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
