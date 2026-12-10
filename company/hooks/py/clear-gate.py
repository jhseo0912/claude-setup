#!/usr/bin/env python3
# 대장 확인: clear gate
# 안 쓴 까닭: 세션 비우기 앞 검사 훅이고 같은 일을 하는 도구가 대장에 없음
"""비우기 앞 검사 훅 (PreToolUse, matcher mcp__ccd_session_mgmt__clear_session). 실행: python -I tools/hooks/clear-gate.py (stdin JSON, 연결은 그룹장)
막음: 비울 세션의 압축 문서가 없거나, 자기 비움은 5 분, 남 비움은 25 분 넘게 안 바뀌었을 때. permissionDecision deny 와 까닭 한 줄.
통과: 기준 안에 압축 문서를 고친 세션, roster 밖 id, 깨진 입력(rc 0 무출력).
"""
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FRESH_SEC = 300          # 자기 비움: 압축 문서 5 분 안
FRESH_OTHER_SEC = 1500   # 남 비움(팀장이 팀원을 비움): 압축 문서 25 분 안


def load_clear():
    spec = importlib.util.spec_from_file_location("after_clear", os.path.join(os.path.dirname(os.path.abspath(__file__)), "after-clear.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def why_blocked(target, event):
    mod = load_clear()
    rows = mod.roster()
    if target == "self":    # 자기 자신을 비움: 이벤트를 보낸 세션이 대상
        row = mod.find_row(event, rows)
    else:
        row = next((r for r in rows if r["id"] == target), None)
    if row is None:
        return ""
    cp = mod.compact_path(row)       # 압축 문서가 limit 안에 고쳐졌는지만 봄
    rel_c = os.path.relpath(cp, ROOT).replace(os.sep, "/")
    if not os.path.isfile(cp):
        return f"압축 문서 {rel_c} 가 없다. 압축 문서를 쓴 뒤 비운다"
    limit = FRESH_SEC if target == "self" else FRESH_OTHER_SEC
    age = time.time() - os.path.getmtime(cp)
    if age > limit:
        return f"압축 문서 {rel_c} 가 {age / 60:.0f} 분 전 것이다({limit // 60} 분 안이어야 함). 압축 문서를 새로 덮어쓴 뒤 비운다"
    return ""


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        ti = event.get("tool_input") or {}
        target = ti.get("session_id") or ti.get("id") or ""
        why = why_blocked(target, event) if target else ""
    except Exception:
        return 0
    if why:
        sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
