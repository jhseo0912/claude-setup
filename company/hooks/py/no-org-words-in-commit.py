#!/usr/bin/env python3
"""회사 리포 code_repo 로 나가는 커밋과 PR 글에 조직 말을 막는 훅 (PreToolUse, Bash 와 PowerShell). 실행: python -I tools/hooks/no-org-words-in-commit.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
보는 것: git commit 의 메시지(-m, heredoc, -F/--file 파일), gh pr create/edit 의 제목과 본문(--body-file 파일 포함), 커밋될 파일의 + 줄(git diff --cached, 같은 명령 앞 git add 경로, commit -a). 대상이 code_repo 일 때만. fw/vendor/, hw/, 바이너리는 뺀다.
대상 고르기: git -C <폴더>, 명령 앞의 cd/Set-Location/pushd <폴더>, 아니면 호출 cwd. 그 폴더의 origin 이 code_repo 이거나 경로에 code_repo 가 있으면 대상. gh 는 --repo/-R 에 code_repo 가 있어도 대상.
막는 말: WORDS 정규식. 걸리면 permissionDecision deny 와 걸린 말을 낸다. 실패와 깨진 JSON 은 rc 0 무출력.
"""

import json
import os
import re
import subprocess
import sys

WATCHED = ("Bash", "PowerShell")
# 실장: 사람 뜻만 막음. 부품 장착 뜻(미실장, 부품 실장, 3 실장, 실장품, 실장 좌표, 실장함/실장하지)은 통과. PRJ: 영문 낱말일 때만(PRJ_BENCH_FLAG 통과, PRJ-FW-3 막음)
WORDS = re.compile(r"그룹장|(?<!미)(?<!부품)(?<!부품 )(?<![0-9])(?<![0-9] )실장(?!품|[ \t]?(?:좌표|위치|높이|방향|순서|면\b|밀도)|함|하|됨|된|[ \t]?안 ?(?:함|됨))"
                   r"|팀장|팀원|부팀장|인턴|대표|(?<![A-Za-z0-9_])PRJ(?![A-Za-z0-9_])|세션|\[TASK\]|\[DONE\]|\[ASK\]|(?:제품 툴|제어|통신|아키텍?쳐|도구|회로) ?팀")
START = re.compile(r"\bgit\b(?:\s+-C\s+(\"[^\"]*\"|'[^']*'|\S+))?(?:\s+-c\s+\S+)*\s+commit\b|\bgh\s+pr\s+(?:create|edit)\b")
CD = re.compile(r"(?:^|[;&|\n]\s*|\(\s*)(?:cd|Set-Location|pushd|sl)\s+(?:-Path\s+)?(\"[^\"]*\"|'[^']*'|[^\s;&|)]+)")
FILE_OPT = re.compile(r"(?:\s(?:-F|--file|--body-file)(?:=|\s+))(\"[^\"]*\"|'[^']*'|[^\s;&|]+)")
REPO_OPT = re.compile(r"\s(?:--repo|-R)(?:=|\s+)(\S+)")


def unquote(s):
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'" else s


def is_code_repo(folder):
    if "code_repo" in folder.replace("\\", "/"):
        return True
    try:
        p = subprocess.run(["git", "-C", folder, "remote", "get-url", "origin"], capture_output=True, timeout=2)
        return b"code_repo" in p.stdout
    except (OSError, subprocess.SubprocessError):
        return False


def found_words(cmd, cwd):
    hits = []
    for m in START.finditer(cmd):
        before = cmd[:m.start()]
        folder = cwd
        cds = list(CD.finditer(before))
        if cds:
            folder = os.path.join(cwd, unquote(cds[-1].group(1)))
        if m.group(1):
            folder = os.path.join(folder, unquote(m.group(1)))
        text = cmd[m.start():]
        repo = REPO_OPT.search(text)
        if not ((repo and "code_repo" in repo.group(1)) or is_code_repo(folder)):
            continue
        parts = [text]
        for f in FILE_OPT.finditer(text):
            path = os.path.join(folder, unquote(f.group(1)))
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    parts.append(fh.read(1 << 20))
            except OSError:
                pass
        for t in parts:
            hits += [w.group(0) for w in WORDS.finditer(t)]
        if "commit" in m.group(0):
            hits += content_hits(folder, before, text)
    return list(dict.fromkeys(hits))


SKIP_DIRS = ("fw/vendor/", "hw/")
ADD = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?add\s+([^;&|\n]+)")


def git_out(folder, *args):
    try:
        p = subprocess.run(["git", "-C", folder, *args], capture_output=True, timeout=3)
        return p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def diff_hits(diff):
    """diff 의 + 줄에서 WORDS 를 찾아 '파일:줄 말' 목록. 건너뛰는 폴더와 바이너리는 뺀다"""
    out, path, line = [], None, 0
    for ln in diff.splitlines():
        if ln.startswith("+++ "):
            p = ln[4:].strip()
            path = p[2:] if p.startswith("b/") else None
            path = None if path and path.startswith(SKIP_DIRS) else path
        elif ln.startswith("@@"):
            mm = re.search(r"\+(\d+)", ln)
            line = int(mm.group(1)) if mm else 0
        elif path and ln.startswith("+"):
            w = WORDS.search(ln)
            if w:
                out.append("%s:%d %s" % (path, line, w.group(0)))
            line += 1
        elif path and not ln.startswith("-"):
            line += 1
    return out


def content_hits(folder, before, text):
    """커밋에 들어갈 + 줄: 이미 스테이지된 것, 같은 명령 앞 git add 의 경로(추적 파일은 diff, 새 파일은 전체), commit -a 면 추적 파일 전부"""
    diffs = [git_out(folder, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff")]
    paths = [unquote(t) for a in ADD.finditer(before) for t in a.group(1).split() if not t.startswith("-")]
    if re.search(r"\scommit\b[^;&|\n]*\s-(?:a|[a-zA-Z]*a[a-zA-Z]*)\b|\s--all\b", text):
        diffs.append(git_out(folder, "diff", "-U0", "--no-color", "--no-ext-diff"))
    if paths:
        diffs.append(git_out(folder, "diff", "-U0", "--no-color", "--no-ext-diff", "--", *paths))
        for f in git_out(folder, "ls-files", "--others", "--exclude-standard", "--", *paths).splitlines():
            if f.startswith(SKIP_DIRS):
                continue
            try:
                data = open(os.path.join(folder, f), "rb").read(1 << 20)
            except OSError:
                continue
            if b"\0" in data[:8192]:
                continue
            for i, ln in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                w = WORDS.search(ln)
                if w:
                    diffs.append("+++ b/%s\n@@ +%d @@\n+%s" % (f, i, ln))
    return list(dict.fromkeys(h for d in diffs for h in diff_hits(d)))


def run(event):
    if not isinstance(event, dict) or event.get("tool_name") not in WATCHED:
        return
    tool_input = event.get("tool_input")
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(cmd, str) or not START.search(cmd):
        return
    hits = found_words(cmd, event.get("cwd") or os.getcwd())
    if not hits:
        return
    reason = ("code_repo 커밋 글, PR 글, 커밋될 파일의 + 줄에 조직 말이 있음: " + ", ".join(hits[:8]) +
              ". 회사 리포에는 무엇을 왜 바꿨는지만 쓴다. 역할, 세션, 카드 태그는 빼고 다시 쓴다")
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def main():
    try:
        run(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
