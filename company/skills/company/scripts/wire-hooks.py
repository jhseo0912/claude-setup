"""프로젝트 .claude/settings.json 에 company 훅을 연결한다. 여러 번 돌려도 같은 결과.
실행: python -I wire-hooks.py <프로젝트 루트>
- 명령: <이 파이썬> -I <프로젝트 루트>/tools/hooks/<이름>.py, timeout 15
- 이미 있는 tools/hooks/ 연결은 지우고 아래 표대로 다시 넣음. 다른 훅은 건드리지 않음
- Stop 순서: monologue-len, meeting-reschedule, banned-words, permit-wait
- doc-form 은 손으로 돌리는 훅이라 연결하지 않음
"""
import json
import os
import sys

SEND = "mcp__ccd_session_mgmt__send_message|SendMessage"
EDIT = "Edit|Write|MultiEdit|NotebookEdit"
TABLE = [
    ("SessionStart", "startup|resume|clear|compact", ["after-clear"]),
    ("UserPromptSubmit", None, ["drop-side-notes"]),
    ("PreToolUse", "*", ["meeting-file-check"]),
    ("PreToolUse", SEND, ["card-verdict-form", "card-time", "banned-words"]),
    ("PreToolUse", "mcp__ccd_session_mgmt__clear_session", ["clear-gate"]),
    ("PreToolUse", EDIT, ["no-lead-handwork", "no-parent-delete"]),
    ("PreToolUse", "Bash|PowerShell", ["dispatch-next"]),
    ("PreToolUse", "Agent", ["agent-model"]),
    ("Stop", None, ["monologue-len", "meeting-reschedule", "banned-words", "permit-wait"]),
]


def main():
    if len(sys.argv) != 2:
        sys.exit("사용: python -I wire-hooks.py <프로젝트 루트>")
    root = os.path.abspath(sys.argv[1]).replace("\\", "/")
    hooks_dir = root + "/tools/hooks/"
    missing = [n for _, _, names in TABLE for n in names if not os.path.isfile(hooks_dir + n + ".py")]
    if missing:
        sys.exit("tools/hooks/ 에 없는 훅: " + ", ".join(sorted(set(missing))))
    path = os.path.join(root, ".claude", "settings.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    s = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            s = json.load(fh)
    hooks = s.setdefault("hooks", {})
    py = sys.executable.replace("\\", "/")
    for event in list(hooks):  # 지난 연결 지움
        kept = []
        for entry in hooks[event]:
            entry["hooks"] = [h for h in entry.get("hooks", []) if hooks_dir not in h.get("command", "").replace("\\", "/")]
            if entry["hooks"]:
                kept.append(entry)
        hooks[event] = kept
    for event, matcher, names in TABLE:
        entry = {"hooks": [{"type": "command", "command": f'"{py}" -I "{hooks_dir}{n}.py"', "timeout": 15} for n in names]}
        if matcher:
            entry["matcher"] = matcher
        hooks.setdefault(event, []).append(entry)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(s, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"연결 {sum(len(n) for _, _, n in TABLE)}개: {path}")


if __name__ == "__main__":
    main()
