---
name: tagteam
description: Use when the user mentions TagTeam (its installer, monitor or tagteam.py, ~/.tagteam/config.json), switching between Claude Code, Gemini (Google Antigravity app or agy CLI), the Grok CLI, OpenAI Codex (Codex app and CLI) and Grok Build (formerly Cursor: desktop app and cursor-agent CLI) when a usage limit runs out, adding or removing an AI from the sync, continuing a Claude conversation in Gemini, Grok or Codex (or one of theirs in Claude), conversations missing on one side, a "## Handoff to ..." message, ~/.gemini (GEMINI.md, config/skills.json, hooks.json), ~/.grok (AGENTS.md, config.toml, sessions), ~/.codex (AGENTS.md, hooks.json, codex resume), "trajectory not found", "trajectory db is not initialized", Grok Build/Cursor chats missing after the 3.32 update (agent host, ~/.grok/agent-host-daemon), or pausing the sync while editing the scripts (dev.py).
---

# TagTeam: one conversation across Claude Code, Gemini, Grok, Codex and Grok Build (Cursor)

## Overview
The user alternates between Claude Code, Google Antigravity (Gemini; app and `agy` CLI), the Grok CLI and OpenAI
Codex (app and CLI, sharing `~/.codex`) when one of them hits its usage limit. TagTeam keeps the five in step (Grok Build, formerly Cursor: the `cursor-agent` CLI, chats in `~/.cursor/chats`, and the desktop app, chats in its agent host `~/.grok/agent-host-daemon/sessions` since 3.32):
- **Environment:** Gemini and Grok read the same rules (`~/.claude/CLAUDE.md`), skills, Claude plugins and MCP
  servers, by reference (`scripts/instalar.py`); Codex gets a generated block in `~/.codex/AGENTS.md` pointing at the
  same rules.
- **Conversations, every direction:** Claude sessions appear in Antigravity (app and CLI), in Grok and in Codex; theirs
  appear in `claude --resume` as "[Antigravity] …" / "[Grok] …" / "[Codex] …" / "[Cursor] …" (`scripts/sincronizar.py`, driven by
  hooks on all sides) and are relayed to the others in the same run.
- **Handoff:** near the limit, the agent writes "## Handoff to …" (Request, Done, In progress, Next step, Watch out).

## How to operate
- Setup and monitor: `python -I scripts/tagteam.py` (Start Menu: "TagTeam"). First run = wizard (pick AIs and options,
  install with progress); afterwards a live monitor (health, chats per AI, runs, errors) with keys to sync now, dry run,
  change AIs or options, repair, log, update, uninstall. `--simples` (numbered prompts), `--status` (print and exit).
- What is synced and installed lives in `~/.tagteam/config.json` (`scripts/config.py`): conversations and environment
  per AI, CLI installs, working folder, shortcuts (admin / no approval), status line, handoff and %, excluded folders.
  No file = everything on, as before. `TAGTEAM_WORKSPACE` and `TAGTEAM_HANDOFF_THRESHOLD` still win.
- Re-apply the environment (new plugin, new skill, new PC): `python -I scripts/instalar.py [--seco] [--progresso]`;
  `--desinstalar` takes out everything TagTeam wrote (no conversation is deleted). The Claude `SessionStart` hook
  already runs it.
- Sync by hand: `python -I scripts/sincronizar.py [--direcao antigravity|claude|grok|claude-de-grok|codex|claude-de-codex|cursor|claude-de-cursor] [--sessao|--cascade|--grok|--codex|--cursor <id>] [--seco] [--forcar]`.
- Tests: `python -m unittest discover -s scripts -p "test_*.py"`.
- Editing the scripts: hooks run them in place, through `rodar.py`. Before changing what a run writes or deletes in
  another AI's storage, `python -I scripts/dev.py pausar "why"` (automatic runs then write nothing; expires in 8 h);
  test by hand (`sincronizar.py --seco` and manual runs still work); `python -I scripts/dev.py liberar` runs the suite
  and lifts the pause only when it is green.
- Log: `%TEMP%\tagteam\sincronizar.log` (written in one block per run by `rodar.py`). State per PC:
  `~/.tagteam/estado-<PC>.json`; one JSON line per run in `~/.tagteam/eventos-<PC>.jsonl` (what the monitor reads).

## Rules of the sync
- A conversation that changed at the source is rewritten at the destination, never duplicated.
- A pure mirror never goes back (markers: `entrypoint` `antigravity-import`/`grok-import`/`codex-import`,
  `claude_import` table, `claude_import.json`; in Codex, imported turns have `external-import-turn-N`/`rollout-N` ids
  and turns made in Codex have UUID ids).
