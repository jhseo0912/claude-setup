"""지침 파일 검사: 같은 규칙 두 자리, 없는 경로, 바이트 상한. 실행: python -I tools/session/rulecheck.py [--root DIR] [--home DIR] [--config FILE]
대상과 상한의 원본은 tools/session/rulecheck.tsv 하나. 판정 줄: 검사별 건수, 문제는 파일:줄. 종료 코드 0 문제 없음, 1 겹침이나 없는 경로가 있음, 2 설정 오류, 크기 넘음은 알림만이라 종료 코드에 안 셈
"""
import argparse
import glob
import os
import re
import subprocess
import sys
from difflib import SequenceMatcher

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
MIN_LEN = 12          # 겹침을 볼 줄의 최소 글자 수
NEAR_LEN = 25         # 비슷한 줄을 따질 최소 글자 수
NEAR_RATIO = 0.9      # 비슷함의 문턱
EXT = r"(?:md|py|sh|json|tsv|ps1|cpp|h|c|yml|yaml|txt|exe|csv|toml|html)"
TOP = ("tools", "docs", "company-docs", "bench", "bench-kit", "fw", "test", "parameters", "project", "code_repo", "~", ".claude", "skills", "memory")
PATH_RE = re.compile(r"(?<![\w/.:~\\-])((?:~/|\./)?(?:[\w.-]+/)+[\w.-]*\w|[\w-]+\." + EXT + r")(?![\w/])")
SKIP_TOKEN = re.compile(r"[<>*{}$…]|YYYY|MMDD|\bN\b|^https?:|^[A-Za-z]:")
POINTER = re.compile(r"자리\s*:")


def load_config(path, home):
    targets, limits = [], []
    with open(path, encoding="utf-8") as f:
        for n, ln in enumerate(f, 1):
            if not ln.strip() or ln.startswith("#"):
                continue
            cells = ln.rstrip("\r\n").split("\t") + ["", ""]
            if cells[0] == "대상":
                targets.append(cells[1])
            elif cells[0] == "상한" and cells[2].isdigit():
                limits.append((cells[1], int(cells[2])))
            else:
                raise SystemExit(f"설정 오류 {path}:{n} {ln.strip()[:60]}")
    return targets, limits


def expand(pattern, root, home):
    p = pattern.replace("\\", "/")
    p = p.replace("~", home.replace("\\", "/"), 1) if p.startswith("~") else os.path.join(root, p)
    return sorted(os.path.normpath(x) for x in glob.glob(p, recursive=True) if os.path.isfile(x))


def norm(line):
    s = line.strip()
    s = re.sub(r"^(?:[-*]\s+|\d+[.)]\s+)+", "", s)
    s = re.sub(r"\([^)]*\)", "", s).replace("`", "")
    s = re.sub(r"\s+", " ", s).strip(" .,;:")
    return s.lower()


def skip_line(raw, n):
    s = raw.strip()
    return len(n) < MIN_LEN or s.startswith(("#", "|", "```", ">")) or bool(POINTER.search(s))


def grams(s):
    return {s[i:i + 2] for i in range(len(s) - 1)}


def read_lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().splitlines()


def frontmatter_len(lines):
    """파일 머리 frontmatter(첫 줄 --- 부터 다음 --- 까지)의 줄 수, 없으면 0. 겹침 검사는 이 줄들을 안 봄(도구가 넣는 이름과 id 줄이 파일마다 같음)"""
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                return j + 1
    return 0


def duplicates(files, rel):
    """겹친 줄 목록 [(파일:줄, 파일:줄, 뜻)], 같은 정규화 줄이 두 파일 이상이거나 아주 비슷한 줄"""
    seen, lines, out = {}, [], []
    for path in files:
        all_lines = read_lines(path)
        head = frontmatter_len(all_lines)
        for i, raw in enumerate(all_lines, 1):
            n = norm(raw)
            if i <= head or skip_line(raw, n):
                continue
            lines.append((rel(path), i, n))
            seen.setdefault(n, []).append((rel(path), i))
    pairs = set()
    for where in seen.values():
        names = {w[0] for w in where}
        if len(names) >= 2:
            first = where[0]
            for other in where[1:]:
                if other[0] != first[0]:
                    pairs.add((first, other))
    long_lines = [(f, i, n, grams(n)) for f, i, n in lines if len(n) >= NEAR_LEN]
    for a in range(len(long_lines)):
        fa, ia, na, ga = long_lines[a]
        for b in range(a + 1, len(long_lines)):
            fb, ib, nb, gb = long_lines[b]
            if fa == fb or na == nb or not 0.8 <= len(na) / len(nb) <= 1.25:
                continue
            if len(ga & gb) / max(1, len(ga | gb)) < 0.7:
                continue
            if SequenceMatcher(None, na, nb).ratio() >= NEAR_RATIO:
                pairs.add(((fa, ia), (fb, ib)))
    for a, b in sorted(pairs):
        out.append((f"{a[0]}:{a[1]}", f"{b[0]}:{b[1]}"))
    return out


