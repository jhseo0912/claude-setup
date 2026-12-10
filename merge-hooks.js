// settings.json에 전역 hook들을 병합한다. 이미 있으면 건드리지 않는다.
const fs = require('fs');
const path = process.argv[2];
if (!path) { console.error('사용법: node merge-hooks.js <settings.json 경로>'); process.exit(1); }

const s = fs.existsSync(path) ? JSON.parse(fs.readFileSync(path, 'utf8')) : {};
s.hooks = s.hooks || {};

const HOOKS = [
  {
    event: 'PostToolUse',
    matcher: 'Write|Edit',
    cmd: 'bash "$HOME/.claude/hooks/md-discipline.sh"',
  },
  {
    event: 'UserPromptSubmit',
    matcher: null,
    cmd: 'bash "$HOME/.claude/hooks/style-reminder.sh"',
  },
  {
    // compact 뒤 주입은 SessionStart matcher compact다. PostCompact는 스키마에 없어 거부된다.
    event: 'SessionStart',
    matcher: 'compact',
    cmd: 'bash "$HOME/.claude/hooks/post-compact.sh"',
  },
];

let changed = false;
for (const { event, matcher, cmd } of HOOKS) {
  s.hooks[event] = s.hooks[event] || [];
  const exists = s.hooks[event].some(m => (m.hooks || []).some(h => h.command === cmd));
  if (exists) { console.log(`${event} hook 이미 등록됨, 변경 없음`); continue; }
  const entry = { hooks: [{ type: 'command', command: cmd, timeout: 10 }] };
  if (matcher) entry.matcher = matcher;
  s.hooks[event].push(entry);
  changed = true;
  console.log(`${event} hook 등록: ${cmd}`);
}

// 새 판에서 없어진 것: 그룹장 시트 훅, caveman 과 i-have-adhd 플러그인. 예전 설치가 남긴 등록을 지운다.
for (const event of Object.keys(s.hooks)) {
  const before = JSON.stringify(s.hooks[event]);
  s.hooks[event] = s.hooks[event]
    .map(m => ({ ...m, hooks: (m.hooks || []).filter(h => !String(h.command || '').includes('group-lead-sheet.sh')) }))
    .filter(m => m.hooks.length);
  if (JSON.stringify(s.hooks[event]) !== before) { changed = true; console.log(`${event} group-lead-sheet 훅 지움`); }
}
for (const name of ['caveman', 'i-have-adhd']) {
  if (s.extraKnownMarketplaces && s.extraKnownMarketplaces[name]) {
    delete s.extraKnownMarketplaces[name]; changed = true; console.log(`${name} marketplace 지움`);
  }
  if (s.enabledPlugins && `${name}@${name}` in s.enabledPlugins) {
    delete s.enabledPlugins[`${name}@${name}`]; changed = true; console.log(`${name} 플러그인 지움`);
  }
}

if (changed) fs.writeFileSync(path, JSON.stringify(s, null, 2) + '\n');
