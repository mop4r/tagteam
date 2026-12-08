# How TagTeam works

TagTeam converts conversations between five native formats and keeps them in step with hooks. Claude Code is the hub:
each AI syncs with Claude, and whatever just arrived from one side is relayed to the others in the same run.

```
              ┌──────────── hooks ────────────┐
   Gemini  ◄──┤  sincronizar.py (state per PC) ├──►  Grok
 (app + agy)  └───────────── ▲ ───────────────┘   (CLI)
                             │
                        Claude Code
                 ~/.claude/projects/*.jsonl
```

| Module | Role |
|---|---|
| `scripts/claude_jsonl.py` | reads Claude JSONL into a neutral `Conversa` (turns, title, cwd, timestamps) |
| `scripts/para_claude.py` | writes a Claude session from Gemini/Grok (`entrypoint` marker, "[Antigravity]"/"[Grok]" title) |
| `scripts/antigravity_db.py` + `pb.py` | reads/writes Antigravity's SQLite + protobuf conversations (lossless protobuf editor) |
| `scripts/servidor_local.py` | talks to Antigravity's local language server (load, rename, delete conversations live) |
| `scripts/grok.py` | reads/writes Grok sessions (`updates.jsonl`, `chat_history.jsonl`, `summary.json`) |
| `scripts/codex.py` | talks to Codex through its official local API (`codex app-server`): list, read, native import |
| `scripts/codex_ambiente.py` | Codex environment = Claude's: skill junctions, native plugins, MCP servers |
| `scripts/sincronizar.py` | the engine: every direction, versions, mirrors, relay, per-PC state |
| `scripts/gancho.py` | Claude Code and Grok hook (throttled; synchronous inside Grok) |
| `scripts/gancho_antigravity.py` | Antigravity `Stop` hook (sync + Gemini quota handoff) |
| `scripts/gancho_codex.py` | Codex `Stop`/`SessionEnd` hook (`~/.codex/hooks.json`) |
| `scripts/cursor.py` | Grok Build (formerly Cursor) agent format: reads and writes the `cursor-agent` CLI chat store (`~/.cursor/chats`) |
| `scripts/cursor_app.py` | writes Claude sessions into the Grok Build desktop app's database (`state.vscdb`), with the agent root it needs to migrate them |
| `scripts/cursor_host.py` | reads the app's agent host sessions (3.32+) and its migration ledger |
| `scripts/gancho_cursor.py` | Grok Build `stop`/`sessionEnd` hook (`~/.cursor/hooks.json`) |
| `scripts/mcp_oculto.py` | starts a stdio MCP server with no console window (used for `wsl.exe` servers in Grok Build) |
| `scripts/dev.py` | development pause: automatic runs write nothing while the scripts are being changed |
| `scripts/passagem.py`, `statusline.py` | handoff near the limit (Claude status line usage, Gemini quota API) |
| `scripts/instalar.py` | environment mirror, hooks, CLIs, shortcuts: a list of steps that follows `config.json`, each one able to undo itself (idempotent) |
| `scripts/config.py` | `~/.tagteam/config.json`: which AIs (chats / environment), CLI installs, folder, shortcuts, status line, handoff, excluded folders |
| `scripts/tagteam.py`, `tela.py` | the setup wizard and live monitor in the terminal (stdlib only: ANSI + `msvcrt`) |
| `scripts/saude.py` | what is installed, hook registered and last call, chats per direction, last runs, health checks |
| `scripts/registro.py`, `rodar.py` | log and `eventos-<PC>.jsonl` written in whole blocks under a file lock |
| `scripts/atualizar.py` | update from the latest GitHub release, on request, verified by SHA-256 |
| `scripts/agy_resume.py`, `grok-resume/` | resume pickers for the `agy` and Grok CLIs |

## Claude Code
- `~/.claude/projects/<cwd with non-alphanumerics as ->/<session>.jsonl`. On Windows `C--x` and `c--x` are the same
  folder (case-insensitive file system).
- Titles: `ai-title` / `custom-title` lines. Generated sessions chain messages by `parentUuid`, alternate roles
  (consecutive replies are merged) and carry `entrypoint: "antigravity-import"` or `"grok-import"`.
- Automated sessions (`claude -p`, SDK, `entrypoint` starting with `sdk`) are not synced.

## Gemini — Google Antigravity (app and `agy` CLI)
- One SQLite per conversation: `~/.gemini/antigravity/conversations/<cascade>.db` (app) and the same format under
  `~/.gemini/antigravity-cli/` (CLI), plus an index `conversation_summaries.db`.
