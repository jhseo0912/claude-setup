#!/usr/bin/env python3
# 대장 확인: python -I tools/ledger/find.py side-sessions (UserPromptSubmit 으로 하위 세션 턴 끝 알림을 버리는 훅 없음)
# 안 쓴 까닭: dispatch-next.py 는 PreToolUse 의 Bash 와 PowerShell 훅 모음이라 UserPromptSubmit 의 prompt 항목을 못 봄
"""하위 세션 턴 끝 알림만 든 입력이 이 세션의 턴을 열지 않게 버리는 훅 (UserPromptSubmit). 실행: python -I tools/hooks/drop-side-notes.py (stdin JSON 의 prompt 항목). 연결은 settings.json(그룹장)
입력 꼴(팀장 기록 11-20 13:27): <system-reminder> 블록 여럿(각 "The session ... finished a turn. It reported ..." 또는 "Linked sessions now ...") 뒤에 <side-sessions-event>...</side-sessions-event> 하나.
막음: 위 블록과 태그를 모두 걷어낸 뒤 남는 글이 없고, 걷어낸 것 가운데 "finished a turn" 알림이나 side-sessions-event 가 있을 때. {"decision":"block","reason":...} 를 낸다.
통과: [DONE] [ASK] [REQUEST] 꼬리표가 든 알림, 사람 글, <cross-session-message>, <task-notification>, 그 밖 다른 글이 하나라도 섞인 입력. 빈 입력, 깨진 JSON, 실패는 rc 0 무출력.
시험: tools/hooks/drop-side-notes-cases.json, 돌리는 곳 tools/hooks/drop-side-notes-replay.py
받는 쪽 카드 훅(PRJ 전원): 세션 제목이 "PRJ: "(명부 길은 after-clear.py 와 같음)이고 입력이 다른 세션 카드뿐이며 꼬리표가 모두 [INFO] [FEEDBACK] [NOTICE] [STATUS] 면, 또는 [DONE] 이 섞였어도 받는 쪽 다음 회의 정시(rules/meeting.md 표)가 15분 안이고 그 세션이 회의 쉼이 아니면 턴을 열지 않고 막고 ~/.prj/inbox/<제목에서 "PRJ: " 뺀 이름>.log 에 본문 전체(시각, 보낸 이, 첫 줄, 둘째 줄부터는 탭을 붙여 같은 항목으로 이음). 통과: 회의가 16분 넘게 먼 [DONE], 쉬는 세션의 [DONE], [TASK] [ASK] [SAFETY] [대표 결정], 그 밖 꼬리표, 사람 글, 읽지 못한 꼬리표, PRJ 밖 세션. 시험: tools/hooks/group-gate-test.py
회의 줄: 프롬프트가 /meeting 이면 맥락에 상대 보고와 피드백 파일이 없거나 낡았다는 줄을, 그 밖 턴이면 내 회의가 빠졌다는 줄을 더함(meeting-file-check.py). 시험: tools/hooks/meeting-file-check-test.py
맥락 줄: 막지 않는 입력에서 transcript_path 파일 끝 3 MB 의 마지막 assistant usage(input + cache_read + cache_creation 토큰)를 창 1,000,000 으로 나눠 40 % 넘으면 additionalContext 한 줄. 시험: tools/hooks/ctx-line-test.py
  팀원과 인턴의 받은 계획이 모두 끝났거나 PR 로 넘겨졌고(계획 둘째 줄의 PR 표시) 돌고 있는 백그라운드 명령과 서브에이전트가 0 이면 줄이 "지금 /manual-compact" 로 바뀜. 돌고 있는 수는 기록 끝 3 MB 안에서 시작하고 끝 알림이 없는 것(running_tasks)
  팀장의 /meeting 턴에는 팀원마다 맥락 %와 돌고 있는 것 수 한 줄, 비운 뒤 턴 없는 팀원은 "비움 뒤 턴 없음"(meeting-file-check.py member_loads)
"""
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
MEETING_MD = os.path.join(ROOT, "company-docs", "rules", "meeting.md")
REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
EVENT_RE = re.compile(r"<side-sessions-event>.*?</side-sessions-event>", re.S)
NOTE_RE = re.compile(r"finished a turn|^\s*<system-reminder>\s*Linked sessions now", re.S)
# 꼬리표가 붙은 알림은 팀장이 바로 알아야 하는 것이라 버리지 않는다 (대표 11-20 18:01)
TAG_RE = re.compile(r"\[(DONE|ASK|REQUEST)\]")
REASON = "하위 세션 턴 끝 알림, 상태 파일로 봄"
XS_RE = re.compile(r'<cross-session-message from="([^"]*)" from-name="([^"]*)">\n?(.*?)</cross-session-message>', re.S)
BOILER_RE = re.compile(r"^(Another Claude session sent a message:|This came from another Claude session.*)$", re.M)
QUIET_TAGS = ("INFO", "FEEDBACK", "NOTICE", "STATUS")   # 막음. 통과: TASK ASK SAFETY, 대표 결정, 그 밖(ANSWER REQUEST HR 꼬리표 등). DONE 은 done_quiet 가 가름
NEAR_MIN = 15      # 다음 회의가 이 분 안이면 [DONE] 도 조용히
SLOT_RE = re.compile(r":(\d{2})")
PRJ_PREFIX = "PRJ: "
INBOX_DIR = "~/.prj/inbox"
WINDOW = 1_000_000
LIMIT_PCT = 40
TAIL_BYTES = 3 << 20
TASK_START_RE = re.compile(r"\(ID: ([A-Za-z0-9]+)\)|background with ID: ([A-Za-z0-9]+)")
AGENT_ID_RE = re.compile(r"agentId: ([A-Za-z0-9]+)")
TASK_STOP_RE = re.compile(r"Successfully stopped task: ([A-Za-z0-9]+)")
TASK_ID_RE = re.compile(r"<task-id>([A-Za-z0-9]+)</task-id>")
TASK_STATUS_RE = re.compile(r"<status>(\w+)</status>")
TASK_END_STATUS = ("completed", "failed", "killed", "stopped")
PR_MARK_RE = re.compile(r"PR\s*#?\d+\(\d{1,2}:\d{2}\)")   # 계획 둘째 줄의 PR 낸 표시


