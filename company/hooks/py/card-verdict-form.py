#!/usr/bin/env python3
"""원인 판정 카드 꼴 훅 (PreToolUse, mcp__ccd_session_mgmt__send_message 와 SendMessage). 실행: python -I tools/hooks/card-verdict-form.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
원본: company-docs/rules/org.md 운영 원칙 3 "원인 판정 꼴" 과 "지령 값도 보내기 전에 단위와 모터 rpm".
막음 하나: 본문에 원인을 정하는 말(원인은, 원인:, 때문이다, 탓이다, 탓 확정, 판독:, 쪽 의심, 앞 판정은 틀림)이 있는데 "반대 숫자" 줄이나 "무엇을 재나" 줄이 없을 때.
  "가설", "미확인", "아직 모름" 이라 적은 카드, "원인은 모름" 같은 부정, "~이면 탓 확정" 같은 조건, "판독: a = b" 같은 판독표는 판정이 아니다.
따옴표 안("…", “…”, '…', ‘…’, 「…」)은 판정 낱말을 찾기 전에 지운다(대표 말을 옮겨 적은 카드가 막히던 것, 11-23).
막음 둘: [TASK], [REQUEST] 카드의 속도 지령 줄(test vel m<축> <값>)에 같은 줄 안 rpm 이나 "모터 N rad/s" 가 없을 때.
보내는 쪽 꼬리표 검사(받는 쪽이 PRJ 세션일 때만, 꼬리표 목록은 drop-side-notes.py QUIET_TAGS): 조용한 꼬리표 카드에 물음이 있으면 막고, 없으면 "받는 쪽 턴이 안 열림" 맥락 한 줄. [TASK] 에 "급한 까닭: <글>" 줄이 없으면 막음. [ASK] 는 둘째 줄이 "기다리면 잃는 것: <글>" 이 아니면 막음.
팀원끼리 검사(보내는 쪽과 받는 쪽이 둘 다 팀원이나 인턴): 보내는 쪽의 끝나지 않은 계획에 "끝나면 알릴 곳: <받는 쪽 이름>" 이 있는 [DONE] 만 통과, 그 밖은 막고 팀장에게 보내라고 안내(meeting.md 카드 절). PM 팀(커밋과 병합 줄)이 보내거나 받는 카드는 검사 밖.
줄여 쓴 글 검사(받는 쪽이 PRJ 세션일 때, 백틱 안은 제외): 괄호 안에 쉼표가 있거나 12자를 넘으면 막고, 첫 줄 밖에 화살표가 있으면 막음(card-style.md). 시험: tools/hooks/card-send-test.py
잇달아 보내기 검사(보내는 쪽이 그룹장이고 받는 쪽이 PRJ 세션일 때): 같은 받는 쪽에 30분 안에 2장째를 보내면 막고 피드백 파일에 쓰라고 안내. [ANSWER], [SAFETY], 조용한 꼬리표는 세지 않고 막지 않음. 낸 시각은 ~/.prj/logs/card-last.json.
막으면 permissionDecision deny 와 꼴 안내 한 줄. 그 밖과 실패, 깨진 JSON 은 rc 0 무출력으로 통과.
"""

import importlib.util
import json
import os
import re
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CARD_TOOLS = ("mcp__ccd_session_mgmt__send_message", "SendMessage")
VERDICT_RE = re.compile(
    r"원인(?:은|이|:)(?!\s*(?:모름|못|아직|아니|후보|다시))"
    r"|때문(?:이다|임|입니다|으로\s*봄|으로\s*판정)"
    r"|탓(?:이다|임|입니다|\s*확정)"
    r"|판독\s*:(?![^\n]*(?:=|또는))"
    r"|쪽\s*의심|으로\s*의심"
    r"|원인\s*(?:확정|찾음|확인|자리)"
    r"|결함\s*(?:아님|없음|근거\s*0(?![\d.])|0(?![\d.]))"
    r"|아님\s*확정"
    r"|틀렸음"
    r"|결론\s*:"
    r"|판정\S*\s*\"?[^\"\n]{0,30}\"?\s*(?:은|는)\s*틀림",
    re.M,
)
NOT_CAUSE_RE = re.compile(r"원인이\s*아니라")
HYPOTHESIS_RE = re.compile(r"가설|미확인|아직\s*모름")
AGAINST_RE = re.compile(r"반대\s*숫자")
MEASURE_RE = re.compile(r"무엇을\s*재나|무엇을\s*잼")
# 속도 지령만 본다(토크 지령 값은 정격 %라 rpm 이 뜻 없음). 보내는 카드([TASK], [REQUEST])만, 결과 보고는 아님
CMD_RE = re.compile(r"\btest\s+vel\s+m\d+\s+-?\d(?![-\d.\s`]*:)", re.I)   # "test vel m0 6.28 0.5: 결과" 는 보고
SEND_TAG_RE = re.compile(r"\[(?:TASK|REQUEST)\]")
MOTOR_SPEED_RE = re.compile(r"rpm|모터\s*[\d.,]+\s*rad/s", re.I)
REASON = ("원인 판정 카드 꼴(org.md 운영 원칙 3): '맞는 숫자', '반대 숫자: <숫자 또는 0>', "
          "'무엇을 재나: <단위, 분해능, 만든 조건>' 세 줄을 넣는다. 못 넣으면 '가설' 로 적고 판별할 측정 하나를 붙인다")