- `PRAGMA user_version = 1` is required ("trajectory db is not initialized" otherwise).
- `steps.step_payload` is protobuf without a public schema: type **14** = user message, **15** = assistant reply
  (text, reasoning, tool calls), **132** = tool result (skipped).
- TagTeam builds each conversation from a **native conversation used as a template**, swapping only text, ids and
  timestamps, so the result is byte-compatible with what the app writes. A `claude_import` table marks imported ones.
- With the app open, writes go through its local language server (`LoadTrajectory`, `UpdateConversationAnnotations`,
  `DeleteCascadeTrajectory`; port and CSRF token from `daemon/hub_<port>.json`). With the app closed, files and the
  index are written directly.
- Gotchas: `DeleteCascadeTrajectory` answers before it finishes, and the app refuses a deleted id until restart, so every
  update gets a **new versioned id** (written first, old one removed after). The CLI cannot open app conversations
  ("trajectory not found"), so TagTeam writes one copy per store.
- The Antigravity hook runs through `cmd /c` in the `hooks.json` folder: the command is relative and prefixed with
  `.\` because `NoDefaultCurrentDirectoryInExePath=1` stops `cmd` from searching the current folder.

## Grok CLI (xAI)
- `~/.grok/sessions/<url-encoded cwd>/<id>/`: `updates.jsonl` (source of truth; ACP updates such as
  `user_message_chunk`, `agent_message_chunk`, `tool_call`, `turn_completed`), `chat_history.jsonl` (what the model
  receives) and `summary.json` (title, cwd, counters). TagTeam writes into a `.novo` folder and swaps it in atomically.
- Imported sessions carry `claude_import.json` with the source, the number of turns and the size of the written
  `updates.jsonl`; a different size means the user continued there, so the copy is kept and a new version is created.
- **The working folder must exist** or Grok refuses to resume; folders from another PC are remapped to this one, and to
  `TAGTEAM_WORKSPACE` when they don't exist.
- Grok does not run the hooks in `~/.claude/settings.json` nor read `~/.claude.json`, and it ships Claude plugins
  disabled. `instalar.py` writes a marked block in `~/.grok/config.toml` with `[[hooks.Stop]]`, `[[hooks.SessionEnd]]`,
  `[plugins] enabled` and `[mcp_servers.*]`. Under PowerShell, the first quoted word must be an `.exe` followed by
  arguments (`"python.exe" -I "gancho.py"`).
- Grok runs hooks inside a **Windows job object that kills the whole process tree** when it exits and refuses
  `CREATE_BREAKAWAY_FROM_JOB`. A background child dies mid-sync (in `grok -p` the session ends right after the hook),
  so inside Grok the sync runs synchronously with a 60-second budget. One session takes 1–2 s; `Stop` is throttled to
  once every 2 minutes per session; the first reply held back schedules one run for the end of the window (one per
  window), so the last reply of a conversation is never lost.
- One sync runs at a time (a lock file). A run that finds the lock taken waits up to 20 minutes for its turn, and only
  one run waits per argument set: the others exit, since the waiting one reads everything once it starts.
- `grok sessions list` shows the same list as the resume picker; `grok usage` only works inside the TUI, so there is
  no automatic handoff *from* Grok.
- **Grok CLI 2.x ("unified", December 2026).** Updating `cursor-agent` replaces `~/.grok/bin/grok.exe` with
  `agent-host.exe`, and `grok`, `cursor-agent` and `agent` become **the same program**; nothing records which command
  opened a chat, so all of them count as Grok. New chats live in `~/.grok/agent-host/sessions/<id>/`: `meta.json`
  (`origin`, `title`, `workspacePaths`, `latestRootBlobIdHex`) and `session.sqlite` (`cursorDiskKV`, blobs
  `agentKv:blob:<sha256>`; the root is the old Cursor CLI root, one `f8` per turn, so `grok_host.py` reuses the Cursor
  reader; the title may be only in `ItemTable` `agentHost:listingProjection`). A root equal to the SHA-256 of nothing is
  a chat opened with no message. `session-leases/<id>.lock` holds the pid of the process that has it open.
- The 2.x CLI still opens copies in `~/.grok/sessions`: opening one **migrates it to the agent host under the same id**
  (`origin: migrated-from-renderer-cas`), a snapshot of that moment. TagTeam keeps writing copies there; Grok → Claude
  reads the agent host (a native chat becomes "[Grok] …"; a migrated copy with new questions is appended to the Claude
  session it came from, matched by question text, since the copy may have moved on after the snapshot; otherwise it is
  a mirror), and the `~/.grok/sessions` loop skips ids that migrated. When a newer Claude version is written, the stale
  migrated snapshot is removed, never while it is open or has questions Claude has not received yet. Copies in
  `~/.cursor/chats` do **not** open in the 2.x CLI ("references 1 piece(s) that cannot be read"), so with a unified
  `cursor-agent` TagTeam stops writing them. Since 0.7.6 a full sync (no single-chat filter) also deletes the old
  copies there, one by one and only when the chat is in Claude, has a Grok copy (`~/.grok/sessions` or the agent
  host) and was not continued in the Cursor CLI without reaching Claude; native Cursor chats and copies that fail
  a check stay, counted by reason (`c>u copias antigas …`). The Grok hook (`config.toml`) fires for `cursor-agent`
  too.

## OpenAI Codex (app and CLI)
- The app and the CLI share `~/.codex`; one write shows up in both. TagTeam never touches Codex's databases: it starts
  `codex app-server` (JSON per line over stdio) for each run and kills its process tree at the end.
- **Claude → Codex** uses Codex's own session importer (`externalAgentConfig/import`, type `SESSIONS`): it creates the
  conversation with the session title, appends to the **same** conversation when the source changes, does nothing
  when it didn't, and never brings back a conversation deleted in Codex. Its map (source path → conversation) lives in
  `~/.codex/external_agent_session_imports.json`.
- The importer only accepts sessions under `<home>/.claude/projects` whose **working folder exists on this PC**, and it
  skips the others silently. TagTeam imports a trimmed copy (user/assistant/title lines only) with this PC's folder,
  from a staging folder that is the `USERPROFILE` of the app-server child; the copy is deleted after the import.
- **Turns made in Codex have UUID ids**; imported turns have `external-import-turn-N`, and `rollout-N` when an update
  appends only replies. A conversation with a UUID turn was continued in Codex: when the Claude session also moves on,
  TagTeam forgets the importer's entry so the new Claude version becomes a separate conversation, and the continued one
  stays (and goes to Claude as "[Codex] …"). Codex drops the name of an imported conversation once it is continued;
  TagTeam restores the original title.
- **Codex → Claude**: `thread/list` (only `cli`, `vscode` = app and `appServer`; never `exec`, sub-agents or ephemeral
  threads) and `thread/read` with turns. Only conversations whose `updatedAt` changed are read again.
- Hooks: `~/.codex/hooks.json` (Claude hook format; Codex doesn't read `~/.claude/settings.json`). Codex runs the
  command through **PowerShell**, so it is `& "python.exe" -I "gancho_codex.py"`; without `&` a quoted path is just a
  string and nothing runs. Codex only runs **trusted** hooks: `instalar.py` marks TagTeam's own hooks through the
  official API (`hooks/list` → `config/value/write` on `hooks.state`), never anyone else's.
- **Same environment as Claude** (`scripts/codex_ambiente.py`): one junction per skill in `~/.codex/skills` (Codex
  follows junctions; `skills/extraRoots/set` is not persisted, so junctions it is), Claude's enabled plugins installed
  natively from a *local* marketplace that points at `~/.claude/plugins/marketplaces/<name>` (reinstalled when Claude's
  version is not in Codex's cache yet), and Claude's global MCP servers written with `config/value/write` (Codex's own
  importer only adds servers that are missing, so a changed token would never arrive). Skills Codex copied from an
  earlier import are moved to `~/.codex/skills-desativadas` (nothing is deleted).
- Shortcuts: "Codex" (`--dangerously-bypass-approvals-and-sandbox`) and "Codex --resume" (`codex resume --all`), in
  Windows Terminal as administrator. A new PC gets the CLI from the official installer
  (`https://chatgpt.com/codex/install.ps1`, non-interactive); the app stays with you.