def name_index(root, home, main):
    """파일 이름만 적힌 가리킴을 풀 이름 목록, 지침과 도구가 있는 폴더들"""
    names = set()
    for memory in glob.glob(os.path.join(home, ".claude", "projects", "*", "memory")):
        names.update(os.listdir(memory))
    for base in (os.path.join(root, "company-docs"), os.path.join(root, "docs"), os.path.join(root, "tools"), root,
                 os.path.join(home, ".claude"), os.path.join(main, "tools"), os.path.join(main, "fw"), os.path.join(main, "bench"), os.path.join(main, "test")):
        if not os.path.isdir(base):
            continue
        for dp, dn, fn in os.walk(base):
            dn[:] = [d for d in dn if d not in (".git", "node_modules", "__pycache__", "build", "_trash", "inbox", "sessions", "projects", "plugins", "cache")]
            names.update(fn)
            if dp.count(os.sep) - base.count(os.sep) > 4:
                dn[:] = []
    return names


def exists(token, root, home, main, names, here):
    """token 은 글 속 가리킴, here 는 그 글이 있는 폴더. 글자 뒤에 붙은 한글 조사는 떼고 한 번 더 봄"""
    t = token.replace("\\", "/")
    stripped = re.sub(r"[가-힣]+$", "", t)
    if stripped != t and stripped and exists(stripped, root, home, main, names, here):
        return True
    if t.startswith("~/"):
        return os.path.exists(os.path.join(home, t[2:]))
    if "/" not in t:
        return t in names or os.path.exists(os.path.join(here, t))
    for base in (root, main, os.path.join(home, ".claude"), os.path.join(root, "company-docs"), here):
        if os.path.exists(os.path.join(base, t)):
            return True
    if os.path.isdir(os.path.join(main, ".git")) or os.path.isfile(os.path.join(main, ".git")):
        return subprocess.run(["git", "-C", main, "cat-file", "-e", f"origin/main:{t}"], capture_output=True, timeout=30).returncode == 0
    return False


def dead_paths(files, rel, root, home):
    main = os.path.join(root, "code_repo", "main")
    names = name_index(root, home, main)
    out = []
    for path in files:
        for i, raw in enumerate(read_lines(path), 1):
            line = re.sub(r"https?://\S+", "", raw)
            for m in PATH_RE.finditer(line):
                tok = m.group(1).rstrip(".")
                first = tok.split("/")[0]
                if SKIP_TOKEN.search(tok) or tok.endswith(".exe") and "/" not in tok or not (re.search(r"\." + EXT + "$", tok) or first in TOP):
                    continue
                if re.sub(r"[가-힣]+$", "", tok).rstrip("/") in TOP:   # 폴더 이름 뒤에 한글 조사가 붙은 글(예: memory/가), 폴더 가리킴이 아님
                    continue
                if not exists(tok, root, home, main, names, os.path.dirname(path)):
                    out.append(f"{rel(path)}:{i} {tok}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--home", default=os.path.expanduser("~"))
    ap.add_argument("--config", default=os.path.join(HERE, "rulecheck.tsv"))
    a = ap.parse_args(argv)
    root, home = os.path.normpath(a.root), os.path.normpath(a.home)
    if not os.path.isdir(os.path.join(home, ".claude")) and os.path.isdir("~/.claude"):
        home = "~"
    targets, limits = load_config(a.config, home)
    files = sorted({f for t in targets for f in expand(t, root, home)})
    if not files:
        print("설정 오류: 대상 파일 0개")
        return 2

    def rel(path):
        p = os.path.normpath(path).replace("\\", "/")
        r, h = root.replace("\\", "/") + "/", home.replace("\\", "/") + "/"
        return p[len(r):] if p.startswith(r) else "~/" + p[len(h):] if p.startswith(h) else p

    dup = duplicates(files, rel)
    dead = dead_paths(files, rel, root, home)
    big = []
    for pattern, cap in limits:
        for f in expand(pattern, root, home):
            size = os.path.getsize(f)
            if size > cap:
                big.append(f"{rel(f)} {size} B, 상한 {cap} B")
    print(f"지침 파일 {len(files)}개: 겹친 줄 {len(dup)}, 없는 경로 {len(dead)}, 상한 넘음 {len(big)} 알림만")
    for x, y in dup:
        print(f"겹침 {x} {y}")
    for x in dead:
        print(f"없는 경로 {x}")
    for x in big:
        print(f"알림 상한 넘음 {x}")
    return 1 if dup or dead else 0


if __name__ == "__main__":
    sys.exit(main())
