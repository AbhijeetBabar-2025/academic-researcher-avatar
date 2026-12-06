#!/usr/bin/env node
// Compact session handoff notes for any AI model (or human) picking up this project.
//   node session-notes.mjs end    SessionEnd hook: reads hook JSON on stdin, appends one entry to docs/SESSION_NOTES.md
//   node session-notes.mjs start  SessionStart hook: prints a short digest of the notes so the new session has context
// Zero dependencies (Node 18+). Never blocks a session: failures are reported on stderr and exit 0.
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const NOTES_REL = 'docs/SESSION_NOTES.md';
const LOG_HEADING = '## Session log';
const MAX_ENTRIES = 12;
const MAX_PROMPTS = 5;
const EDIT_TOOLS = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit']);

const SKELETON = `# Session Notes

> Compact handoff for any AI model or human. Read this before starting work.
> "Current state" is maintained by the agent (run /save-notes or follow AGENTS.md).
> "Session log" is appended automatically when a Claude Code session ends. Newest first, last ${MAX_ENTRIES} kept.

## Current state
- Focus: none yet
- Done: none yet
- Next: none yet
- Decisions: none yet
- Gotchas: none yet
- Blocked: none

${LOG_HEADING}
`;

const SECRET_PATTERNS = [
  [/\b(?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}/g, '[redacted]'],
  [/\bgh[pousr]_[A-Za-z0-9]{20,}/g, '[redacted]'],
  [/\bAKIA[0-9A-Z]{16}\b/g, '[redacted]'],
  [/\bxox[abpr]-[A-Za-z0-9-]{10,}/g, '[redacted]'],
  [/\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/g, '[redacted]'],
  [/((?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*)\S+/gi, '$1[redacted]'],
];

export function redact(text) {
  return SECRET_PATTERNS.reduce((t, [re, rep]) => t.replace(re, rep), text);
}

function oneLine(text, max) {
  const flat = redact(text.replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, ' ').replace(/\s+/g, ' ').trim());
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat;
}