CMD_REASON = "지령 줄에 모터 rpm 을 같은 줄에 적는다(org.md 운영 원칙 3: 지령 값은 단위와 모터 rpm, 상한과 맞댐)"
URGENT_RE = re.compile(r"^\s*(?:[-*]\s*)?급한 까닭\s*:[ \t]*\S", re.M)
CODE_RE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
# 물음표는 말끝에 붙은 것만(URL 의 ?a=1 은 아님)
ASKING_RE = re.compile(r"[?？](?=\s|$|[)\].,」”])|정해\s*줘|주십시오|부탁|바랍니다|바람(?![직개])")
URGENT_REASON = ("[TASK] 는 급한 지시만(meeting.md 카드 절). 물음: 다음 정시까지 기다리면 무엇을 잃는가. "
                 "'- 급한 까닭: <잃는 것: 안전, 버려지는 시간, 노는 보드, 또는 대표가 급하다고 함>' 한 줄을 넣는다. "
                 "답이 '늦어질 뿐' 이면 정기회의 피드백 파일로 준다")
LOSS_RE = re.compile(r"^\s*(?:[-*]\s*)?기다리면 잃는 것\s*:[ \t]*\S")
ASK_REASON = ("[ASK] 는 지금 답이 필요한 막힘만(meeting.md 카드 절). 물음: 다음 정시까지 기다리면 무엇을 잃는가. "
              "둘째 줄에 '- 기다리면 잃는 것: <안전, 버려지는 시간, 노는 보드>' 를 넣는다. 답이 '늦어질 뿐' 이면 보고 파일에 적고 정기회의 피드백으로 받는다")
PEER_GRADES = ("팀원", "인턴")
PEER_FREE_TEAM = "PM"
PROMISE_RE = re.compile(r"(?m)^\s*(?:[-*]\s*)?끝나면 알릴 곳\s*:\s*([^,\n]+)")
PEER_REASON = ("팀원끼리 카드는 약속된 [DONE] 만 나감(meeting.md 카드 절). 이 카드는 {boss} 에게 보낸다. "
               "{to} 가 내 결과를 기다리면 {boss} 가 내 계획에 '끝나면 알릴 곳: {to}, 기다리는 것: <글>' 을 적고, 그러면 그 계획의 [DONE] 이 나감")
PAREN_RE = re.compile(r"[(（]([^()（）\n]*)[)）]")
PAREN_MAX = 12
PAREN_REASON = ("괄호 안에 쉼표가 있거나 {n}자를 넘음: '({inner})'. 딸린 설명은 괄호에 넣지 않고 줄을 하나 더 써서 서브불릿으로 푼다. "
                "괄호는 단위, 약어, 커밋 해시 같은 짧은 표기에만(card-style.md)")
ARROW_RE = re.compile(r"→|⇒|➔|⟶|->|=>")
ARROW_REASON = "첫 줄 밖에 화살표가 있음: '{line}'. 바뀐 값은 '8 에서 3' 처럼 말로 적는다(card-style.md)"
RAPID_GRADE = "그룹장"
RAPID_SEC = 1800
RAPID_FREE_TAGS = ("ANSWER", "SAFETY")
RAPID_FILE = os.path.join(os.path.expanduser("~"), ".prj", "logs", "card-last.json")
RAPID_REASON = ("그룹장은 같은 세션에 {min}분 전에 카드를 냈음. 30분 안 2장째는 받는 쪽 큰 맥락의 턴을 한 번 더 엶. "
                "이 내용은 받는 쪽 정기회의 피드백 파일(company-docs/meeting/)에 쓴다. [ANSWER] 와 [SAFETY] 는 그대로 나감")
