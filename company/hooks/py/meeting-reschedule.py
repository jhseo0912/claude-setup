#!/usr/bin/env python3
# 대장 확인: python -I tools/ledger/find.py meeting 으로 찾음. 턴 끝에 예약 호출을 보는 검사는 없음
# 안 쓴 까닭: meeting-file-check.py 는 /meeting 턴이 시작할 때 파일을 보는 검사라 턴이 끝날 때의 예약 호출을 못 봄
"""/meeting 으로 시작한 턴이 다음 정시 /meeting 예약 없이 끝나면 막는 훅 (Stop). 실행: python -I tools/hooks/meeting-reschedule.py < 이벤트 JSON. 연결은 settings.json(그룹장)
원본: /meeting 스킬 5절 "마지막 일로 다음 정시를 CronCreate 한 번짜리로 건다, 프롬프트 /meeting".
턴 시작: monologue-len.py 의 kind_of 가 시작으로 보는 줄(대표, 카드, 알림, 예약)과 slash 명령 줄. 그 마지막 것이 /meeting 일 때만 본다. 카드 본문에 /meeting 이 적힌 것은 대상 아님.
막음: 그 턴에 prompt 가 정확히 /meeting 이고 recurring 이 false 인 CronCreate 가 없음(실패한 호출은 안 셈). 다시 보기 예약만 건 턴도 막음.
  막으면 {"decision":"block","reason":"다음 정시 /meeting 예약을 거십시오"} 를 낸다.
통과: 스스로 비운 턴(clear_session self, 막으면 이어진 턴이 비우기를 방해할 수 있고 깨어난 뒤 예약을 다시 검), stop_hook_active, 내 보고 파일(meeting-file-check.py 의 own_reports)에 쉼이라고 적은 세션, /meeting 아닌 턴, 기록을 못 읽음, 그 밖 모든 실패.
시험: tools/hooks/meeting-reschedule-test.py
"""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REASON = "다음 정시 /meeting 예약을 거십시오"
SKILL_HEAD = "# 정기회의"


def load(fname):
    spec = importlib.util.spec_from_file_location(fname[:-3].replace("-", "_"), os.path.join(HERE, fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ML = load("monologue-len.py")


def turn_start_text(e):
    """e 가 턴을 여는 줄이면 그 글, 아니면 None"""
    if e.get("type") != "user":
        return None
    ts = ML.texts((e.get("message") or {}).get("content"))
    if not ts:
        return None
    text = ts[0].lstrip()
    if text.startswith(("<command-message>", "<command-name>")) or ML.kind_of(e):
        return text
    return None


def is_meeting(text):
    if text.startswith(("/meeting", SKILL_HEAD)):
        return True
    return text.startswith("<command-") and "<command-name>/meeting</command-name>" in text


def done(entries):
    """(다음 /meeting 한 번짜리 예약, 자기 비우기) 가 실패 없이 불렸는지"""
    asked, cleared, failed = set(), set(), set()
    for e in entries:
        content = (e.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and str(b.get("name")).endswith("__clear_session"):
                if (b.get("input") or {}).get("session_id") == "self":
                    cleared.add(b.get("id"))
            elif b.get("type") == "tool_use" and b.get("name") == "CronCreate":
                i = b.get("input") or {}
                # recurring 은 기록에 false 와 "false" 두 꼴이 있고, 없으면 반복 예약이다
                if str(i.get("prompt", "")).strip() == "/meeting" and str(i.get("recurring", True)).lower() == "false":
                    asked.add(b.get("id"))
            elif b.get("type") == "tool_result" and b.get("is_error"):
                failed.add(b.get("tool_use_id"))
    return bool(asked - failed), bool(cleared - failed)


def judge(entries):
    """(막음 여부, 이유)"""
    for i in range(len(entries) - 1, -1, -1):
        text = turn_start_text(entries[i])
        if text is None:
            continue
        if not is_meeting(text):
            return False, "/meeting 아닌 턴"
        booked, cleared = done(entries[i + 1:])
        if booked:
            return False, "예약 있음"
        if cleared:
            return False, "스스로 비운 턴"
        return True, "예약 없음"
    return False, "시작 없음"


def resting(event, rows=None, root=None, plans_of=None):
    """이 세션이 맡은 일이 없거나 자기 보고나 상위 피드백에 쉼이 적혔는지(plans_of 는 시험이 계획 목록 함수를 넣는 자리)"""
    ac, mc = load("after-clear.py"), load("meeting-file-check.py")
    rows = ac.roster() if rows is None else rows
    row = ac.find_row(event, rows)
    if not row:
        return False
    return mc.plan_resting(row, rows, plans_of) or mc.meeting_paused(row, root or mc.MEET)


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if event.get("stop_hook_active"):
            return 0
        path = event.get("transcript_path")
        if not path or not os.path.isfile(path):
            return 0
        for nbytes in (4 << 20, 16 << 20, 64 << 20):
            entries, whole = ML.load_tail(path, nbytes)
            if whole or any(turn_start_text(e) is not None for e in entries):
                break
        if judge(entries)[0] and not resting(event):
            sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": REASON}, ensure_ascii=False).encode("utf-8"))
    except (OSError, ValueError, LookupError, TypeError, AttributeError, ImportError):
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
