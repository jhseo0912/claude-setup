#!/usr/bin/env python3
# 대장 확인: python -I tools/ledger/find.py 허락 으로 찾음. 턴 끝 글의 허락 기다림을 보는 검사는 없음
# 안 쓴 까닭: meeting-reschedule.py 는 /meeting 턴의 예약만 보고, banned-words.py 는 글 낱말만 봄
"""허락 파일을 기다린다며 끝나는 팀원 턴을 막는 훅 (Stop). 실행: python -I tools/hooks/permit-wait.py < 이벤트 JSON. 연결은 settings.json(그룹장) 분류: hooks 조건: 벤치 중 가능
원본: company-docs/work/20261210/permit-wait-hook.md. 팀원이 이미 와 있는 허락을 모르고 멈추는 일을 막음.
대상: 보내는 쪽이 명부에서 팀원이나 인턴인 세션의 턴 끝 글(마지막 assistant 글)이 `허락 대기`, `허락 파일 기다림`, `허락 파일 전에는` 꼴일 때.
막음 하나: 오늘 날짜(YYYYMMDD) 허락 파일이 company-docs/permits 에 있음, 이유에 파일 목록과 "범위는 파일에서 확인".
막음 둘: 오늘 파일이 없고 이번 턴에 tools/session/permit_watch.py 를 run_in_background 로 띄우지 않음, 이유에 띄울 명령.
통과: 기다림 글이 아닌 턴, 감시를 띄운 턴, stop_hook_active(한 번 막은 뒤의 멈춤), 팀장 이상 세션, 기록을 못 읽음, 그 밖 모든 실패.
막으면 {"decision":"block","reason":...} 를 낸다. 시험: tools/hooks/permit-wait-test.py
"""
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PERMITS = os.path.join(HERE, "..", "..", "company-docs", "permits")
WAIT_RE = re.compile(r"허락(?:\s*파일)?\s*(?:대기|기다림|기다리|전에는|이\s*오|오기\s*전|도착\s*전)")
GRADES = ("팀원", "인턴")
WATCH = "tools/session/permit_watch.py"
HAVE = "오늘 허락 파일이 이미 있음: {names}. 범위는 파일에서 확인하고 이어서 일하십시오"
NONE = "오늘 허락 파일이 아직 없음. 허락 파일 감시를 거십시오: Bash run_in_background 로 `timeout 30000 python -I " + WATCH + " --until {until}` 를 돌리고 명령 끝에 #bg-ok 를 붙임. 파일이 생기면 알림이 옵니다"


def load(fname):
    spec = importlib.util.spec_from_file_location(fname[:-3].replace("-", "_"), os.path.join(HERE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def final_text(turn):
    """턴의 마지막 assistant 글, 없으면 ''"""
    for e in reversed(turn):
        if e.get("type") == "assistant":
            c = (e.get("message") or {}).get("content")
            tx = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"] if isinstance(c, list) else []
            if any(t.strip() for t in tx):
                return "\n".join(tx)
    return ""


def watch_started(turn):
    """이번 턴에 허락 감시를 run_in_background 로 띄웠는가"""
    for e in turn:
        c = (e.get("message") or {}).get("content") if e.get("type") == "assistant" else None
        for b in c if isinstance(c, list) else []:
            i = b.get("input") or {} if isinstance(b, dict) else {}
            if isinstance(b, dict) and b.get("type") == "tool_use" and WATCH in str(i.get("command", "")) and i.get("run_in_background"):
                return True
    return False


def today_files(today, permits=PERMITS):
    try:
        return sorted(n for n in os.listdir(permits) if n.startswith(today + "-") and n.endswith(".md"))
    except OSError:
        return []


def judge(entries, today, permits=PERMITS, until="18:00"):
    """(막을 이유, 판정 한 줄). 막지 않으면 이유는 ''"""
    mr = load("meeting-reschedule.py")
    for i in range(len(entries) - 1, -1, -1):
        if mr.turn_start_text(entries[i]) is None:
            continue
        turn = entries[i + 1:]
        if not WAIT_RE.search(final_text(turn)):
            return "", "허락 기다림 아님"
        files = today_files(today, permits)
        if files:
            return HAVE.format(names=", ".join(files)), "오늘 허락 파일 있음"
        if watch_started(turn):
            return "", "감시 띄움"
        return NONE.format(until=until), "감시 없음"
    return "", "시작 없음"


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if event.get("stop_hook_active"):
            return 0
        path = event.get("transcript_path")
        if not path or not os.path.isfile(path):
            return 0
        ac = load("after-clear.py")
        me = ac.find_row(event, ac.roster())
        if not me or me["급"] not in GRADES:
            return 0
        ml = load("monologue-len.py")
        mr = load("meeting-reschedule.py")
        for nbytes in (4 << 20, 16 << 20, 64 << 20):
            entries, whole = ml.load_tail(path, nbytes)
            if whole or any(mr.turn_start_text(e) is not None for e in entries):
                break
        now = datetime.now()
        until = min(now + timedelta(hours=3), now.replace(hour=23, minute=59)).strftime("%H:%M")   # 감시 끝 시각 제안: 3시간 뒤, 오늘 밤 안
        reason, _ = judge(entries, now.strftime("%Y%m%d"), until=until)
        if reason:
            sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False).encode("utf-8"))
    except (OSError, ValueError, LookupError, TypeError, AttributeError, ImportError):
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
