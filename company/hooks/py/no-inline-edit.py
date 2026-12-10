#!/usr/bin/env python3
"""소스 인라인 수정 막는 훅 (PreToolUse, Bash). 실행: python -I tools/hooks/no-inline-edit.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
막음: 저장소(이 훅이 든 저장소 뿌리 아래, code_repo 포함) 안 파일을 고치는 인라인 명령.
  `python - <<EOF`, `python -c` 안에서 open(경로,'w'|'a'|'x'|'+'), 경로.write_text, 경로.write_bytes, shutil.copy*/move 와 os.replace/rename 의 대상이 저장소 안인 것.
  `sed -i` 로 저장소 안 .py .c .cpp .h .json .md .sh .tsv 를 고치는 것.
통과: 읽기만 하는 python 인라인, 대상이 저장소 밖(임시 폴더 TEMP, /tmp, scratchpad 포함)이거나 bench-kit 아래, 경로를 알 수 없는 쓰기(변수가 밖에서 오는 것),
  스크립트 파일 실행(python tools/x.py, 정식 도구 명령, regen.sh), `> 파일` 리다이렉트(find-before-write.py 몫), 따옴표 안 ssh 원격 명령.
막으면 permissionDecision deny 와 대신 쓸 길을 낸다. 실패와 깨진 JSON 은 rc 0 무출력.
경로 따라가기: 문자열 상수와 대입, 문자열 덧셈, f-string, os.path.join, Path / 연산, 리스트와 튜플 순회, glob, 이 명령 안에서 정의한 함수의 인자.
"""

import ast
import json
import os
import re
import sys

WATCHED = ("Bash",)
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
REASON = "소스는 Edit 도구로 고친다. 여러 곳을 같은 꼴로 바꾸면 Edit 의 replace_all, 규칙이 복잡하면 스크립트를 세션 스크래치 폴더에 한 번 쓰고 돌린다(한 번 쓰고 버릴 것은 리포에 안 남김, 두 번 이상 쓸 도구만 tools/inbox)"
SED_EXT = {".py", ".c", ".cpp", ".h", ".json", ".md", ".sh", ".tsv"}
SKIP_WORDS = {"do", "then", "else", "elif", "!", "time", "command", "nohup", "exec", "sudo", "builtin"}
SEP_CHARS = ";|\n(){}`&"
GLOB = "*"       # 사람이 쓴 glob 의 *
UNK = "\x01"     # 따라가다 모르게 된 뒷부분
PY_NAME = re.compile(r"^(python|python3|python3\.\d+|pythonw|py)$")
COPY_FUNCS = {"copy", "copy2", "copyfile", "copytree", "move"}
OS_MOVE = {"replace", "rename", "renames"}
PATH_CTORS = {"Path", "PurePath", "PosixPath", "WindowsPath", "PurePosixPath", "PureWindowsPath"}
PASS_THROUGH = {"normpath", "abspath", "realpath", "expanduser", "expandvars", "str", "fspath", "sorted", "list", "tuple", "set", "resolve", "absolute", "as_posix", "with_suffix", "with_name", "fsdecode"}
DEPTH = 3
WHY = []     # 시험용: 막은 이유 꼬리표
TARGETS = []


def norm(path, lower=True):
    """경로를 비교용 문자열로(구분 통일, msys /c/ 를 C:/ 로, 기본은 소문자)"""
    p = path.replace("\\", "/")
    m = re.match(r"^/([a-zA-Z])(/|$)", p)
    if m:
        p = m.group(1).upper() + ":/" + p[3:]
    p = os.path.normpath(p).replace("\\", "/") if p else p
    p = p.rstrip("/") if len(p) > 3 else p
    return p.lower() if lower else p


REPO_KEY = norm(REPO)


def under(n, key):
    return n == key or n.startswith(key.rstrip("/") + "/")


def where(path, cwd):
    """경로가 'repo'(저장소 안, 임시와 bench-kit 과 tools/work 제외) / 'other' / None(모름)"""
    if not path or re.search(r"[~`]", path):
        return None
    p = re.sub(r"\$\{\w+\}|\$\w+", UNK, path).replace("?", GLOB)
    if p.startswith(UNK):
        return None
    cut = min([i for i in (p.find(GLOB), p.find(UNK)) if i >= 0], default=-1)
    wild = p[cut] if cut >= 0 else None
    if wild is not None:
        p = p[:cut]
        p = p[: p.rfind("/") + 1] if "/" in p.replace("\\", "/") else ""
        p = p.replace("\\", "/")
        if p == "" and cwd is None:
            return None
    if re.match(r"^([A-Za-z]:|/|\\)", p):
        n = norm(p) if p else None
    else:
        if cwd is None:
            return None
        n = norm(cwd.replace("\\", "/") + "/" + (p or "."))
    if n is None:
        return None
    if not under(n, REPO_KEY):     # 임시 폴더(TEMP, /tmp, scratchpad)는 저장소 밖이라 여기서 other
        return "other"
    if under(n, REPO_KEY + "/bench-kit") or under(n, REPO_KEY + "/tools/work"):
        return "other"
    if wild == UNK and n == REPO_KEY:
        return None
    return "repo"