function promptFromUser(content) {
  const text = typeof content === 'string'
    ? content
    : Array.isArray(content) ? content.filter((b) => b?.type === 'text').map((b) => b.text).join(' ') : '';
  const command = text.match(/<command-name>([^<]+)<\/command-name>/);
  if (command) {
    const args = text.match(/<command-args>([^<]*)<\/command-args>/)?.[1] ?? '';
    return oneLine(`${command[1]} ${args}`, 120);
  }
  if (!text.trim() || /^\s*(<local-command|<command-|\[Request interrupted|Caveat:)/.test(text)) return '';
  return oneLine(text, 120);
}

export function summarizeTranscript(transcriptPath) {
  const out = { prompts: [], edited: new Set(), lastText: '', startedAt: null };
  if (!transcriptPath || !existsSync(transcriptPath)) return out;
  for (const line of readFileSync(transcriptPath, 'utf8').split('\n')) {
    if (!line.trim()) continue;
    let entry;
    try { entry = JSON.parse(line); } catch { continue; } // partial last line while the session closes
    if (entry.isSidechain) continue;
    out.startedAt ??= entry.timestamp ?? null;
    const content = entry.message?.content;
    if (entry.type === 'user' && !entry.isMeta) {
      const prompt = promptFromUser(content);
      if (prompt) out.prompts.push(prompt);
    } else if (entry.type === 'assistant' && Array.isArray(content)) {
      for (const block of content) {
        if (block?.type === 'text' && block.text?.trim()) out.lastText = block.text;
        if (block?.type === 'tool_use' && EDIT_TOOLS.has(block.name)) {
          const file = block.input?.file_path ?? block.input?.notebook_path;
          if (file) out.edited.add(file);
        }
      }
    }
  }
  return out;
}

function git(cwd, args) {
  try {
    return execFileSync('git', ['-C', cwd, ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 3000 }).trim();
  } catch {
    return null; // not a git repo, or git missing: the entry just omits git lines
  }
}

function listFiles(files, max) {
  const shown = files.slice(0, max).join(', ');
  return files.length > max ? `${shown} (+${files.length - max})` : shown;
}

export function buildEntry({ projectDir, sessionId, reason, summary, now = new Date() }) {
  const lines = [];
  const branch = git(projectDir, ['rev-parse', '--abbrev-ref', 'HEAD']);
  const head = git(projectDir, ['rev-parse', '--short', 'HEAD']);
  const stamp = now.toISOString().slice(0, 16).replace('T', ' ');
  const where = branch ? ` · ${branch}@${head ?? 'none'}` : '';
  lines.push(`### ${stamp} UTC · ${(sessionId ?? 'unknown').slice(0, 8)}${where} · ${reason ?? 'end'}`);

  const prompts = summary.prompts;
  if (prompts.length) {
    const picked = prompts.length > MAX_PROMPTS ? [...prompts.slice(0, 2), '…', ...prompts.slice(-(MAX_PROMPTS - 2))] : prompts;
    lines.push(`- asked: ${picked.join(' | ')}`);
  }
  const edited = [...new Set([...summary.edited]
    .map((f) => (path.isAbsolute(f) ? path.relative(projectDir, f) : f))
    .map((f) => (f.startsWith('..') ? `~ext/${path.basename(f)}` : f)))]
    .filter((f) => f !== NOTES_REL);
  if (edited.length) lines.push(`- edited: ${listFiles(edited, 8)}`);

  if (branch && summary.startedAt) {
    const commits = git(projectDir, ['log', `--since=${summary.startedAt}`, '--format=%h %s', '-n', '5']);
    if (commits) lines.push(`- commits: ${commits.split('\n').map((c) => oneLine(c, 70)).join(' | ')}`);
  }
  const status = branch ? git(projectDir, ['status', '--porcelain']) : null;
  if (status) {
    const files = status.split('\n').map((l) => l.slice(3));
    lines.push(`- uncommitted: ${listFiles(files, 6)}`);
  }
  if (summary.lastText) lines.push(`- ended with: ${oneLine(summary.lastText, 280)}`);
  return lines.join('\n');
}

export function insertEntry(notes, entry) {
  const base = notes.includes(LOG_HEADING) ? notes : `${notes.trimEnd()}\n\n${LOG_HEADING}\n`;
  const at = base.indexOf(LOG_HEADING) + LOG_HEADING.length;
  const head = base.slice(0, at);
  const entries = base.slice(at).split(/\n(?=### )/).map((e) => e.trim()).filter((e) => e.startsWith('### '));
  const kept = [entry, ...entries].slice(0, MAX_ENTRIES);
  return `${head}\n\n${kept.join('\n\n')}\n`;
}

export function digest(notes, entries = 3) {
  const at = notes.indexOf(LOG_HEADING);
  const state = (at === -1 ? notes : notes.slice(0, at)).replace(/^# .*\n+(> .*\n)*/m, '').trim();
  const log = at === -1 ? [] : notes.slice(at + LOG_HEADING.length).split(/\n(?=### )/).map((e) => e.trim()).filter((e) => e.startsWith('### '));
  const recent = log.slice(0, entries);
  return [
    `Project session notes (${NOTES_REL}). Keep "Current state" up to date before you finish; details in AGENTS.md.`,
    state,
    recent.length ? `## Recent sessions\n${recent.join('\n\n')}` : '',
  ].filter(Boolean).join('\n\n');
}

function projectDirFrom(input) {
  return process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
}

function readStdinJson() {
  try {
    const raw = readFileSync(0, 'utf8');
    return raw.trim() ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function main(mode) {
  if (mode === 'start') {
    const notesPath = path.join(projectDirFrom({}), NOTES_REL);
    if (existsSync(notesPath)) process.stdout.write(`${digest(readFileSync(notesPath, 'utf8'))}\n`);
    return;
  }
  if (mode !== 'end') throw new Error(`unknown mode "${mode}"; use "start" or "end"`);
  const input = readStdinJson();
  const projectDir = projectDirFrom(input);
  const summary = summarizeTranscript(input.transcript_path);
  if (!summary.prompts.length && !summary.edited.size) return; // empty session: nothing worth a note
  const notesPath = path.join(projectDir, NOTES_REL);
  mkdirSync(path.dirname(notesPath), { recursive: true });
  const notes = existsSync(notesPath) ? readFileSync(notesPath, 'utf8') : SKELETON;
  const entry = buildEntry({ projectDir, sessionId: input.session_id, reason: input.reason, summary });
  writeFileSync(notesPath, insertEntry(notes, entry));
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    main(process.argv[2]);
  } catch (err) {
    process.stderr.write(`session-notes: could not update ${NOTES_REL}: ${err.message}. Check the file is writable; notes can also be written by hand with /save-notes.\n`);
  }
}
