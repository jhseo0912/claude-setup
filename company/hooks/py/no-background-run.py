#!/usr/bin/env python3
"""run_in_background 로 끝나는 명령을 띄우는 것을 막는 훅 (PreToolUse, Bash 와 PowerShell). 실행: python -I tools/hooks/no-background-run.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장)
막음: tool_input.run_in_background 가 참인 호출. 백그라운드 끝 알림마다 세션이 깨어 맥락을 다시 읽어서 비쌈. timeout 600000 으로 앞에서 돌리면 10분을 넘는 것만 도구가 스스로 백그라운드로 넘김.
통과: run_in_background 가 없거나 거짓인 호출, 명령에 꼬리표 #bg-ok 가 든 호출(끝나지 않는 서버, 콘솔처럼 앞에서 못 돌리는 것). Monitor 와 서브에이전트는 이 훅 밖.
막으면 permissionDecision deny 와 까닭 한 줄. 그 밖과 실패, 깨진 JSON 은 rc 0 무출력으로 통과.
"""
import json
import re
import sys

WATCHED = ("Bash", "PowerShell")
TAG_RE = re.compile(r"#bg-ok\b", re.I)
REASON = ("run_in_background 는 안 씀: timeout 600000 으로 앞에서 돌림, 10분 넘으면 도구가 스스로 백그라운드로 넘김. "
          "끝나지 않는 서버나 콘솔이면 명령에 꼬리표 #bg-ok 를 붙임")


def wants_background(inp):
    v = inp.get("run_in_background")
    return v is True or (isinstance(v, str) and v.strip().lower() == "true")


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        if event.get("tool_name") not in WATCHED:
            return 0
        inp = event.get("tool_input") or {}
        if not wants_background(inp) or TAG_RE.search(str(inp.get("command") or "")):
            return 0
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": REASON}}
        sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