HEREDOC_RE = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(['\"]?)([A-Za-z_]\w*)\2")


def split_heredocs(cmd):
    """(heredoc 본문을 뺀 명령, 본문 목록). 본문은 << 연산자가 나온 순서"""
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
            bodies.append("\n".join(x.lstrip("\t") for x in body) if m.group(1) else "\n".join(body))
    return "\n".join(out), bodies


def tokenize(cmd):
    """따옴표 밖의 구분자로 명령을 토막 내고 각 토막을 낱말로 쪼갠다. 따옴표 안은 한 낱말에 둔다"""
    segs, cur, tok, q, i = [], [], [], None, 0
    have_tok = False

    def end_tok():
        nonlocal tok, have_tok
        if have_tok:
            cur.append("".join(tok))
        tok, have_tok = [], False

    def end_seg():
        nonlocal cur
        end_tok()
        if cur:
            segs.append(cur)
        cur = []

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
            end_seg()
        else:
            tok.append(c)
            have_tok = True
        i += 1
    end_seg()
    return segs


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


def join(a, b):
    return a.rstrip("/\\") + "/" + b.lstrip("/\\") if a else b


class Scan:
    """python 코드 하나를 훑어 저장소 안 파일을 쓰는 호출이 있는지 본다"""

    def __init__(self, cwd):
        self.cwd = cwd
        self.env = {}      # 이름 -> 가능한 문자열 목록
        self.seqs = {}     # 이름 -> 원소 노드 목록
        self.funcs = {}    # 이름 -> FunctionDef
        self.hit = False

    # 값 따라가기
    def cat(self, parts):
        """부분 목록(각각 문자열 목록 또는 None)을 이어 붙인다. 모르는 부분 뒤는 UNK 로 자른다"""
        outs = [""]
        for p in parts:
            if p is None:
                return [o + UNK for o in outs] if any(outs) else None
            outs = [o + x for o in outs for x in p][:20]
        return outs

    def val(self, n):
        if isinstance(n, ast.Constant):
            return [n.value] if isinstance(n.value, str) else None
        if isinstance(n, ast.Name):
            return self.env.get(n.id)
        if isinstance(n, ast.JoinedStr):
            return self.cat([self.val(v.value) if isinstance(v, ast.FormattedValue) else [v.value] for v in n.values])
        if isinstance(n, ast.BinOp):
            if isinstance(n.op, ast.Add):
                return self.cat([self.val(n.left), self.val(n.right)])
            if isinstance(n.op, ast.Div):
                return self.joined([self.val(n.left), self.val(n.right)])
            if isinstance(n.op, ast.Mod):
                left = self.val(n.left)
                return [x.split("%", 1)[0] + UNK if "%" in x else x for x in left] if left else None
            return None
        if isinstance(n, ast.IfExp):
            a, b = self.val(n.body), self.val(n.orelse)
            return (a or []) + (b or []) or None
        if isinstance(n, ast.BoolOp):
            outs = []
            for v in n.values:
                x = self.val(v)
                outs += x or []
            return outs or None
        if isinstance(n, ast.Attribute):
            if n.attr == "parent":
                v = self.val(n.value)
                return [x.rsplit("/", 1)[0] if "/" in x else "." for x in v] if v else None
            return None
        if isinstance(n, ast.Subscript):
            items = self.items(n.value)
            idx = n.slice
            if items is not None and isinstance(idx, ast.Constant) and isinstance(idx.value, int) and -len(items) <= idx.value < len(items):
                return self.val(items[idx.value])
            return None
        if isinstance(n, ast.Call):
            return self.call_val(n)
        return None

    def joined(self, parts):
        if parts and parts[0] is None:
            return None
        outs = [""]
        for p in parts:
            if p is None:
                return [o + "/" + UNK for o in outs]
            outs = [join(o, x) if o else x for o in outs for x in p][:20]
        return outs

    def call_val(self, n):
        f = n.func
        name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
        recv = f.value if isinstance(f, ast.Attribute) else None
        args = n.args
        if name in PATH_CTORS and not (recv and not isinstance(recv, ast.Name)):
            return self.joined([self.val(a) for a in args]) if args else ["."]
        if name == "join" and recv is not None and not isinstance(recv, ast.Constant):
            return self.joined([self.val(a) for a in args]) if args else None
        if name == "joinpath" and recv is not None:
            return self.joined([self.val(recv)] + [self.val(a) for a in args])
        if name in ("glob", "rglob", "iglob") and args:
            if isinstance(recv, ast.Name) and recv.id in ("glob",):
                return self.val(args[0])
            return self.joined([self.val(recv), self.val(args[0])]) if recv is not None else None
        if name == "iterdir" and recv is not None:
            return self.joined([self.val(recv), [GLOB]])
        if name == "listdir" and args:
            return self.joined([self.val(args[0]), [GLOB]])
        if name == "dirname" and args:
            v = self.val(args[0])
            return [x.rsplit("/", 1)[0] if "/" in x else "." for x in v] if v else None
        if name in ("getcwd", "cwd"):
            return [self.cwd.replace("\\", "/")] if self.cwd else None
        if name in PASS_THROUGH:
            if recv is not None and not (isinstance(recv, ast.Name) and recv.id in ("os", "path", "posixpath", "ntpath")) and not isinstance(recv, ast.Attribute):
                return self.val(recv)
            if recv is not None and isinstance(recv, ast.Attribute) and recv.attr in ("path",):
                return self.val(args[0]) if args else None
            if args:
                return self.val(args[0])
            return self.val(recv) if recv is not None else None
        return None

    def items(self, n):
        """순회할 원소 노드 목록. 모르면 None"""
        if isinstance(n, (ast.List, ast.Tuple, ast.Set)):
            return list(n.elts)
        if isinstance(n, (ast.ListComp, ast.GeneratorExp, ast.SetComp)):
            return [n.elt]
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            a, b = self.items(n.left), self.items(n.right)
            return a + b if a is not None and b is not None else None
        if isinstance(n, ast.Name):
            return self.seqs.get(n.id)
        if isinstance(n, ast.Dict):
            return [k for k in n.keys if k is not None]
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Attribute) and f.attr == "items" and isinstance(f.value, ast.Dict):
                return [ast.Tuple(elts=[k, v], ctx=ast.Load()) for k, v in zip(f.value.keys, f.value.values) if k is not None]
            if isinstance(f, ast.Name) and f.id in ("sorted", "list", "tuple", "set", "reversed") and n.args:
                return self.items(n.args[0])
        return None

    # 대입과 순회
    def bind(self, target, node):
        if isinstance(target, ast.Name):
            v = self.val(node)
            if v is not None:
                self.env[target.id] = v
            else:
                self.env.pop(target.id, None)
            it = self.items(node)
            if it is not None:
                self.seqs[target.id] = it
            else:
                self.seqs.pop(target.id, None)
        elif isinstance(target, (ast.Tuple, ast.List)):
            if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) == len(target.elts):
                for t, e in zip(target.elts, node.elts):
                    self.bind(t, e)
            else:
                self.unbind(target)
        else:
            return

    def unbind(self, target):
        if isinstance(target, ast.Name):
            self.env.pop(target.id, None)
            self.seqs.pop(target.id, None)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for t in target.elts:
                self.unbind(t)

    def bind_loop(self, target, it_node):
        items = self.items(it_node)
        if items is not None:
            self.unbind(target)
            self.bind_union(target, items)
            return
        v = self.val(it_node)
        self.unbind(target)
        if v is not None and isinstance(target, ast.Name):
            self.env[target.id] = v

    def bind_union(self, target, items):
        if isinstance(target, ast.Name):
            outs = []
            for e in items:
                x = self.val(e)
                outs += x or []
            if outs:
                self.env[target.id] = outs[:50]
        elif isinstance(target, (ast.Tuple, ast.List)):
            for i, t in enumerate(target.elts):
                sub = [e.elts[i] for e in items if isinstance(e, (ast.Tuple, ast.List)) and len(e.elts) == len(target.elts)]
                if sub:
                    self.bind_union(t, sub)

    # 쓰기 호출
    def writes(self, call):
        """쓰기 호출이면 대상 노드 목록, 아니면 빈 목록"""
        f = call.func
        args, kws = call.args, {k.arg: k.value for k in call.keywords if k.arg}
        out = []

        def mode_is_write(m):
            return isinstance(m, ast.Constant) and isinstance(m.value, str) and re.fullmatch(r"[rwxabt+U]{1,4}", m.value) is not None and any(c in m.value for c in "wax+")

        if isinstance(f, ast.Name) and f.id == "open" and args:
            m = args[1] if len(args) > 1 else kws.get("mode")
            if mode_is_write(m):
                out.append(args[0])
        elif isinstance(f, ast.Attribute):
            a = f.attr
            r = f.value
            if a == "open" and isinstance(r, ast.Name) and r.id in ("io", "codecs") and args:
                m = args[1] if len(args) > 1 else kws.get("mode")
                if mode_is_write(m):
                    out.append(args[0])
            elif a == "open" and not (isinstance(r, ast.Name) and r.id in ("io", "codecs", "os", "gzip", "bz2", "lzma", "zipfile", "tarfile", "webbrowser")):
                m = args[0] if args else kws.get("mode")
                if mode_is_write(m):
                    out.append(r)
            elif a in ("write_text", "write_bytes"):
                out.append(r)
            elif a in COPY_FUNCS and isinstance(r, ast.Name) and r.id == "shutil":
                d = args[1] if len(args) > 1 else (kws.get("dst") or kws.get("dest"))
                if d is not None:
                    out.append(d)
            elif a in OS_MOVE and isinstance(r, ast.Name) and r.id == "os":
                d = args[1] if len(args) > 1 else kws.get("dst")
                if d is not None:
                    out.append(d)
        return out

    def check_call(self, call, depth):
        for t in self.writes(call):
            TARGETS.append((ast.unparse(t)[:40], self.val(t)))
            for v in self.val(t) or []:
                if where(v, self.cwd) == "repo":
                    self.hit = True
                    WHY.append(ast.unparse(t)[:50] + " -> " + v)
        f = call.func
        if isinstance(f, ast.Name) and f.id in self.funcs and depth < DEPTH:
            fn = self.funcs[f.id]
            params = [a.arg for a in fn.args.args]
            saved = (dict(self.env), dict(self.seqs))
            given = list(zip(params, call.args)) + [(k.arg, k.value) for k in call.keywords if k.arg in params]
            vals = [(p, self.val(a), self.items(a)) for p, a in given]    # 인자는 호출한 쪽 이름으로 먼저 푼다
            for p in params:
                self.env.pop(p, None)
                self.seqs.pop(p, None)
            for p, v, it in vals:
                if v is not None:
                    self.env[p] = v
                if it is not None:
                    self.seqs[p] = it
            self.run(fn.body, depth + 1)
            self.env, self.seqs = saved

    def scan(self, node, depth):
        for c in ast.walk(node):
            if isinstance(c, ast.Call):
                self.check_call(c, depth)

    def run(self, stmts, depth=0):
        for s in stmts:
            if self.hit:
                return
            if isinstance(s, ast.Assign):
                self.scan(s.value, depth)
                for t in s.targets:
                    self.bind(t, s.value)
            elif isinstance(s, ast.AnnAssign) and s.value is not None:
                self.scan(s.value, depth)
                self.bind(s.target, s.value)
            elif isinstance(s, ast.AugAssign):
                self.scan(s.value, depth)
                if isinstance(s.target, ast.Name) and isinstance(s.op, ast.Add):
                    self.env[s.target.id] = self.cat([self.env.get(s.target.id), self.val(s.value)]) or []
                    if not self.env[s.target.id]:
                        self.env.pop(s.target.id)
            elif isinstance(s, (ast.For, ast.AsyncFor)):
                self.scan(s.iter, depth)
                self.bind_loop(s.target, s.iter)
                self.run(s.body, depth)
                self.run(s.orelse, depth)
            elif isinstance(s, (ast.With, ast.AsyncWith)):
                for it in s.items:
                    self.scan(it.context_expr, depth)
                self.run(s.body, depth)
            elif isinstance(s, (ast.If, ast.While)):
                self.scan(s.test, depth)
                self.run(s.body, depth)
                self.run(s.orelse, depth)
            elif isinstance(s, ast.Try):
                self.run(s.body, depth)
                for h in s.handlers:
                    self.run(h.body, depth)
                self.run(s.orelse, depth)
                self.run(s.finalbody, depth)
            elif isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.funcs[s.name] = s
                saved = (dict(self.env), dict(self.seqs))
                for a in s.args.args:
                    self.env.pop(a.arg, None)
                    self.seqs.pop(a.arg, None)
                self.run(s.body, depth + 1)
                self.env, self.seqs = saved
            elif isinstance(s, ast.ClassDef):
                self.run(s.body, depth + 1)
            elif isinstance(s, (ast.Import, ast.ImportFrom, ast.Pass, ast.Break, ast.Continue, ast.Global, ast.Nonlocal)):
                continue
            else:
                self.scan(s, depth)