QUIET_ASK_REASON = "[ASK] 로 보낼 것: [{}] 카드는 받는 쪽 턴이 안 열려 물음에 답이 안 옴"
QUIET_NOTE = "[{}] 카드: 받는 쪽 턴이 안 열림, inbox 로그로만 감"


def is_card_tool(name):
    return name in CARD_TOOLS


QUOTED_RE = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|(?<!\w)'[^'\n]*'(?!\w)|‘[^’\n]*’|「[^」\n]*」")


def is_verdict(text):
    """원인을 정하는 말이 있으면 그 말, 없거나 가설로 적었으면 ''. 따옴표 안(옮겨 적은 남의 말)은 보지 않는다."""
    if not isinstance(text, str) or HYPOTHESIS_RE.search(text):
        return ""
    text = QUOTED_RE.sub("", text)
    for m in VERDICT_RE.finditer(text):
        around = text[max(0, m.start() - 6):m.end() + 6]
        line_head = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        if NOT_CAUSE_RE.search(around) or re.search(r"이면\s|면\s", line_head):   # "~이면 탓 확정" 은 할 일의 조건
            continue
        return m.group(0).strip()
    return ""


def bad_cmd(text):
    """rpm 없는 지령 줄 하나, 없으면 ''."""
    if not isinstance(text, str) or not SEND_TAG_RE.search(text):
        return ""
    for line in text.splitlines():
        if CMD_RE.search(line) and not MOTOR_SPEED_RE.search(line):
            return line.strip()[:60]
    return ""


def problem(text):
    """막을 까닭. 빈 글이면 통과."""
    out = []
    if is_verdict(text):
        miss = [n for n, r in (("반대 숫자", AGAINST_RE), ("무엇을 재나", MEASURE_RE)) if not r.search(text)]
        if miss:
            out.append("빠진 줄: " + ", ".join(miss) + ". " + REASON)
    c = bad_cmd(text)
    if c:
        out.append(f"'{c}' {CMD_REASON}")
    return " / ".join(out)


