#!/usr/bin/env python3
"""쓰지 않는 말 훅 (PreToolUse: mcp__ccd_session_mgmt__send_message 와 SendMessage 카드, Stop: 대표에게 하는 답). 실행: python -I tools/hooks/banned-words.py < 이벤트 JSON (설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
원본: ~/.claude/CLAUDE.md 의 "- 쓰지 않는 말: a, b, ..." 줄과 "- 바꿔 쓰는 말: a은 x, b는 y" 줄. 낱말은 이 훅에 적지 않고 매번 거기서 읽는다.
  경로: USERPROFILE 기준(bash 의 HOME 은 다른 곳). 시험은 환경 변수 BANNED_WORDS_FILE 로 파일을 바꾼다.
막음: 카드 본문이나 Stop 때 마지막 도구 호출 뒤 채팅 글에 목록 낱말이 있으면 막고, 걸린 낱말과 바꿔 쓸 말 한 줄을 돌려줌.
낱말 경계: 앞 글자가 한글이면 다른 낱말이라 통과(첫걸음, 앞머리). 뒤는 한글이 없거나 조사(은 는 이 가 을 를 의 에 로 으로 도 와 과 만 부터 까지 마다 씩 별)로 시작할 때만 걸림(머리말, 걸음마는 통과). 목록 낱말이 "~" 로 시작하면 경계 없이 그 말이 든 글을 찾음.
  따옴표(큰, 작은, 낫표)와 백틱 안은 보지 않음(대표 말이나 낱말 자체를 옮겨 적는 글).
통과: 목록 파일이 없거나 줄이 없음, Stop 의 stop_hook_active 가 true, transcript 를 못 읽음, 깨진 JSON, 그 밖 모든 실패(rc 0 무출력).
"""
import importlib.util
import json
import os
import re
import sys

CARD_TOOLS = ("mcp__ccd_session_mgmt__send_message", "SendMessage")
BAN_RE = re.compile(r"^\s*-\s*쓰지 않는 말\s*:\s*(.+)$", re.M)
SWAP_RE = re.compile(r"^\s*-\s*바꿔 쓰는 말\s*:\s*(.+)$", re.M)
SWAP_ITEM_RE = re.compile(r"^(\S+?)(?:은|는)\s+(.+)$")
QUOTED_RE = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|(?<!\w)'[^'\n]*'(?!\w)|‘[^’\n]*’|「[^」\n]*」|`[^`\n]*`")
PARTICLE = "은|는|이|가|을|를|의|에|로|으로|도|와|과|만|부터|까지|마다|씩|별"


def words_file():
    env = os.environ.get("BANNED_WORDS_FILE")
    if env:
        return env
    return os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), ".claude", "CLAUDE.md")


def load_words(path):
    """({낱말: 바꿔 쓸 말 또는 ''}) 파일이 없거나 줄이 없으면 빈 사전"""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return {}
    m = BAN_RE.search(text)
    if not m:
        return {}
    words = {w.strip(): "" for w in m.group(1).split(",") if w.strip()}
    s = SWAP_RE.search(text)
    if s:
        for item in s.group(1).split(", "):
            mm = SWAP_ITEM_RE.match(item.strip())
            if mm:
                key = mm.group(1)
                for w in words:
                    if w.lstrip("~") == key:
                        words[w] = mm.group(2).strip()
    return words


def pattern_of(word):
    if word.startswith("~"):
        return re.compile(re.escape(word[1:]))
    return re.compile(r"(?<![가-힣])" + re.escape(word) + r"(?:(?![가-힣])|(?=(?:" + PARTICLE + r")))")


def found(text, words):
    """글에 든 목록 낱말, 순서대로"""
    if not isinstance(text, str) or not words:
        return []
    text = QUOTED_RE.sub("", text)
    return [w for w in words if pattern_of(w).search(text)]


def reason(hits, words):
    parts = []
    for w in hits:
        swap = words[w]
        parts.append(f"'{w.lstrip('~')}'" + (f" 은 {swap}" if swap else ""))
    return "쓰지 않는 말이 있다: " + ", ".join(parts) + ". CLAUDE.md '쓰지 않는 말' 목록 낱말을 평범한 한국어로 바꿔 다시 쓴다"


def load_monologue():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "monologue-len.py")
    spec = importlib.util.spec_from_file_location("hook_monologue_len", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stop_text(ev):
    """이 턴의 마지막 도구 호출 뒤 채팅 글, 못 읽으면 ''"""
    path = ev.get("transcript_path")
    if not path or not os.path.isfile(path):
        return ""
    mono = load_monologue()
    entries, _whole = mono.load_tail(path, 4 << 20)
    for i in range(len(entries) - 1, -1, -1):
        if mono.kind_of(entries[i]):
            return mono.last_output(entries, i, len(entries))
    return ""


def run(ev):
    if not isinstance(ev, dict):
        return
    words = load_words(words_file())
    if not words:
        return
    if ev.get("hook_event_name") == "Stop" or "transcript_path" in ev and "tool_name" not in ev:
        if ev.get("stop_hook_active"):
            return
        hits = found(stop_text(ev), words)
        if hits:
            sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": reason(hits, words)}, ensure_ascii=False).encode("utf-8"))
        return
    if ev.get("tool_name") not in CARD_TOOLS:
        return
    ti = ev.get("tool_input")
    hits = found(ti.get("message") if isinstance(ti, dict) else None, words)
    if hits:
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": reason(hits, words)}}
        sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def main():
    try:
        run(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
