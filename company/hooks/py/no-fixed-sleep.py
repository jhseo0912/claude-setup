#!/usr/bin/env python3
"""고정 sleep 막는 훅 (PreToolUse, Bash 와 PowerShell). 실행: python -I tools/hooks/no-fixed-sleep.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
막음: 상수 3초 이상 sleep, Start-Sleep -Seconds 또는 -s 3 이상, -Milliseconds 3000 이상, timeout /t 3 이상. 되풀이(while, for, until) 안은 통과.
막음 둘: 대기가 든 while, until 되풀이에 상한(카운터 비교 -lt 등, (( i < N )), SECONDS, Stopwatch, Get-Date, 감싼 timeout N)이 없을 때. for 되풀이는 횟수가 상한이라 통과.
막으면 permissionDecision deny 와 대신 쓸 waitfor.py 명령을 낸다. 그 밖과 실패, 깨진 JSON 은 rc 0 무출력으로 통과.
"""

import json
import re
import sys

WATCHED = ("Bash", "PowerShell")
LIMIT_SEC = 3.0
LIMIT_MS = 3000
REASON = ("고정 대기 대신 조건 대기: for i in $(seq 1 N); do <조건 명령> && break; sleep 1; done, "
          "또는 timeout <초> <조건 대기 명령>")

SLEEP_RE = re.compile(r"(?<![\w.$/-])sleep\s+(\d+(?:\.\d+)?)(?![\w.])")
PS_SLEEP_RE = re.compile(r"\bStart-Sleep\b\s+(?:-s(?:econds)?\s+)?(\d+(?:\.\d+)?)(?![\w.])", re.IGNORECASE)
PS_MS_RE = re.compile(r"-milli(?:seconds?)?\s+(\d+)(?!\d)", re.IGNORECASE)
TIMEOUT_RE = re.compile(r"\btimeout(?:\.exe)?\s+/t\s+(\d+)(?!\d)", re.IGNORECASE)
LOOP_RE = re.compile(r"\b(?:while|until|for|foreach)\b[^;\n]*?(;\s*do\b|\bdo\b|\{)", re.IGNORECASE)
# 조건 되풀이(while, until) 안 대기는 상한이 있어야 한다. 상한 표지: 카운터 비교, 경과 초, 감싼 timeout
COND_LOOP_RE = re.compile(r"\b(while|until)\b([^;\n{]*?)(;\s*do\b|\bdo\b|\{)", re.IGNORECASE)
ANY_SLEEP_RE = re.compile(r"(?<![\w.$/-])sleep\s+\d|\bStart-Sleep\b", re.IGNORECASE)
BOUND_RE = re.compile(r"-(?:l|g)[te]\b|\(\(.*?[<>]|\bSECONDS\b|Stopwatch|Get-Date|\btimeout\s+-?\w*\s*\d", re.IGNORECASE)
UNBOUNDED_REASON = ("상한 없는 되풀이 대기 대신: for i in $(seq 1 N); do <조건 명령> && break; sleep 1; done, "
                    "또는 timeout <초> 로 감싼 되풀이")


def in_loop(cmd, pos):
    """pos 앞에서 아직 닫히지 않은 되풀이 블록이 있는지 본다."""
    starts = list(LOOP_RE.finditer(cmd, 0, pos))
    if not starts:
        return False
    last = starts[-1]
    tail = re.sub(r"\"[^\"]*\"|'[^']*'", "", cmd[last.end():pos])   # grep -q "done rc" 의 done 은 닫힘이 아님
    if last.group(1) == "{":
        depth = 1 + tail.count("{") - tail.count("}")
        return depth > 0
    return not re.search(r"\bdone\b", tail)


def find_violation(cmd):
    """막을 대기가 있으면 True. 되풀이 안 대기는 제외한다."""
    checks = [
        (SLEEP_RE, lambda v: float(v) >= LIMIT_SEC),
        (PS_SLEEP_RE, lambda v: float(v) >= LIMIT_SEC),
        (PS_MS_RE, lambda v: int(v) >= LIMIT_MS),
        (TIMEOUT_RE, lambda v: int(v) >= LIMIT_SEC),
    ]
    for regex, too_long in checks:
        for m in regex.finditer(cmd):
            if too_long(m.group(1)) and not in_loop(cmd, m.start()):
                return True
    return False


def loop_body(cmd, m):
    """조건 되풀이 블록 본문. bash 는 done 까지, 중괄호는 짝 맞는 } 까지."""
    start = m.end()
    if m.group(3) == "{":
        depth = 1
        for i in range(start, len(cmd)):
            depth += {"{": 1, "}": -1}.get(cmd[i], 0)
            if depth == 0:
                return cmd[start:i]
        return cmd[start:]
    d = re.search(r"\bdone\b", cmd[start:])
    return cmd[start:start + d.start()] if d else cmd[start:]


def find_unbounded(cmd):
    """대기가 든 while, until 되풀이에 상한 표지가 없으면 True. 앞에서 timeout 으로 감싸면 통과."""
    for m in COND_LOOP_RE.finditer(cmd):
        body = loop_body(cmd, m)
        if not ANY_SLEEP_RE.search(body):
            continue
        if BOUND_RE.search(m.group(2)) or BOUND_RE.search(body) or BOUND_RE.search(cmd[:m.start()]):
            continue
        return True
    return False


def run(event):
    if not isinstance(event, dict) or event.get("tool_name") not in WATCHED:
        return
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    cmd = tool_input.get("command")
    if not isinstance(cmd, str) or not cmd:
        return
    if find_violation(cmd):
        reason = REASON
    elif find_unbounded(cmd):
        reason = UNBOUNDED_REASON
    else:
        return
    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        run(event)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
