#!/usr/bin/env python3
# 대장 확인: python -I tools/ledger/find.py monologue 로 찾음. 실사용 tools/hooks/monologue-len.py 의 시험 사본(next 파일)이라 새 도구 아님
# 안 쓴 까닭: 같은 훅을 고치는 일이라 새로 쓰지 않음. 시험 통과 뒤 tools/hooks/monologue-len.py 에 덮어쓴다
"""카드나 예약으로 시작한 턴의 마지막 채팅 출력이 80자를 넘으면 막는 훅 (Stop). 실행: python -I tools/hooks/monologue-len.py < 이벤트 JSON
원본: CLAUDE.md 말하기 절. 카드나 알림으로 시작한 턴의 채팅은 혼잣말 한 줄(30자 안팎)이고, 대표가 직접 말한 턴과 그 뒤 3턴은 길게 답한다.
막음 하나: 턴 시작이 카드(cross-session-message 가 든 입력, origin peer) 나 예약(첫머리 [예약]) 이고, 마지막 도구 호출 뒤 채팅 출력이 80자를 넘고, 대표에게 묻는 줄이 아닐 때.
  막으면 {"decision":"block","reason":"혼잣말 한 줄 30자 안팎으로"} 를 낸다.
통과: stop_hook_active 가 true, 턴 시작이 대표(origin human, 또는 출처 표시 없는 사람 글)이거나 그 뒤 3턴 안, 출력이 80자 이하, 출력에 대표와 (물음표 또는 결정 또는 승인)이 같이 있음, 출력에 습니다체 물음(니까?)이나 십시오가 있음(대표 낱말 없어도), transcript 를 못 읽음, 그 밖 모든 실패.
턴 시작 = 기록(jsonl)의 user 줄 중 글이 있는 것 가운데 origin 이 peer, human, task-notification 이거나 글에 cross-session-message 가 있거나 첫머리가 [예약] 인 것. 도구 결과만 든 user 줄은 시작이 아니다.
시험: tools/hooks/monologue-len-cases.json, 돌리는 곳: tools/hooks/monologue-replay.py
"""
import json
import os
import re
import sys

LIMIT = 80
REASON = "혼잣말 한 줄 30자 안팎으로"
SYSTEM_HEAD = ("<system-reminder", "<task-notification", "[예약]", "Another Claude session", "This session is being",
               "[SYSTEM", "<command", "<local-command", "Caveat", "<user-prompt-submit-hook", "[Image:")
ASK_RE = re.compile(r"[?？]|결정|승인")
HONOR_RE = re.compile(r"니까\s*[?？]|십시오")   # 혼잣말은 메모체라 습니다체 물음은 사람에게 묻는 글이다


def texts(content):
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return []


def kind_of(e):
    """user 줄의 시작 종류: human, card, sched, notify, None(시작 아님)"""
    if e.get("type") != "user":
        return None
    ts = texts((e.get("message") or {}).get("content"))
    if not ts:
        return None
    joined = "\n".join(ts)
    org = e.get("origin") or {}
    k = org.get("kind") if isinstance(org, dict) else None
    if k == "human":
        return "human"
    if k == "peer" or "<cross-session-message" in joined:
        return "card"
    if k == "task-notification" or ts[0].lstrip().startswith("<task-notification"):
        return "notify"
    if ts[0].lstrip().startswith("[예약]"):
        return "sched"
    if k is None and not e.get("isMeta") and not ts[0].lstrip().startswith(SYSTEM_HEAD):
        return "human"
    return None


def last_output(entries, start, end):
    """start 줄 뒤 end 까지, 마지막 도구 호출 뒤의 assistant 글"""
    out = []
    for e in entries[start + 1:end]:
        if e.get("type") != "assistant":
            continue
        c = (e.get("message") or {}).get("content")
        if isinstance(c, list):
            for b in c:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    out = []
                elif b.get("type") == "text":
                    out.append(b.get("text", ""))
        elif isinstance(c, str):
            out.append(c)
    return "".join(out).strip()


def judge(entries, end=None):
    """(막음 여부, 이유) end 는 판정할 마지막 줄 다음 위치. 시작이 없으면 (False, '시작 없음')"""
    end = len(entries) if end is None else end
    starts = []
    for i in range(end - 1, -1, -1):
        k = kind_of(entries[i])
        if k:
            starts.append((i, k))
            if len(starts) == 4:
                break
    if not starts:
        return False, "시작 없음"
    i0, k0 = starts[0]
    if k0 not in ("card", "sched"):
        return False, "시작 종류 " + k0
    if any(k == "human" for _, k in starts):
        return False, "대표 턴 뒤 3턴 안"
    out = last_output(entries, i0, end)
    if len(out) <= LIMIT:
        return False, "출력 %d자" % len(out)
    if "대표" in out and ASK_RE.search(out):
        return False, "대표에게 묻는 줄"
    if HONOR_RE.search(out):
        return False, "습니다체 물음"
    return True, "출력 %d자" % len(out)


def load_tail(path, nbytes):
    """파일 끝 nbytes 만 줄 단위로 읽는다. (줄 목록, 파일 전체를 읽었나)"""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        f.seek(max(0, size - nbytes))
        data = f.read()
    whole = size <= nbytes
    lines = data.split(b"\n")
    if not whole:
        lines = lines[1:]
    out = []
    for ln in lines:
        if not ln.strip():
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out, whole


def main():
    try:
        ev = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if ev.get("stop_hook_active"):
            return 0
        path = ev.get("transcript_path")
        if not path or not os.path.isfile(path):
            return 0
        for nbytes in (4 << 20, 16 << 20, 64 << 20):
            entries, whole = load_tail(path, nbytes)
            n_start = sum(1 for e in entries if kind_of(e))
            if whole or n_start >= 4:
                break
        block, why = judge(entries)
        if block:
            sys.stdout.write(json.dumps({"decision": "block", "reason": REASON}))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