def card_tag(body):
    """카드 본문 첫 줄의 꼬리표(대괄호 안 영문자), 없으면 빈 글"""
    first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    m = re.match(r"\[([A-Za-z]+)\]", first)
    return m.group(1) if m else ""


def quiet_cards(prompt, extra=()):
    """입력이 다른 세션 카드뿐이고 꼬리표가 전부 QUIET_TAGS 나 extra 면 [(보낸 이, 본문 줄 목록)], 아니면 None"""
    if not isinstance(prompt, str):
        return None
    cards = XS_RE.findall(prompt)
    if not cards:
        return None
    rest = BOILER_RE.sub("", XS_RE.sub("", prompt))
    if rest.strip():
        return None
    out = []
    for _frm, name, body in cards:
        if card_tag(body) not in QUIET_TAGS + tuple(extra):
            return None
        out.append((name, body.strip().splitlines()))
    return out


def task_cards(prompt):
    """입력에 다른 세션이 보낸 [TASK] 카드가 있으면 True"""
    if not isinstance(prompt, str):
        return False
    return any(card_tag(body) == "TASK" for _frm, _name, body in XS_RE.findall(prompt))


def my_row(event):
    """이 세션의 명부 행, 길은 after-clear.py 의 명부 찾기와 같음, 못 찾으면 None"""
    spec = importlib.util.spec_from_file_location("after_clear", os.path.join(os.path.dirname(os.path.abspath(__file__)), "after-clear.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.find_row(event, mod.roster())


def meeting_lines(event):
    """/meeting 턴이면 상대 파일이 없거나 낡았다는 줄, 그 밖 턴이면 내 회의가 빠졌다는 줄, 팀장에게는 보고와 어긋나게 clear 뒤 대기인 팀원 줄(meeting-file-check.py), 없으면 빈 글"""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("after_clear", os.path.join(here, "after-clear.py"))
    ac = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ac)
    spec = importlib.util.spec_from_file_location("meeting_file_check", os.path.join(here, "meeting-file-check.py"))
    mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc)
    rows = ac.roster()
    row = ac.find_row(event, rows)
    lines = mc.lines_for_event(event, row, rows, task=task_cards(event.get("prompt")))
    idle = mc.idle_line(row, rows, ac.title_of) if row else ""
    loads = mc.member_loads(row, rows, ac.title_of) if row and mc.is_meeting_prompt(event.get("prompt")) else []
    return "\n".join(lines + ([idle] if idle else []) + loads)