## Versions, mirrors and the relay
1. Changed at the source → rewritten at the destination (same logical conversation, never duplicated).
2. Imported and untouched → never sent back (mirror).
3. Continued at the destination and changed at the source → **new version** next to the continued copy. This is
   exactly what happens when you tag out: every switch becomes a new conversation on the other side.
4. Deleted at the destination → not recreated (unless `--forcar`).
5. What one run imports into Claude from Gemini, Grok or Codex is relayed to the other two in the same run.

## The handoff
- Claude: `statusline.py` stores the `rate_limits` Claude Code sends to the status line; at ≥ 95% (5-hour or 7-day
  window) the `Stop` hook returns `decision: block` once per conversation and limit window.
- Gemini: the Antigravity `Stop` hook asks the local server for `RetrieveUserQuotaSummary` (the quota group of the
  model in use) and returns `decision: continue` with the request.
- The receiving side is told by the generated `GEMINI.md` / `AGENTS.md` to follow the handoff, or to reconstruct it
  from the last messages when there is none.

## Grok Build, formerly Cursor (CLI `cursor-agent` and desktop app)
- Cursor became **Grok Build** at the end of November 2026. The data folders and the `cursor-agent` command did not
  change, so the code and the `[Cursor] …` titles keep the old name.
- Chats live in `~/.cursor/chats/<md5 of the exact working-folder text>/<agentId>/`: `meta.json` plus `store.db`
  (SQLite: `blobs(id = sha256 hex, data)` and `meta(key '0')` = hex JSON with `agentId`, `latestRootBlobId`, `name`).
  The root blob (protobuf) holds the model history (`f1`, JSON role/content blobs) and **one `f8` per turn**.
