#!/usr/bin/env python3
"""Bash 와 PowerShell 훅 모음 디스패처 (PreToolUse). 실행: python -I -S tools/hooks/dispatch-next.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
하는 일: 훅 여덟 개를 파이썬 기동 한 번으로 돈다. 각 훅 파일을 import 해 main() 을 지금 순서대로 부르고, 첫 거부(permissionDecision deny 또는 rc 0 아님)에서 그 출력과 rc 로 멈춘다.
순서: no-parent-delete, no-fixed-sleep, no-background-run, no-repo-wide-find, no-inline-edit, no-kill-by-name, no-org-words-in-commit, no-lead-handwork. 프로젝트 고유 훅은 이 목록에 더한다.
거부가 없으면 훅들이 낸 additionalContext 를 한 줄 JSON 으로 모아 낸다. 훅 파일을 찾지 못하거나 깨져도 그 훅만 건너뛴다. 판정과 문구는 각 훅이 가진다.
시험 때 훅 폴더를 바꾸려면 첫 인자로 준다.
"""

import importlib.util
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ORDER = ("no-parent-delete", "no-fixed-sleep", "no-background-run", "no-repo-wide-find",
         "no-inline-edit", "no-kill-by-name", "no-org-words-in-commit", "no-lead-handwork")


class Sink(io.TextIOWrapper):
    def __init__(self):
        self.raw_buf = io.BytesIO()
        super().__init__(self.raw_buf, encoding="utf-8", newline="")

    def reconfigure(self, **kw):  # 훅이 stdout 을 utf-8 로 바꾸려 부른다. 이미 utf-8
        pass

    def text(self):
        self.flush()
        return self.raw_buf.getvalue().decode("utf-8", "replace")


def call(path, raw):
    spec = importlib.util.spec_from_file_location("hook_" + os.path.basename(path)[:-3].replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out, err = Sink(), Sink()
    real = sys.stdin, sys.stdout, sys.stderr
    sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
    sys.stdout, sys.stderr = out, err
    try:
        rc = mod.main()
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally:
        sys.stdin, sys.stdout, sys.stderr = real
    return rc or 0, out.text(), err.text()


def emit(text):
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else HERE
    raw = sys.stdin.buffer.read()
    context = []
    for name in ORDER:
        try:
            rc, out, err = call(os.path.join(root, name + ".py"), raw)
        except Exception:
            continue
        deny = rc != 0
        if out.strip():
            try:
                hso = json.loads(out).get("hookSpecificOutput", {})
            except Exception:
                hso = {}
            if hso.get("permissionDecision") == "deny":
                deny = True
            elif hso.get("additionalContext"):
                context.append(hso["additionalContext"])
        if deny:
            emit(out)
            if err:
                sys.stderr.buffer.write(err.encode("utf-8"))
            return rc
    if context:
        emit(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                "additionalContext": "\n".join(context)}}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
