"""문서 꼴 검사: 본문 줄 수, 80자 넘는 줄, 이유 말, 표 앞뒤 빈 줄 (CLI 표, PostToolUse 알림)
실행: python -I tools/hooks/doc-form.py <폴더|파일>... 는 표, 인자 없이 stdin JSON 은 훅(matcher Edit|Write, 연결은 그룹장)
기준: company-docs/rules/writing.md "한 줄 길이", "낱말", "표" 와 "종류마다 틀과 상한" 표, 본문 줄은 meeting.md 쓰는 꼴 절(첫 줄, 제목 줄, 빈 줄 안 셈)
상한: 회의 보고와 피드백 15, 그룹장/*-팀장-report.md 20, 공지.md 30, 팀현황.md 40, 그 밖 md 는 80자만 셈
80자, 이유 말, 표 빈 줄 셈: 코드 펜스(```) 안 줄은 뺌
이유 말: "이유", "사유" 말고 이유를 적는 말(REASON_WORDS)이 든 줄, "급한 까닭" 은 카드 훅 낱말이라 안 셈
표 빈 줄: | 로 시작하는 줄이 이어진 표의 바로 앞 줄과 바로 뒤 줄이 빈 줄이 아닌 곳, 파일 처음과 끝은 빈 줄로 봄, 바로 앞 제목 줄은 안 셈
표: 파일, 본문 줄, 80자 넘는 줄, 이유 말, 표 빈 줄, 상한, 넘음(O 또는 빈 값). 훅은 넘은 것만 additionalContext 한 줄, 막지 않음, 오류와 md 밖은 무출력
시험: tools/hooks/doc-form-test.py
"""
import json
import re
import sys
from pathlib import Path

WIDTH = 80
MEET = "company-docs/meeting/"
HEADING_RE = re.compile(r"^#{1,6}\s")
FENCE_RE = re.compile(r"^\s*```")
REASON_WORDS = ("까닭",)
REASON_KEEP = "급한 까닭"


def limit_of(path):
    """종류마다 본문 상한, 상한 없는 종류는 None"""
    p = str(path).replace("\\", "/")
    i = p.find(MEET)
    if i < 0:
        return None
    rel = p[i + len(MEET):]
    if rel == "공지.md":
        return 30
    if rel == "팀현황.md":
        return 40
    if re.fullmatch(r"그룹장/[^/]+-팀장-report\.md", rel):
        return 20
    if re.fullmatch(r"[^/]+/[^/]+-(report|feedback)\.md", rel):
        return 15
    return None


def measure(text):
    """(본문 줄 수, 80자 넘는 줄, 이유 말 줄, 표 빈 줄 없는 곳), 뒤 셋은 줄 번호 목록"""
    lines = text.splitlines()
    body, wide, reason, gap, fence = 0, [], [], [], False
    inside = []                                   # 줄마다 펜스 안인가(펜스 줄 자신도 안으로 봄)
    for n, line in enumerate(lines, 1):
        if FENCE_RE.match(line):
            fence = not fence
            inside.append(True)
        else:
            inside.append(fence)
            if not fence and len(line) > WIDTH:
                wide.append(n)
            if not fence and any(w in line.replace(REASON_KEEP, "") for w in REASON_WORDS):
                reason.append(n)
        if n > 1 and line.strip() and not HEADING_RE.match(line):
            body += 1

    def table(i):
        return 0 <= i < len(lines) and not inside[i] and lines[i].lstrip().startswith("|")

    def blank(i):
        return not 0 <= i < len(lines) or not lines[i].strip()

    for i in range(len(lines)):
        if table(i) and not table(i - 1) and not blank(i - 1) and not HEADING_RE.match(lines[i - 1]):
            gap.append(i + 1)
        if table(i) and not table(i + 1) and not blank(i + 1):
            gap.append(i + 1)
    return body, wide, reason, gap


def row(path):
    """(본문 줄, 80자 넘는 줄, 상한, 넘음, 이유 말 줄, 표 빈 줄 없는 곳)"""
    body, wide, reason, gap = measure(Path(path).read_text(encoding="utf-8", errors="replace"))
    cap = limit_of(Path(path).resolve())
    return body, wide, cap, (cap is not None and body > cap) or bool(wide or reason or gap), reason, gap


def files_of(args):
    for a in args:
        p = Path(a)
        yield from (sorted(p.rglob("*.md")) if p.is_dir() else [p])


def table(args):
    print("| 파일 | 본문 줄 | 80자 넘는 줄 | 이유 말 | 표 빈 줄 | 상한 | 넘음 |")
    print("|---|---|---|---|---|---|---|")
    over = 0
    for f in files_of(args):
        body, wide, cap, bad, reason, gap = row(f)
        over += bad
        print(f"| {f.as_posix()} | {body} | {len(wide)} | {len(reason)} | {len(gap)} | {cap if cap is not None else '-'} | {'O' if bad else ''} |")
    print(f"넘은 파일 {over}")
    return 0


def notice(path):
    """넘은 것만 한 줄, 아니면 빈 글"""
    body, wide, cap, bad, reason, gap = row(path)
    if not bad:
        return ""
    parts = [f"본문 {body}줄(상한 {cap})"] if cap is not None and body > cap else []
    for name, rows in (("80자 넘는 줄", wide), ("이유나 사유로 바꿀 말", reason), ("표 앞뒤 빈 줄 없음", gap)):
        if rows:
            parts.append(f"{name} {len(rows)}개({', '.join(map(str, rows[:5]))}행)")
    return f"문서 꼴 넘음 {Path(path).name}: {', '.join(parts)}. 기준 company-docs/rules/writing.md"


def hook():
    try:
        ev = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        fp = (ev.get("tool_input") or {}).get("file_path")
        if not fp or not fp.lower().endswith(".md") or not Path(fp).is_file():
            return
        txt = notice(fp)
    except (OSError, ValueError, AttributeError):   # 깨진 JSON, 못 읽는 파일은 무출력
        return
    if txt:
        sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": txt}}, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.exit(table(sys.argv[1:]))
    hook()