def code_writes_repo(code, cwd):
    """python 코드가 저장소 안 파일을 쓰면 True. 문법 오류는 모름으로 False"""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return False
    sc = Scan(cwd)
    try:
        sc.run(tree.body)
    except RecursionError:
        return False
    return sc.hit


def python_codes(w, bodies):
    """python 낱말 목록 w 에서 인라인 코드 목록. 스크립트 파일이나 -m 실행이면 빈 목록"""
    codes, i, script, stdin = [], 1, False, False
    while i < len(w):
        a = w[i]
        if a == "-":
            stdin = True
            i += 1
            break
        if a == "--":
            i += 1
            break
        if a.startswith("--"):
            i += 1
        elif a.startswith("-") and len(a) > 1:
            cl = a[1:]
            if cl.endswith("c") and re.fullmatch(r"[A-Za-z]*c", cl):
                if i + 1 < len(w):
                    codes.append(w[i + 1])
                return codes
            if cl.endswith("m") and re.fullmatch(r"[A-Za-z]*m", cl):
                return []
            i += 2 if cl in ("W", "X") else 1
        else:
            script = True
            break
    if script:
        return []
    if i >= len(w) or stdin:
        return list(bodies)
    return []


def sed_hits(w, cwd):
    """sed -i 가 저장소 안 소스 확장자 파일을 고치면 True"""
    inplace, script_given, pos, i = False, False, [], 1
    while i < len(w):
        a = w[i]
        if a == "--":
            pos += w[i + 1:]
            break
        if a.startswith("--"):
            if a == "--in-place" or a.startswith("--in-place="):
                inplace = True
            elif a.startswith(("--expression", "--file")):
                script_given = True
                if "=" not in a:
                    i += 1
            i += 1
            continue
        if a.startswith("-") and len(a) > 1:
            cl, j = a[1:], 0
            while j < len(cl):
                c = cl[j]
                if c == "i":
                    inplace = True
                    break
                if c in "ef":
                    script_given = True
                    if j == len(cl) - 1:
                        i += 1
                    break
                if c == "l":
                    if j == len(cl) - 1:
                        i += 1
                    break
                j += 1
            i += 1
            continue
        pos.append(a)
        i += 1
    if not inplace:
        return False
    files = pos if script_given else pos[1:]
    for f in files:
        ext = os.path.splitext(f.replace("\\", "/").rsplit("/", 1)[-1].replace("?", GLOB))[1].lower()
        if ext in SED_EXT and where(f, cwd) == "repo":
            return True
    return False