def meeting_minutes(row):
    """그 역할이 inbox 를 읽는 회의의 분 집합, 원본 rules/meeting.md 정시 표"""
    grade = "팀원" if row["급"] == "인턴" else row["급"]
    role = row["역할"].split(" (")[0].strip()
    try:
        with open(MEETING_MD, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return set()
    out = set()
    for ln in text.partition("## 주기와 시각")[2].partition("\n## ")[0].splitlines():
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(c) < 3 or c[2].startswith("피드백 확인"):   # 피드백 확인 줄은 inbox 를 안 읽음
            continue
        if grade in [w.strip() for w in c[0].split(",")] or role in [w.strip() for w in c[0].split(",")]:
            out.update(int(m) for m in SLOT_RE.findall(c[1]))
    return out


def near_meeting(row, now):
    """다음 회의 정시가 NEAR_MIN 분 안인가"""
    return any((m - now.minute) % 60 <= NEAR_MIN for m in meeting_minutes(row))


def done_quiet(row, now, root=None):
    """회의가 가깝고 회의 쉼이 아니면 True, 못 읽으면 False"""
    try:
        if not near_meeting(row, now):
            return False
        spec = importlib.util.spec_from_file_location("meeting_file_check", os.path.join(os.path.dirname(os.path.abspath(__file__)), "meeting-file-check.py"))
        mc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mc)
        return not (mc.meeting_paused(row, root) if root else mc.meeting_paused(row))
    except (OSError, KeyError, ValueError, AttributeError):
        return False


def lead_gate(event, now=None, root=None):
    """PRJ 세션에 가는 알림 카드면 로그에 한 줄 쓰고 True, 그 밖은 False(막지 않는 쪽)"""
    cards = quiet_cards(event.get("prompt"), ("DONE",))
    if not cards:
        return False
    row = my_row(event)
    if not row or not row["세션명"].startswith(PRJ_PREFIX):
        return False
    # [DONE] 은 회의가 가까울 때만 알림 카드
    if any(card_tag("\n".join(lines)) == "DONE" for _name, lines in cards) and not done_quiet(row, now or datetime.now(), root):
        return False
    path = os.path.expanduser(INBOX_DIR + "/" + row["세션명"][len(PRJ_PREFIX):].strip() + ".log")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        for name, lines in cards:
            for i, ln in enumerate(lines):
                fh.write(f"{stamp}\t{name}\t{ln}\n" if i == 0 else f"\t{ln}\n")
    return True