- Single-lineage fast-forward: continuing a copy in another AI when the Claude session has not moved appends only the
  new turns onto the same Claude session (replacing superseded copies cleanly across all AIs, zero duplicates).
- One conversation, conflict-safe merge: if both sides received new turns before syncing (true concurrent divergence),
  nothing is overwritten and nothing is forked: the other AI's new turns are appended to the end of the same Claude
  session. "Changed since written" is decided by the file mark (size + mtime), never by counting turns (each AI groups
  messages differently). A source that only finished writing a turn (no new text) does not touch the session.
- A copy deleted at the destination does not come back (only with `--forcar`). Automated Claude sessions (`claude -p`,
  SDK) are skipped.
- An AI unchecked in `config.json` is skipped by the sync and its hook does nothing; chats from an excluded folder
  (and its subfolders) and chats whose first request starts with `[orquestrador]` are mirrored in no direction.

## When continuing a conversation from another AI
Look for the final "## Handoff to …" message and follow its *Next step*. If there is none, first write those five lines
yourself from the last messages, then continue.

## Never
- Swap a conversation's `.db` under the Antigravity app while it is open (use the local server: `LoadTrajectory`,
  `DeleteCascadeTrajectory`).
- Recreate with the **same id** a conversation the app just deleted (it remembers the id until restart).
- Edit the generated `~/.gemini/GEMINI.md`, `~/.grok/AGENTS.md` or the marked block of `~/.grok/config.toml`: edit the
  templates in `references/` or `instalar.py`.

## Common errors
| Symptom | Cause | Fix |
|---|---|---|
| `trajectory db is not initialized` | `.db` without `PRAGMA user_version=1` | written from a native template; send one "hi" in Antigravity so a template exists |
| CLI: `trajectory not found` | the conversation belongs to the app | TagTeam writes a copy into the CLI folder too |
| Grok: "This session's folder no longer exists" | the session's working folder doesn't exist on this PC | remapped to `TAGTEAM_WORKSPACE` (default: home) |
| Grok session never reaches Claude, log has only the header | Grok runs hooks in a Windows job that kills child processes and refuses breakaway | inside Grok TagTeam runs synchronously (60 s budget, hook `timeout = 75`) |
| Antigravity hook doesn't run | `NoDefaultCurrentDirectoryInExePath=1` | command is `.\gancho-antigravity.cmd` (already written that way) |
| Nothing happens on a PC | Antigravity has no native conversation yet | open it and send "hi" once |
| Codex conversation never reaches Claude | Codex runs hook commands through PowerShell (a quoted path alone is just a string) or the hook is not trusted | `instalar.py` writes `& "python.exe" -I "gancho_codex.py"` and marks only its own hooks as trusted through Codex's API |
| Grok Build / Cursor app list empty after updating to 3.32 | the app moved chats to its agent host and its one-time migration skips chats without the agent's conversation state (`listing:no-head` in `agent-host-import-ledger.json`) | TagTeam 0.6+ rewrites the copies with the state and clears them in the ledger; with the app closed, one sync run, then open the app |
| Chats made in `grok` / `cursor-agent` 2.x never reach Claude; each chat listed twice in the CLI | updating `cursor-agent` installs the unified Grok CLI 2.x (`~/.grok/bin/agent-host.exe`): both commands are one program and keep chats in `~/.grok/agent-host/sessions`; copies in `~/.cursor/chats` don't open there | TagTeam 0.7.4+ reads the agent host (`grok_host.py`) and stops writing `~/.cursor/chats` copies while `cursor-agent` is unified; 0.7.6+ also deletes the old copies already in Claude and in Grok |
| "Grok --resume" missing from the Start menu | Start shows one entry for shortcuts with the same target and arguments, and with a unified `cursor-agent` "Cursor CLI --resume" opens the same picker | since 0.7.6 every shortcut passes its own name as the window title (`wt --title`), so the arguments differ |
| A Codex app chat stops at its first message in Claude | with the app open, Codex appends turns without bumping the thread's `updatedAt` (or the rollout mtime), so the hook saw it as unchanged | since 0.7.8 the change stamp is `updatedAt` + rollout size; a chat already stuck: `sincronizar.py --direcao claude-de-codex --codex <id> --forcar` |
| Console windows open when the Grok Build app starts | its agent worker starts stdio MCP servers with a visible console (`node.exe`, `wsl.exe`…) | `instalar.py` routes every local `.exe` server through `mcp_oculto.py` under `pythonw` |
| `c>x recusadas_pelo_codex` | Codex's importer skips, silently, sessions whose working folder doesn't exist on this PC | TagTeam imports a trimmed copy with this PC's folder (`codex.preparar`) |

Deep dive: `docs/HOW-IT-WORKS.md`.