def expand(word, svars):
    """셸 변수 $NAME, ${NAME} 를 명령 안에서 대입한 값으로 바꾼다. 모르는 변수는 그대로 둔다"""
    return re.sub(r"\$\{(\w+)\}|\$(\w+)", lambda m: svars.get(m.group(1) or m.group(2), m.group(0)), word)


def assignments(seg, svars):
    """토막 앞의 NAME=값 대입을 svars 에 담는다(export 도). 값에 모르는 $ 가 남으면 담지 않는다"""
    i = 1 if seg and seg[0] == "export" else 0
    while i < len(seg):
        mm = re.match(r"^([A-Za-z_]\w*)=(.*)$", seg[i], re.S)
        if not mm:
            break
        v = expand(mm.group(2), svars)
        if "$" not in v and "`" not in v:
            svars[mm.group(1)] = v
        i += 1


def violation(cmd, cwd):
    main, bodies = split_heredocs(cmd)
    main = re.sub(r"\\\r?\n", " ", main)       # 줄 잇는 역슬래시
    cur, hi, svars = cwd, 0, {}
    for seg in tokenize(main):
        n_h = sum(1 for t in seg if t in ("<<", "<<-") or (t.startswith("<<") and not t.startswith("<<<")))
        mine = bodies[hi:hi + n_h]
        hi += n_h
        assignments(seg, svars)
        w = [expand(x, svars) for x in command_words(seg)]
        if not w:
            continue
        name = os.path.basename(w[0]).lower()
        if name.endswith(".exe"):
            name = name[:-4]
        if name in ("cd", "pushd"):
            target = w[1] if len(w) > 1 and w[1] != "--" else (w[2] if len(w) > 2 else None)
            if target and not re.search(r"[$~`*?]", target):
                cur = target if re.match(r"^([A-Za-z]:|/|\\)", target) else ((cur.replace("\\", "/") + "/" + target) if cur else None)
            else:
                cur = None
        elif PY_NAME.match(name):
            for code in python_codes(w, mine or bodies):
                if code_writes_repo(code, cur):
                    WHY.append("py")
                    return True
        elif name == "sed":
            if sed_hits(w, cur):
                WHY.append("sed")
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
