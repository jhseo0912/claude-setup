"""company 훅 기본 시험. 가짜 이벤트로 허용과 막음을 본다. 원래 시험 파일은 실제 대화가 들어 있어 빼고 새로 씀
실행: python -I company/hooks/tests/smoke.py <fill.py 로 채운 프로젝트 루트> <쓰지 않는 말 두 줄이 든 파일>
- 막음 기대: banned-words(걸음), agent-model(model 없음), dispatch-next(sleep 30, rm -rf ../), no-background-run
- 틀림이 0 이면 합격. card-time 과 clear-gate 는 그때 시각과 문서에 따라 달라 결과만 찍음
"""
import json, os, subprocess, sys
P = sys.argv[1]; H = P + "/tools/hooks/"
os.environ["BANNED_WORDS_FILE"] = sys.argv[2]
base = {"session_id": "s1", "transcript_path": P + "/none.jsonl", "cwd": P}
def ev(**k): d = dict(base); d.update(k); return d
bash = lambda c: ev(hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": c})
card = lambda body: ev(hook_event_name="PreToolUse", tool_name="SendMessage", tool_input={"to": "x", "message": body})
cases = [
 ("after-clear", ev(hook_event_name="SessionStart", source="startup"), "allow"),
 ("meeting-file-check", bash("ls"), "allow"),
 ("meeting-reschedule", ev(hook_event_name="Stop", stop_hook_active=False), "allow"),
 ("drop-side-notes", ev(hook_event_name="UserPromptSubmit", prompt="hello"), "allow"),
 ("card-verdict-form", card("[INFO] 10:00:00 test"), "allow"),
 ("card-time", card("[DONE] 03:00:00 done"), "?"),
 ("banned-words", card("[DONE] 다음 걸음은 시험"), "deny"),
 ("banned-words", card("[DONE] 다음 단계는 시험"), "allow"),
 ("monologue-len", ev(hook_event_name="Stop", stop_hook_active=False), "allow"),
 ("clear-gate", ev(hook_event_name="PreToolUse", tool_name="mcp__ccd_session_mgmt__clear_session", tool_input={}), "?"),
 ("permit-wait", ev(hook_event_name="Stop", stop_hook_active=False), "allow"),
 ("no-lead-handwork", ev(hook_event_name="PreToolUse", tool_name="Edit", tool_input={"file_path": P+"/a.py"}), "allow"),
 ("agent-model", ev(hook_event_name="PreToolUse", tool_name="Agent", tool_input={"prompt": "x"}), "deny"),
 ("agent-model", ev(hook_event_name="PreToolUse", tool_name="Agent", tool_input={"prompt": "x", "model": "haiku"}), "allow"),
 ("dispatch-next", bash("ls -la"), "allow"),
 ("dispatch-next", bash("sleep 30"), "deny"),
 ("dispatch-next", bash("rm -rf ../"), "deny"),
 ("no-fixed-sleep", bash("sleep 1"), "allow"),
 ("no-background-run", ev(hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "x", "run_in_background": True}), "deny"),
 ("no-parent-delete", ev(hook_event_name="PreToolUse", tool_name="Write", tool_input={"file_path": P+"/b.txt", "content": "x"}), "allow"),
]
bad = 0
for name, event, want in cases:
    r = subprocess.run([sys.executable, "-I", H + name + ".py"], input=json.dumps(event, ensure_ascii=False).encode(), capture_output=True, timeout=30)
    out = r.stdout.decode("utf-8", "replace"); err = r.stderr.decode("utf-8", "replace")
    deny = r.returncode == 2 or '"deny"' in out or '"block"' in out
    got = "deny" if deny else ("error" if r.returncode not in (0, 2) else "allow")
    ok = want == "?" or got == want
    bad += not ok
    msg = (out or err).strip().replace("\n", " ")[:110]
    print(f"{'ok ' if ok else 'BAD'} {name:20} want={want:5} got={got:5} rc={r.returncode} {msg}")
print("틀림", bad)
sys.exit(1 if bad else 0)
