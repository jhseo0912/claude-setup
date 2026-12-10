"""company init 의 자리표시자를 채운다. 여러 번 돌려도 같은 결과.
실행: python -I fill.py <프로젝트 루트> --name <프로젝트 이름> --prefix <대문자 약어>
       [--code-repo <폴더>] [--ops-repo <리포>] [--shared <체크아웃 폴더>] [--owner <조직>] [--doc '<자리표시자>=<경로>' ...]
- 문서(company-docs, CLAUDE.md, .claude/output-styles): <프로젝트>, <PRJ>, <prj>, <프로젝트 루트>, <코드 리포>, <운영 리포>, <공용 체크아웃>, <owner>, --doc 로 준 것
- 코드(tools/hooks, tools/session): 낱말 PRJ, .prj, code_repo, ops_repo, shared-checkout, <프로젝트 기록 폴더>, <owner>
- <프로젝트 기록 폴더>: 루트 경로의 영숫자 아닌 글자를 - 로 바꾼 이름. Claude Code 기록 폴더 규칙
- 끝에 아직 남은 프로젝트 자리표시자를 찍는다
"""
import argparse
import os
import re
import sys

NAME_OK = re.compile(r"^[A-Za-z0-9_-]+$")
DOC_DIRS = ("company-docs", os.path.join(".claude", "output-styles"))
CODE_DIRS = (os.path.join("tools", "hooks"), os.path.join("tools", "session"))
LEFT_RE = re.compile(r"<(프로젝트[^<>\n]{0,40}|PRJ|prj|코드 리포|운영 리포|공용 체크아웃|owner|[^<>\n]{1,20} 문서|제품 한 줄)>")


def files(root, dirs, exts):
    for d in dirs:
        for base, _, names in os.walk(os.path.join(root, d)):
            for n in names:
                if n.endswith(exts):
                    yield os.path.join(base, n)


def edit(path, fn):
    with open(path, encoding="utf-8", newline="") as fh:
        old = fh.read()
    new = fn(old)
    if new != old:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--name", required=True)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--code-repo")
    ap.add_argument("--ops-repo")
    ap.add_argument("--shared")
    ap.add_argument("--owner")
    ap.add_argument("--doc", action="append", default=[])
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    for v in (a.prefix, a.code_repo, a.ops_repo, a.shared, a.owner):
        if v and not NAME_OK.match(v):
            sys.exit(f"영문, 숫자, _, - 만 쓴다: {v}")
    records = re.sub(r"[^A-Za-z0-9]", "-", root)
    doc_map = {"<프로젝트>": a.name, "<PRJ>": a.prefix, "<prj>": a.prefix.lower(), "<프로젝트 루트>": root.replace("\\", "/")}
    for key, val in (("<코드 리포>", a.code_repo), ("<운영 리포>", a.ops_repo), ("<공용 체크아웃>", a.shared), ("<owner>", a.owner)):
        if val:
            doc_map[key] = val
    for pair in a.doc:
        k, _, v = pair.partition("=")
        if not (k.startswith("<") and k.endswith(">") and v):
            sys.exit(f"--doc 는 '<자리표시자>=<값>' 꼴: {pair}")
        doc_map[k] = v
    code_subs = [(re.compile(r"\bPRJ\b"), a.prefix), (re.compile(r"\.prj\b"), "." + a.prefix.lower()),
                 (re.compile(re.escape("<프로젝트 기록 폴더>")), records)]
    for word, val in (("code_repo", a.code_repo), ("ops_repo", a.ops_repo), ("shared-checkout", a.shared), ("<owner>", a.owner)):
        if val:
            code_subs.append((re.compile(r"(?<![A-Za-z0-9])" + re.escape(word) + r"(?![A-Za-z0-9])"), val))

    def doc_fn(t):
        for k, v in doc_map.items():
            t = t.replace(k, v)
        return t

    def code_fn(t):
        for rx, v in code_subs:
            t = rx.sub(v, t)
        return t

    changed = 0
    doc_files = list(files(root, DOC_DIRS, (".md",))) + [p for p in [os.path.join(root, "CLAUDE.md")] if os.path.exists(p)]
    for p in doc_files:
        changed += edit(p, doc_fn)
    code_files = list(files(root, CODE_DIRS, (".py", ".ps1", ".tsv")))
    for p in code_files:
        changed += edit(p, code_fn)
    print(f"바꾼 파일 {changed}개, 기록 폴더 {records}")
    left = {}
    for p in doc_files + code_files:
        with open(p, encoding="utf-8") as fh:
            for m in LEFT_RE.finditer(fh.read()):
                left.setdefault(m.group(0), set()).add(os.path.relpath(p, root))
    for k, v in sorted(left.items()):
        print(f"남음 {k}: {', '.join(sorted(v))[:160]}")


if __name__ == "__main__":
    main()