def load(file):
    """같은 폴더의 훅 파일을 모듈로 읽음(꼬리표 목록과 명부 읽기의 원본이 거기 있음)"""
    spec = importlib.util.spec_from_file_location(file[:-3].replace("-", "_"), os.path.join(os.path.dirname(os.path.abspath(__file__)), file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def to_prj(ti, prefix):
    """받는 쪽이 PRJ 세션인가. 받는 쪽 칸은 session_id 나 to, 값은 긴 id 나 세션명"""
    to = re.sub(r"\s*\[[^\]]*\]$", "", str(ti.get("session_id") or ti.get("to") or "")).strip()
    if to.startswith(prefix):
        return True
    return any(r["id"] == to and r["세션명"].startswith(prefix) for r in load("after-clear.py").roster())


def row_named(who, rows):
    """session_id 나 to 에 적힌 긴 id 나 세션명의 명부 행, 없으면 None"""
    who = re.sub(r"\s*\[[^\]]*\]$", "", str(who or "")).strip()
    return next((r for r in rows if who in (r["id"], r["세션명"])), None)


def short_name(row):
    return row["세션명"].removeprefix("PRJ:").strip()


def promised_names(plans):
    """계획 파일들의 `끝나면 알릴 곳: <세션 이름>` 이름 목록(PRJ: 접두는 뗌)"""
    out = []
    for p in plans:
        try:
            with open(os.path.join(ROOT, p["path"]), encoding="utf-8", errors="replace") as fh:
                out += [m.strip().removeprefix("PRJ:").strip() for m in PROMISE_RE.findall(fh.read())]
        except OSError:
            pass
    return out


def peer_reason(event, ti, tag, plans_of=None):
    """보내는 쪽과 받는 쪽이 둘 다 팀원이나 인턴이면, 보내는 쪽 계획에 받는 쪽이 `끝나면 알릴 곳` 인 [DONE] 만 통과하고 아니면 막을 까닭. 아니거나 누군지 못 찾으면 빈 글"""
    ac = load("after-clear.py")
    rows = ac.roster()
    me, you = ac.find_row(event, rows), row_named(ti.get("session_id") or ti.get("to"), rows)
    if not (me and you and me is not you and me["급"] in PEER_GRADES and you["급"] in PEER_GRADES):
        return ""
    if PEER_FREE_TEAM in (me["팀"], you["팀"]):   # 커밋과 병합 줄(PM 팀원)과 오가는 카드는 그대로 나감
        return ""
    if tag == "DONE" and short_name(you) in promised_names((plans_of or ac.plans_of_row)(me)):
        return ""
    return PEER_REASON.format(boss=me["상사"], to=short_name(you))


def rapid_key(event, ti, tag, quiet_tags):
    """그룹장이 보내는, 턴을 여는 카드의 (보내는 쪽 id, 받는 쪽) 꼬리표. 그 밖은 None"""
    if tag in RAPID_FREE_TAGS or tag in quiet_tags:
        return None
    rows = load("after-clear.py").roster()
    me, you = load("after-clear.py").find_row(event, rows), row_named(ti.get("session_id") or ti.get("to"), rows)
    if not (me and me["급"] == RAPID_GRADE):
        return None
    return f"{me['id']}>{you['id'] if you else ti.get('session_id') or ti.get('to')}"


def rapid_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def rapid_reason(key, now, path=RAPID_FILE):
    """같은 받는 쪽에 30분 안에 낸 카드가 있으면 막을 까닭, 없으면 빈 글"""
    last = rapid_state(path).get(key)
    if isinstance(last, (int, float)) and 0 <= now - last < RAPID_SEC:
        return RAPID_REASON.format(min=int((now - last) // 60))
    return ""


def rapid_record(key, now, path=RAPID_FILE):
    """통과한 카드의 시각을 적고 30분 지난 줄은 지움"""
    state = {k: v for k, v in rapid_state(path).items() if isinstance(v, (int, float)) and 0 <= now - v < RAPID_SEC}
    state[key] = now
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh)


def style_reasons(msg):
    """줄여 쓴 글 검사: 괄호 설명 하나와 첫 줄 밖 화살표 하나씩, 막을 까닭 목록. 백틱 안은 안 봄"""
    text = CODE_RE.sub("", msg)
    out = []
    for m in PAREN_RE.finditer(text):
        inner = m.group(1).strip()
        if "," in inner or "，" in inner or len(inner) > PAREN_MAX:
            out.append(PAREN_REASON.format(n=PAREN_MAX, inner=inner[:30]))
            break
    for ln in text.strip().splitlines()[1:]:
        if ARROW_RE.search(ln):
            out.append(ARROW_REASON.format(line=ln.strip()[:40]))
            break
    return out


def sender_check(event, ti):
    """받는 쪽 카드 훅(drop-side-notes.py)에 비춘 (막을 까닭, 알림 한 줄, 잇달아 보내기 검사 꼬리표). 없으면 빈 글과 None"""
    msg = ti.get("message")
    if not isinstance(msg, str):
        return "", "", None
    gate = load("drop-side-notes.py")
    tag = gate.card_tag(msg)
    if not to_prj(ti, gate.PRJ_PREFIX):
        return "", "", None
    key = rapid_key(event, ti, tag, gate.QUIET_TAGS)
    deny, note = [peer_reason(event, ti, tag), *style_reasons(msg), rapid_reason(key, time.time()) if key else ""], ""
    second = [ln for ln in msg.splitlines() if ln.strip()][1:2]
    if tag == "ASK" and not (second and LOSS_RE.search(second[0])):
        deny.append(ASK_REASON)
    elif tag == "TASK" and not URGENT_RE.search(msg):
        deny.append(URGENT_REASON)
    elif tag in gate.QUIET_TAGS:
        if ASKING_RE.search(QUOTED_RE.sub("", CODE_RE.sub("", msg))):
            deny.append(QUIET_ASK_REASON.format(tag))
        else:
            note = QUIET_NOTE.format(tag)
    return " / ".join(x for x in deny if x), note, key


def run(event):
    if not isinstance(event, dict) or not is_card_tool(event.get("tool_name", "")):
        return
    ti = event.get("tool_input")
    if not isinstance(ti, dict):
        return
    why = problem(ti.get("message"))
    try:
        deny, note, key = sender_check(event, ti)
    except Exception:   # 옆 훅 파일이나 명부를 못 읽어도 위 판정 카드 검사는 남음
        deny, note, key = "", "", None
    why = " / ".join(x for x in (why, deny) if x)
    if key and not why:
        try:
            rapid_record(key, time.time())
        except OSError:
            pass
    if why:
        out = {"permissionDecision": "deny", "permissionDecisionReason": why}
    elif note:
        out = {"additionalContext": note}
    else:
        return
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def main():
    try:
        run(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
