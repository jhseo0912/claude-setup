#!/usr/bin/env python3
# 대장 확인: python -I tools/ledger/find.py agent model 로 찾음. Agent 도구 호출의 model 을 보는 검사는 없음
# 안 쓴 까닭: dispatch-next.py 는 Bash 와 PowerShell 훅 모음이라 Agent 도구의 입력을 못 봄
"""Agent 도구를 model 없이 부르면 막는 훅 (PreToolUse, matcher Agent). 실행: python -I tools/hooks/agent-model.py < 이벤트 JSON
막음: tool_input.model 이 비었음. Explore, general-purpose, Plan 같은 내장 종류와 subagent_type 없음도 막음 (정의 모델을 훅이 못 봄).
  막으면 permissionDecision deny 와 이유 한 줄.
통과: model 있음, subagent_type 이 fork, 정의 파일(리포나 사용자 .claude/agents/<종류>.md) 앞머리에 inherit 이 아닌 model: 줄이 있는 종류, 깨진 입력, 읽기 실패, 그 밖 모든 실패.
시험: tools/hooks/agent-model-test.py
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_DIRS = (os.path.join(HERE, "..", "..", ".claude", "agents"), os.path.join(os.path.expanduser("~"), ".claude", "agents"))
REASON = "Agent model 을 정하십시오: 기계 일 haiku, 비교와 정리 조사 sonnet, 설계 판단 opus"
FRONT_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*$", re.S | re.M)
MODEL_RE = re.compile(r"^model:[ \t]*(\S+)", re.M)


def pinned(kind, dirs=AGENT_DIRS):
    """kind 의 정의 파일 앞머리에 부모를 따르지 않는 model 이 박혀 있는지, 앞 폴더의 정의가 이김"""
    if not isinstance(kind, str) or not kind or os.path.basename(kind) != kind or ":" in kind:
        return False
    for d in dirs:
        try:
            with open(os.path.join(d, kind + ".md"), encoding="utf-8-sig", errors="replace") as fh:
                text = fh.read()
        except FileNotFoundError:
            continue
        front = FRONT_RE.match(text)
        model = MODEL_RE.search(front.group(1)) if front else None
        return bool(model) and model.group(1).strip("\"'") != "inherit"
    return False


def blocked(event, dirs=AGENT_DIRS):
    if event.get("tool_name") != "Agent":
        return False
    i = event["tool_input"]
    if str(i.get("model") or "").strip() or i.get("subagent_type") == "fork":
        return False
    return not pinned(i.get("subagent_type"), dirs)


def main():
    try:
        if blocked(json.loads(sys.stdin.buffer.read().decode("utf-8"))):
            out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": REASON}}
            sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