def ctx_pct(path):
    """기록 끝 3 MB 의 마지막 assistant usage 합을 창 크기로 나눈 퍼센트, 못 읽으면 None"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - TAIL_BYTES))
            data = fh.read()
    except (OSError, TypeError, ValueError):
        return None
    for ln in reversed(data.split(b"\n")):
        if b'"usage"' not in ln:
            continue
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        u = (e.get("message") or {}).get("usage") if isinstance(e, dict) else None
        if e.get("type") == "assistant" and isinstance(u, dict):
            tot = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            return tot * 100 / WINDOW
    return None


def task_texts(content):
    """기록 한 줄 content 의 글 조각들: 글, 도구 결과 글"""
    if isinstance(content, str):
        return [content]
    out = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            out.append(str(b.get("text", "")))
        elif isinstance(b, dict) and b.get("type") == "tool_result":
            c = b.get("content")
            out += [str(x.get("text", "")) for x in c if isinstance(x, dict)] if isinstance(c, list) else [str(c)]
    return out


def running_tasks(path):
    """기록 끝 3 MB 에서 시작했고 끝 알림이 없는 백그라운드 명령과 서브에이전트 수, 못 읽으면 None"""
    try:
        with open(path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(path) - TAIL_BYTES))
            data = fh.read()
    except (OSError, TypeError, ValueError):
        return None
    started, ended = set(), set()
    for ln in data.split(b"\n"):
        if not any(k in ln for k in (b"background", b"task-notification", b"Async agent", b"stopped task")):
            continue
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("type") != "user":
            continue
        for t in task_texts((e.get("message") or {}).get("content")):
            if t.lstrip().startswith("<task-notification>"):
                tid, status = TASK_ID_RE.search(t), TASK_STATUS_RE.search(t)
                if tid and status and status.group(1) in TASK_END_STATUS:
                    ended.add(tid.group(1))
                continue
            started.update(m.group(1) or m.group(2) for m in TASK_START_RE.finditer(t))
            started.update(m.group(1) for m in AGENT_ID_RE.finditer(t) if "Async agent launched" in t)
            ended.update(m.group(1) for m in TASK_STOP_RE.finditer(t))
    return len(started - ended)


def compact_now(row, rows, path, plans_mod=None):
    """팀원과 인턴의 받은 계획이 모두 PR 로 넘겨졌거나 끝났고 돌고 있는 것이 0 이면 True"""
    if not row or row["급"] not in ("팀원", "인턴"):
        return False
    if plans_mod is None:
        spec = importlib.util.spec_from_file_location("plans", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "session", "plans.py"))
        plans_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plans_mod)
    for p in plans_mod.plans_of(row["세션명"], rows):
        with open(os.path.join(plans_mod.ROOT, p["path"]), encoding="utf-8", errors="replace") as fh:
            second = (fh.read().splitlines() + ["", ""])[1]
        if not PR_MARK_RE.search(second):
            return False
    return running_tasks(path) == 0


def finished_member(event):
    """이 입력을 받은 세션이 계획을 끝낸 팀원인가"""
    spec = importlib.util.spec_from_file_location("after_clear", os.path.join(os.path.dirname(os.path.abspath(__file__)), "after-clear.py"))
    ac = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ac)
    rows = ac.roster()
    return compact_now(ac.find_row(event, rows), rows, event.get("transcript_path"))


def ctx_line(path, finished=None):
    """finished 는 끝난 팀원인지 묻는 호출, 40 % 를 넘을 때만 부름"""
    pct = ctx_pct(path)
    if pct is None or pct <= LIMIT_PCT:
        return ""
    try:
        now = bool(finished and finished())
    except Exception:
        now = False
    if now:
        return f"맥락 {pct:.0f}%: 계획이 끝났고 돌고 있는 것이 없음, 지금 /manual-compact"
    return f"맥락 {pct:.0f}%: 일이 닫히고 다음 일이 끊기면 /manual-compact"


def droppable(prompt):
    """알림 블록만으로 된 입력이면 True"""
    if not isinstance(prompt, str) or not prompt.strip():
        return False
    notes, rest = [], prompt
    for m in REMINDER_RE.findall(prompt):
        if NOTE_RE.search(m):
            notes.append(m)
            rest = rest.replace(m, "", 1)
    events = EVENT_RE.findall(rest)
    for e in events:
        rest = rest.replace(e, "", 1)
    if any(TAG_RE.search(x) for x in notes + events):
        return False
    return not rest.strip() and bool(notes or events)


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if isinstance(event, dict) and droppable(event.get("prompt")):
            sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": REASON}, ensure_ascii=False).encode("utf-8"))
        elif isinstance(event, dict) and lead_gate(event):
            sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": "알림 카드는 창을 열지 않음. 보고 파일 company-docs/meeting/<팀>/<역할>-report.md 에, 막힌 카드는 ~/.prj/inbox/<세션 이름>.log"}, ensure_ascii=False).encode("utf-8"))
        elif isinstance(event, dict):
            line = "\n".join(x for x in (ctx_line(event.get("transcript_path"), lambda: finished_member(event)), meeting_lines(event)) if x)
            if line:
                out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": line}, "systemMessage": line}   # systemMessage 는 화면에 보임
                sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