- **The `--resume` list reads the title from `meta.json` (`title`)**, not from `store.db`; without it every chat shows
  as "New Agent".
- Writing copies the system prompt and context from the newest native chat (the template). A PC with no native chat
  gets no copies until you open the CLI once.
- Copies carry `meta('tagteam') = {source, turns}`: same turn count = mirror (never goes back); more turns = continued
  in Cursor (goes to Claude as "[Cursor] …", and a newer Claude version becomes a new Cursor chat).
- `~/.cursor/hooks.json` runs `gancho_cursor.py` on `stop` and `sessionEnd` (with `-p` only `sessionEnd` fires).
- Environment: Cursor reads `~/.claude/skills`, `~/.codex/skills`, `~/.grok/skills`, `CLAUDE.md` and Claude's enabled
  plugins natively; `instalar.py` writes `~/.cursor/mcp.json` and the claude.ai skill junctions in `~/.cursor/skills`.
- The **desktop app** (3.32+) keeps chats in a local *agent host*: `~/.grok/agent-host-daemon/sessions/<id>/`, with
  `meta.json` (`title`, `workspacePaths`, `isArchived`, `latestRootBlobIdHex`) and `session.sqlite` (table
  `cursorDiskKV`: the same `agentKv:blob:<sha256>` blobs as the CLI plus the agent host's index). Its root is
  `<uint32 LE n><n bytes of JSON>` followed by protobuf; the JSON has `turns: [start, end]` (rows
  `agentHost:turns:<12 digits>`, each the 32-byte id of a `{f1: turn}` blob) and `lastTurn` (the newest turn, outside
  that list). Each turn is the CLI's turn protobuf, so `cursor_host.py` reuses the CLI reader. App → Claude reads these
  sessions **read-only** and sends them as "[Cursor] …" (the app fires the same `~/.cursor/hooks.json`).
- **Migration.** On every start the app migrates chats from its previous database
  (`%APPDATA%\Cursor\User\globalStorage\state.vscdb`, table `cursorDiskKV`: `composerData:<id>`,
  `composerConvHeaders:<id>:<chunk>`, `bubbleId:<id>:<msg>`), but only chats whose `composerData.conversationState`
  holds the agent root (`"~"` + base64 of the same root protobuf the CLI writes, its blobs as `agentKv:blob:<sha256>`
  BLOBs in the same table). What it planned is recorded in `globalStorage/agent-host-import-ledger.json`: chats without
  that state go to `left` with reason `listing:no-head` and are **never tried again**; imported ones go to `held`, and
  an id that is already in the agent host is never migrated twice.
- **Claude → app** (`cursor_app.py`) writes what the app writes for a chat (a `composerHeaders` row, `composerData`,
  the message order and one `bubbleId` per message, copied from a native chat of the installed version with the text
  replaced) **plus the agent root and its blobs**, then removes its own ids from the ledger's `left`/`reasons` so the
  next start migrates them. A copy that is already in the agent host is updated under a new id (`uuid5(session,
  version)`) and the old one is removed; a chat that was made in the app gets a 7-day backup first. Copies written by
  TagTeam 0.5 or older (no root) are rewritten once, even outside the 30-day window. Only while the app is closed; only
  a known `composerData._v`; only folders the app already lists; the 50 most recent sessions of the last 30 days.
  The app's own *Import Claude Code Conversations* finds nothing on Windows: it looks for
  `<home>/.claude/projects/<cwd with "/" replaced by "-">` with the Windows `fsPath`, which never matches the folder
  Claude Code writes.
- A copy records how many questions it had: the same number = mirror (never goes back); more = continued in the app
  (fast-forwarded onto the Claude session, or a new Claude version when Claude moved too). A chat deleted in the app
  after migration (in `held`, no session folder) never comes back. The CLI and the app are separate destinations.
- The app's agent worker starts stdio MCP servers with a visible console. `instalar.py` writes every local server whose
  command is an `.exe` (resolved through `PATH` when it has no folder, like `node`) as `pythonw -I mcp_oculto.py <exe> …`,
  whose child runs with `CREATE_NO_WINDOW` and the same pipes; `.cmd`/`.bat` and remote servers stay as they are.
- The app fires `~/.cursor/hooks.json` (`stop`) for its own chats. As a safety net, a run for one conversation of
  another AI (the Claude hook's `--sessao`, for instance) also checks the agent host and syncs every session whose
  `meta.json` changed since the last look (`vistas_cursor_host` in the state: root id + `updatedAtMs`).

## Setup, options and the monitor

`tagteam.py` is both the installer and the monitor. Without `~/.tagteam/config.json` it runs the wizard: detects Claude
Code and each AI (app and CLI, in the official installers' default paths), lets you check the AIs and the options,
saves `config.json` and runs `instalar.py --progresso`, which prints one JSON line per step (the screen draws the
progress from them; a step that fails does not stop the others). With the file, it is the monitor; it reads, every two
seconds, only local files: `config.json`, the state file, `eventos-<PC>.jsonl` and the hook stamps.

Who obeys `config.json`:
- `sincronizar.py` skips every direction of an AI whose chats are unchecked, and never reads Claude sessions from an
  excluded folder or its subfolders (matched on the Claude project folder name, which loses the difference between a
  separator and `-`: when in doubt the session is excluded). Since 0.7.5 one filter (`_fica_de_fora`) runs on every
  chat in every direction: no message from a person, first request starting with `[orquestrador]` (after the wrappers
  some CLIs add, such as the Grok CLI 2.x `<timestamp>…</timestamp><user_query>`), or a working folder inside an
  excluded folder (the chat's own `cwd`, case-insensitive).
- each hook stamps its last call (`%TEMP%\tagteam\gancho-<ai>.txt`) and does nothing for an unchecked AI.
- the handoff reads the threshold (or that it is off); the status line too.
- `instalar.py`: an unchecked AI loses its hook (the other hooks in the same file stay), its Start Menu shortcuts and
  the blocks or files TagTeam generated (only a file that starts with TagTeam's header is deleted). Its CLI, the plugins
  and MCP servers already copied, and every conversation stay. Shortcuts run as admin and without approval prompts only
  when the options say so. `--desinstalar` does all of that for every AI and also removes the Claude hooks, the status
  line (only TagTeam's), the TagTeam shortcut and `config.json`.

- with `atualizar_clis` on (default for new installs), a setup step runs each checked CLI's own `update` command
  (`agy update`, `grok update`, `codex update`, `cursor-agent update`) at most once every 20 hours, with no window and a
  5-minute limit per CLI; a lock keeps two sessions from updating at once, and a CLI that is open (its executable cannot
  be replaced) fails quietly and tries again the next day. Claude Code updates itself. When the Codex CLI was installed
  with npm and was open during an update, npm leaves the old package in `node_modules/@openai/.codex-<random>`
  (~400 MB); every setup run removes those folders once they have been idle for 10 minutes.

Environment variables still win over the file (`TAGTEAM_WORKSPACE`, `TAGTEAM_HANDOFF_THRESHOLD`), so nothing changes for
an install that predates it.

## Log and events

Hooks start `sincronizar.py` / `instalar.py` through `rodar.py`, which captures the whole output and appends it to the
log in one block, under a file lock, rotating at 512 KB (before, two runs at the same time wrote into the same handle and
their lines interleaved). Every sync run that took the lock, and every installer run that changed something, also
appends one JSON line to `~/.tagteam/eventos-<PC>.jsonl`: arguments, duration, counters, exit code and the last error
lines. While `dev.py pausar` is on, `rodar.py` only logs "paused" and runs nothing (manual runs and `--seco` still
work); `dev.py liberar` runs the test suite and ends the pause only when it is green. The monitor's "where it came from" is derived from the arguments (`--grok`, `--codex`, `--cursor`, `--cascade`,
`--sessao`, or none for a full run).

## Install and update

`docs/install.ps1` (served at `https://mop4r.github.io/tagteam/install.ps1`) finds Python 3.11+ by running each
candidate with stdin closed and a timeout (offers winget if there is none), takes the latest release's
`tagteam-<version>.zip`, checks it against the SHA-256 GitHub publishes for release assets, copies `SKILL.md`, `scripts/`,
`references/`, `assets/`, the READMEs and the license to `~/.claude/skills/tagteam` and opens `tagteam.py`. The monitor's
update does the same in Python (`atualizar.py`), only when asked; a git install is left to `git pull`.
