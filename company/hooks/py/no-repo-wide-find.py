#!/usr/bin/env python3
"""저장소 전체 find 막는 훅 (PreToolUse, Bash). 실행: python -I tools/hooks/no-repo-wide-find.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
막음: 저장소 뿌리(ops_repo 와 code_repo/main) 전체를 도는 find. cwd 가 뿌리이거나 명령이 뿌리로 cd 한 뒤의 `find .`, 또는 `find <뿌리 절대경로>` 이고 -maxdepth 가 없거나 3 이상.
통과: 하위 폴더 find, -maxdepth 1~2, 따옴표 안(ssh 원격 명령, bash -c)의 find, 경로를 알 수 없는 find($VAR 등), 그 밖 전부.
막으면 permissionDecision deny 와 대신 쓸 명령을 낸다. 실패와 깨진 JSON 은 rc 0 무출력.
"""

import json
import os
import re
import sys

WATCHED = ("Bash",)
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
ROOTS = (REPO, os.path.join(REPO, "code_repo", "main"))
DEPTH_LIMIT = 3
REASON = "저장소 전체 find 대신: Glob 도구에 좁은 경로, Grep 도구, 또는 find <하위 폴더>"
SKIP_WORDS = {"do", "then", "else", "elif", "!", "time", "command", "nohup", "exec", "sudo", "builtin"}
SEP_CHARS = ";|\n(){}`&"


def norm(path, lower=True):
    """경로를 비교용 문자열로(앞뒤 구분 통일, msys /c/ 를 C:/ 로, 기본은 소문자)"""
    p = path.replace("\\", "/")
    m = re.match(r"^/([a-zA-Z])(/|$)", p)
    if m:
        p = m.group(1).upper() + ":/" + p[3:]
    p = os.path.normpath(p).replace("\\", "/") if p else p
    p = p.rstrip("/") if len(p) > 3 else p
    return p.lower() if lower else p


ROOT_KEYS = tuple(norm(r) for r in ROOTS)


def resolve(cwd, path, lower=True):
    """cwd 기준으로 path 를 풀어 비교용 경로로. $, ~, 백틱, glob 이 든 경로나 cwd 모름은 None"""
    if path is None or re.search(r"[$~`*?]", path):
        return None
    if re.match(r"^([A-Za-z]:|/|\\)", path):
        return norm(path, lower)
    if cwd is None:
        return None
    return norm(cwd.replace("\\", "/") + "/" + (path or "."), lower)


HEREDOC_RE = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(['\"]?)([A-Za-z_]\w*)\2")


def split_heredocs(cmd):
    """(heredoc 본문을 뺀 명령, 본문 목록). 본문은 << 연산자가 나온 순서. 본문 안 글은 명령이 아니다"""
    lines, out, bodies, i = cmd.split("\n"), [], [], 0
    while i < len(lines):
        ln = lines[i]
        out.append(ln)
        i += 1
        for m in HEREDOC_RE.finditer(ln):
            body = []
            while i < len(lines) and (lines[i].strip() if m.group(1) else lines[i]) != m.group(3):
                body.append(lines[i])
                i += 1
            i += 1
            bodies.append("\n".join(body))
    return "\n".join(out), bodies


def tokenize(cmd, with_seps=False):
    """따옴표 밖의 구분자(&& || ; | 줄바꿈 ( ) { } 백틱)로 명령을 자르고, 각 토막을 낱말로 쪼갠다. 따옴표 안은 한 낱말에 둔다.
    with_seps 면 (토막 목록, 각 토막 앞의 구분자 목록) 을 낸다"""
    segs, seps, last, cur, tok, q, i = [], [], "", [], [], None, 0
    have_tok = False

    def end_tok():
        nonlocal tok, have_tok
        if have_tok:
            cur.append("".join(tok))
        tok, have_tok = [], False

    def end_seg(sep=""):
        nonlocal cur, last
        end_tok()
        if cur:
            segs.append(cur)
            seps.append(last)
        cur = []
        last = sep

    while i < len(cmd):
        c = cmd[i]
        if q:
            if c == q:
                q = None
            elif c == "\\" and q == '"' and i + 1 < len(cmd) and cmd[i + 1] in ("$", "`", '"', "\\"):
                i += 1
                tok.append(cmd[i])
            else:
                tok.append(c)
            have_tok = True
        elif c in "'\"":
            q = c
            have_tok = True
        elif c == "\\" and i + 1 < len(cmd) and cmd[i + 1] != "\n":
            i += 1
            tok.append(cmd[i])
            have_tok = True
        elif c in " \t":
            end_tok()
        elif c == "#" and not have_tok:
            while i < len(cmd) and cmd[i] != "\n":
                i += 1
            continue
        elif c in SEP_CHARS:
            end_seg(c)
        else:
            tok.append(c)
            have_tok = True
        i += 1
    end_seg()
    return (segs, seps) if with_seps else segs


def command_words(seg):
    """토막 앞의 대입(X=1), timeout N, do/then 등을 건너뛴 낱말 목록"""
    w = list(seg)
    while w:
        if w[0] in SKIP_WORDS or re.match(r"^[A-Za-z_]\w*=", w[0]):
            w = w[1:]
        elif os.path.basename(w[0]).lower() in ("timeout", "timeout.exe"):
            w = w[1:]
            while w and w[0].startswith("-"):
                w = w[1:]
            if w and re.match(r"^\d+(\.\d+)?[smhd]?$", w[0]):
                w = w[1:]
        else:
            break
    return w


def find_paths_and_depth(words):
    """find 낱말 목록(find 다음부터)에서 (경로 목록, maxdepth). 경로가 없으면 ['.']"""
    paths, i = [], 0
    while i < len(words) and words[i] in ("-H", "-L", "-P"):
        i += 1
    while i < len(words) and not (words[i].startswith("-") or words[i] in ("(", "!", ")")):
        paths.append(words[i])
        i += 1
    depth = None
    for j, w in enumerate(words):
        if w == "-maxdepth" and j + 1 < len(words):
            try:
                depth = int(words[j + 1])
            except ValueError:
                depth = None
    return (paths or ["."]), depth


def violation(cmd, cwd):
    """막을 find 가 있으면 True"""
    cur = cwd
    for seg in tokenize(split_heredocs(cmd)[0]):
        w = command_words(seg)
        if not w:
            continue
        name = os.path.basename(w[0]).lower()
        if name in ("cd", "pushd"):
            target = w[1] if len(w) > 1 and w[1] != "--" else (w[2] if len(w) > 2 else None)
            cur = resolve(cur, target) if target else None
        elif name in ("find", "find.exe"):
            paths, depth = find_paths_and_depth(w[1:])
            if depth is not None and depth < DEPTH_LIMIT:
                continue
            for p in paths:
                if resolve(cur, p) in ROOT_KEYS:
                    return True
    return False


def run(event):
    if not isinstance(event, dict) or event.get("tool_name") not in WATCHED:
        return
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    cmd = tool_input.get("command")
    if not isinstance(cmd, str) or not cmd:
        return
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    if not violation(cmd, cwd):
        return
    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON,
        }
    }
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        run(event)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
