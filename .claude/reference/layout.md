# Repository layout and app timeline

*Read this when you need to know where something lives or which app does what.*

## App Timeline
- before (welcome + consent; online: external-ID + device capture)
- intro (instructions + quiz; optional tab-monitor arming page)
- main (experimental game; optional tab monitor + passive capture)
- outro (endings: normal / disqualified / no-consent; demographics + payment; optional pilot feedback)

## Repository layout
The project root holds the four oTree apps plus a small set of top-level items:

| Item | What it's for |
| --- | --- |
| `before/` `intro/` `main/` `outro/` | the four oTree apps, run in this order (see App Timeline). `intro/` also holds `generate_instructions_preview.py`. |
| `_static/` | shared CSS/JS/HTML/images (the design system and `template.html`). |
| `scripts/` | operational scripts: `start.sh`, `prelaunch_check.py` (config guard), `predeploy_check.sh`/`.py` (upgrade gate), `export_data.py`, `format_session_data.py`, `set_up_otree.bat`. |
| `scripts/tests/` | HTTP-driven flow tests, escaping/frozen-config regressions, and the browser render check (see "Testing"). |
| `scripts/site_previews/` | builds the six self-contained screen previews the academic website embeds, from the live template (`build_site_previews.py`), plus the measured check that they render uncut and at one shared scale (`check_site_previews.py`). Five are participant screens built from `bodies/`; the sixth is the experimenter monitor, which is rendered by the dashboard's own JavaScript over the invented session in `monitor_session.py` and then frozen, so that step needs Playwright. Output lands in gitignored `_ai/site_previews/`. Re-run after changing `_static/global/css/` — or, for the monitor, `core/experimenter_dashboard.py`. |
| `docs/` | **the tracked reference a copied study inherits** — start at `docs/README.md`. The data codebook (`CODEBOOK.md`, every exported column and exit code). Hosting an online study, running one on Prolific, the design principles (`conventions.md`), the headless-Chromium recipe the render checks need, the open Postgres gaps, a group-matching reference implementation, and the experimenter-dashboard brief as it was specified. |
| `.claude/` | agent-facing material, tracked in git but kept out of the Docker image: the decision log `decisions/` (topic files indexed by `decisions/README.md`, and `_study_stub.md`, which a forked study copies to `decisions/study.md` for its own decisions), the topic reference and the skills below. `.claude/settings.local.json` is gitignored. |
| `.claude/reference/` | the detailed reference by topic, split out of the old README and CLAUDE.md: setup, layout, editing a study, parameters, entry and identity, participant flow, payments, dashboard, testing, build and deploy, styling, bug patterns. Indexed from `CLAUDE.md`. |
| `.claude/skills/` | authoring playbooks as Claude Code skills, one folder per skill with a `SKILL.md`: writing the task, instructions, quiz, welcome and consent, tests, and hosting a Prolific study. Index: `.claude/skills/README.md`. |
| `_templates/` | templates rendered OUTSIDE oTree's page system. Currently `room_welcome.html`, the styled room entry gate (see "The room welcome gate"). |
| `settings.py` | oTree settings: session configs, recruitment profiles, feature flags, completion codes. |
| `core/` | the shared runtime modules the apps and `settings.py` import (`from core import common`). oTree puts the project root on `sys.path`, so `core` is importable everywhere; only `settings.py` must sit at the root. One line each below. |
| `core/common.py` | shared, oTree-free helpers used by every app. |
| `core/identity.py` | participant-label identity: one row per external id, and the guard that stops a duplicate label 500-ing at entry. |
| `core/fee_guard.py` | the BOOT guard that refuses to start a build whose session configs (or app source) set oTree's built-in `participation_fee` to anything but 0. One payment ledger: see "Paying participants". Called from `before/__init__.py` beside the payoff guard. |
| `core/payoff_guard.py` | the BOOT guard that refuses to start a build whose app modules write oTree's per-round `player.payoff`. Called from `before/__init__.py`. It exists because the alternative — `AUTO_TABULATE_PAYOFFS=False` making oTree's setter raise — fires inside a participant's request, so on a live upgrade it is a dead page mid-round rather than a data error. |
| `core/experimenter_dashboard.py` | the live operator view at `/experimenter_dashboard` (see "Experimenter dashboard"). |
| `core/data_download.py` | the dashboard's **Download data** button: plain CSV files from one press (see "Download data" under "Experimenter dashboard"). |
| `core/data_columns.py` | what the Download data button makes, set in code: the switch `DOWNLOAD_DATA_BUTTON`, the function `download_files`, then the column lists and the template's rules, in one plain module (no oTree, no pandas, no web code). `scripts/format_session_data.py` uses the lists only. |
| `core/buildinfo.py` | reads the build stamp (`BUILD_INFO.json`, written at the root by `scripts/write_build_info.py`) and gives each participant their `build_sha`. |
| `core/dot_bi.py` | the dot-counting bot-detection challenge (with `_static/global/js/dot_bi.js`). |
| `core/health.py` | the unauthenticated `/health` route a deploy gate reads. |
| `core/otree_routes.py` | the one implementation that appends extra routes (dashboard, /health, Download data) to oTree's app. |
| `core/devicelock.py` | the device lock after consent: an excluded device (the entry allow-list's own predicate) gets a "continue on the device you started on" overlay page instead of the study page, ending nothing (`DeviceLockedPage`, inherited by every monitored page); on Prolific the overlay also offers a way out (exit `-10`). |
| `aidetection/` | AI-use / bot detection ported from the Experts study (2026-12-06, iteration 2 2026-12-07), every module OFF by default but the attestation buttons ('hidden'): `config.py` (THE one settings block, spread into SESSION_CONFIG_DEFAULTS), `hooks.py` (what the one-line hooks in `core/`, `before/`, `outro/` and the templates call), `agentmarker.py` (AI-panel markers, exit `-9`, pre-agreement record-only on `before`), `inputtrace.py` (the input tracer, iteration 4: pointer path, clicks, keystroke times, value changes per page load in `input_log`, live / POST / `/inputtrace_beacon` through the screen recorder's store; `telemetry_welcome` / `telemetry_quiz` are derived from it at the POST, `page_watch` / `page_trace` at export (never stored), the `input_*` summary columns as it arrives; on every page in both profiles), `aitick.py` (the required AI tick), `attest.py` (attestation buttons), `dotbi_retry.py`, `decoy.py` (welcome decoy split), `screenrec.py` (the screen recorder, iteration 3: one event stream per page load in `screen_log`, live / POST / `/screenrec_beacon`, the reader columns and the focus trace derived from it), `triggers.py` (the trigger engine: levels off / record / warn / remove, arming, THE LAB CAP, the tab monitor's counting core, the side-panel trigger), `aiselfreport.py` (the self-report page), `html/` (the partials). Its scripts are in `_static/aidetection/` (oTree serves static only from `_static/`). Read its `README.md`. The template's older bot detection (decoy, DOT-BI) stays in `core/`. |
| `core/livechannel.py` | the shared live channel: message types other features register on every monitored page's live socket (answered before the tab monitor), and the one page-index helper that tells a stale tab apart. |
| `core/page_clock.py` | the server-side round clock: `TimedPage`, the time limit a reload cannot reset (with `_static/global/js/page_clock.js` and `_static/global/html/round_topbar.html`). |
| `core/participant_tab_monitor.py` | the participant-side tab-monitor page bases and their boot guard. |
| `README.md` `CLAUDE.md` `.claude/decisions/` `docs/conventions.md` `docs/CODEBOOK.md` | the five key documents (only the first two sit at the root): short human entry point, rules for agents (with the `.claude/reference/` topic index), decision record, design principles, data codebook. |
| `previews/Preview_Instructions.command` | double-clickable (macOS): view the instructions as a coauthor would, with **no terminal** — see "Collaborating on the instructions flow". The only tracked file in `previews/`; it sits next to the output it writes. |
| dotfiles | `.gitignore`, `.gitattributes`, etc. |

Not tracked in git: `_ai/` (agent scaffolding — pilot snapshots, performance reviews, audits), `previews/` (regenerable instruction previews; only the launcher is tracked), `todo.json`, `.claude/settings.local.json`, the SQLite DB, `__pycache__`, and OS cruft. Reference material a copied study genuinely needs is tracked in **`docs/`** instead — start at `docs/README.md` if you are running a study rather than editing the template.

## Pages by app (edit guidance)
- before
  - `before/startpage.html`: waiting page while participants take a seat; experimenter must move participants beyond; usually leave as-is unless you need different holding text.
  - `before/welcome+consent.html`: welcome and consent; should be edited to match your approved consent language.
- intro
  - `intro/instructions_text.html`: only file to edit for instructions; each `<div class="instruction-block">` you add here is displayed as its own page automatically.
  - `intro/quiz_items.py`: edit questions, choices, and correct answers; updates flow into the quiz automatically.
  - `intro/templates/` (`instructing.html`, `quiz.html`): template shells; typically do not edit.
- main
  - `main/`: This folder contains the core logic and code for your experimental task. Place the main game code, task logic, and any files that control the experiment's core flow here.
- outro
  - `outro/Results.html`: built-in results summary showing per-round payoffs and total payment; generally leave untouched. To update how payment is calculated, edit the function in `outro/payment_rule.py`.
  - `outro/Demographics.html`: collects and verifies IBAN numbers and other basic demographic questions; edit here if you need to change the questionnaire.
