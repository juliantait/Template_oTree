# aidetection/: AI-use and bot detection

Ported from the Experts study (`Experts/oTree_experts_WTP/aidetection/`) on
2026-12-06, iteration 1. **Every module is OFF by default**: a study that never
switches one on renders, handles and stores nothing new (the one structural
trace is the blank `outro.Player.ai_self_report` column, since oTree cannot vary
columns per session).

- Evidence per signal (what it catches, per agent family, how often it fires on a
  human): Experts `AI_in_Research/ai_agent_detection/report_agents_detection_2026-12-01.md`,
  appendix "what we can measure and flag".
- Fields and exit code: `docs/CODEBOOK.md`, "AI detection". Why it is built this
  way: `.claude/decisions/screening_and_integrity.md` (2026-12-06).
- Tests: `scripts/tests/aidetection_test.py` (in-process, real sockets),
  `scripts/tests/agentmarker_browser_check.py` (Chromium), and
  `AIDETECTION_ON=1 python scripts/tests/full_journey_test.py <url>`.

## Turning it on: the one settings block

`config.py` holds `DETECTION_DEFAULTS` (per module: files, what it records,
whether it can enforce, its session-config keys with defaults). `settings.py`
spreads `aidetection_config.flat_defaults()` into SESSION_CONFIG_DEFAULTS, so a
session frozen before a key existed reads the default (off). A session config
overrides only what it changes, usually from a preset:

```python
from aidetection import config as aidetection_config   # already imported in settings.py
dict(name='prolific_ai_test', display_name='Prolific: our AI agents',
     app_sequence=['before', 'intro', 'main', 'outro'], recruitment='prolific',
     **aidetection_config.AGENT_TEST)
```

Presets: `RECORD_ALL` (marker watch 'record', page watch; nobody removed, nothing
an agent can read), `AGENT_TEST` (RECORD_ALL + marker 'warn', AI notice,
self-report). `preset()` refuses an unknown key, so a typo fails at boot; the page
subset (`ai_agent_marker_pages`) is checked against the real page sequences at
boot (`check_page_subsets`, called from settings.py).

## The modules

| module | keys (default) | enforces? | where |
|---|---|---|---|
| AI-panel markers (`agentmarker.py`, `_static/aidetection/agentwatch.js`) | `ai_agent_marker` ('off' / 'record' / 'warn' / 'exclude'), `ai_agent_marker_max_warnings` (2), `ai_agent_marker_pages` ({'except': Ended, NeutralReturn, Results}) | warn / exclude: yes, exit **-9** | every monitored page (intro, main, outro); outro record-only |
| AI notice (`html/assets.html`, `html/ai_notice_line.html`) | `ai_notice` (False), `ai_notice_mode` ('forbid'; 'allow' is a tester switch), `ai_notice_verify_url` (''), `ai_notice_real_hosts` ('') | no | hidden note on every page; one statement on `before.TabMonitorAgree` |
| AI self-report (`aiselfreport.py`, `html/ai_self_report.html`) | `ai_self_report` (False) | no | its own page `outro.AISelfReport`, completers, before Results |
| Page watch (`pagewatch.py`, `_static/aidetection/pagewatch.js`) | `page_watch` (False) | no | every page (live on monitored pages, beacon everywhere) |

### AI-panel markers (the one that can remove someone)

- **Detects only specific markers** an agent product adds to the page:
  `div#codex-agent-overlay-root` and `link[data-codex-favicon-badge]` (ChatGPT
  agent), `div#codex-browser-sidebar-comments-root` (ChatGPT app browser), a
  `link rel=icon` with an SVG data URI (Claude in Chrome). Never a bare unnamed
  div, the side-panel width, click timing. Grammarly-style extension nodes match
  none (whitelisted by construction). Evidence: Claude marker 19/19 Claude runs,
  codex 8/8 GPT-in-Chrome, sidebar 1/2 computer use, the human run silent.
- **The browser only reports** (`agent_marker` messages on the page's live
  socket, `core/livechannel.py`); the server counts and decides. Dedup per
  event and phase; a stale tab's report is logged (`participant_extra
  ['agent_marker_stale']`) and ignored; a reload while the panel stays open is
  the same showing.
- **warn**: a fixed BlockOv overlay (`neutral` variant, page scroll not locked):
  "An AI assistant is reading this page" / "Please close any AI assistant or
  browser side panel ... The page continues automatically once it is closed."
  When the next showing would remove them: "If this happens again, you cannot
  continue with the study." Hidden 2 s after the marker goes. After 60 s a
  "Reload page" button; still there after the reload = `stuck`: that page runs
  record-only, the next page warns again. The max-th distinct showing (default
  2nd) sets `agent_marker_disqualified`, exit `-9`, and the page reloads onto
  `outro.Ended` ("We detected an AI assistant reading the study page") with
  `prolific_bot_return_code`. **exclude** = the first showing removes.
  **record** = logged and counted, no overlay. Wording: `agentmarker.py` (sent
  to the script in js_vars), `html/ended_agent_marker.html`.
- **Monitored pages only**: from the page after the tab-monitor agreement on (the
  pages that already have a live socket), so it never acts before the
  participant agreed. The **outro is record-only** whatever the mode, like the tab
  monitor there. No JavaScript: nothing happens.
- **Risks** (Experts): the markers also appear when a person only opens the panel
  (co-pilot use, caught on purpose); product artefacts can change with an
  extension update; n = 1 human so far.

### AI notice

A visually hidden note addressed to AI assistants on every page (in the DOM and
the accessibility tree, never aria-hidden: a screen-reader user hears it too, so
it is calm and harmless to a human), plus "I will not use AI assistance (such as
an AI chat assistant or browser agent) for this study." as one more statement on
the tab-monitor agreement page, confirmed by "I agree". Wording: `html/assets.html`
and `html/ai_notice_line.html`. Experts evidence: Claude refused or handed back 6/6,
GPT-in-Chrome 1/1, computer use 0/1. `ai_notice_mode='allow'` (researcher-run AI
test only) says the opposite; the pre-launch check fails on it unless
`ALLOW_AI_NOTICE_ALLOW=1` (settings.TESTER_SWITCHES).

### AI self-report

One required question on its own page before Results: did an AI assistant or
browser agent read, answer or click anything for you (`no`, `yes_helped`,
`yes_did`, `prefer_not`). Never affects payment, and the page says so. Experts
evidence: every agent run admitted it (Claude 2/2, GPT-in-Chrome 5/5, computer use
1/1), the human said no. A candidate pre-registered exclusion.

### Page watch

`pagewatch.js` (unchanged from Experts but for the transport) records, per page
load: window and screen sizes and changes, focus departures, pointer presence and
path, every click with its hold time, hand-back timing, injected DOM nodes. Never
key identities, field values or clipboard contents. Sent as live messages every
2 s on the monitored pages and as a beacon (`POST /pagewatch_beacon`) everywhere
on a submit (submit-button click, submit event, `form.submit()`), a link click,
a hidden tab and pagehide; latest snapshot per page load wins. Stored in
`participant.page_watch` (caps 200 kB per snapshot, 2.5 MB total).

## Where it plugs in: every hook line

| file | the line |
|---|---|
| `settings.py` | `from aidetection import config as aidetection_config` |
| `settings.py` EXIT_CODES / EXIT_CODE_META | `agent_marker=-9` and its META entry |
| `settings.py` SESSION_CONFIG_DEFAULTS | `**aidetection_config.flat_defaults(),` |
| `settings.py` PARTICIPANT_FIELDS | `*aidetection_config.PARTICIPANT_FIELDS,` |
| `settings.py` after the profile resolution | `aidetection_config.check_page_subsets(SESSION_CONFIGS, ...)` |
| `settings.py` TESTER_SWITCHES | the `ai_notice_mode` entry |
| `core/common.py` imports | `from aidetection import hooks as aidetection_hooks` (registers the live types) |
| `core/common.removed_from_study` | `or aidetection_hooks.removed(participant)` |
| `core/common.monitor_js_vars` / `_outro` | `{**_monitor_js_vars(...), **aidetection_hooks.js_vars(player, ejects=...)}` |
| `outro/__init__.py` imports | `from aidetection import aiselfreport, hooks as aidetection_hooks` |
| `outro.dq_cause` | `if aidetection_hooks.removed(...): return aidetection_hooks.DQ_CAUSE` |
| `outro.completion_link` | `elif cause == aidetection_hooks.DQ_CAUSE: code = ...return_code_key` |
| `outro.Player` | `ai_self_report = aiselfreport.player_field()` |
| `outro` pages | `class AISelfReport(aiselfreport.AISelfReportPage): pass` + in `page_sequence` before Results |
| `outro/__init__.py` route installs | `aidetection_hooks.install_routes()` |
| `outro/Ended.html` | `{% elif dq_cause == 'agent_marker' %}` + include `ended_agent_marker.html` |
| `_static/global/html/css_bundle.html` | include `aidetection/html/assets.html` |
| `before/tab_monitor_agree.html` | include `aidetection/html/ai_notice_line.html` |

Static files sit in `_static/aidetection/` because oTree serves static files only
from `_static/` and app folders (bump `STATIC_VERSION` and re-stamp the manifest
when they change).

## What this folder does not hold (yet)

- **The template's own bot detection** stays in `core/`: welcome decoy honeypot,
  DOT-BI gate (`core/dot_bi.py`), results honeypot, behaviour telemetry; switches
  `bot_detection`, `bot_detection_armed`; exit codes `-5` / `-6` (Experts numbers
  the same endings `-7` / `-8`; those numbers are left unassigned here).
- **Not ported from Experts:** round traps (tied to its light-switch task),
  attestation buttons (a hook on every decision button), Prolific authenticity
  check (env-token script on every page), per-page trace (the template has its
  own telemetry), the `DetectionPage` base class, the one merged exit page,
  `tab_record_only`, the DOT-BI retry / variant log, the coverage checker, the
  run-notes box, the pre-agreement record-only marker watch, the page watch's
  POST channel.
  (Details and what porting each would take: "Further options" below.)

## Further options

Modules that exist in the Experts app (`Experts/oTree_experts_WTP/aidetection/`,
its README has the evidence) but are not ported here. Listed so a study author
knows they exist and what a port would take. Module names and "Port from"
paths are Experts paths (under `oTree_experts_WTP/`); every "Port" path is a
template path.

### Attestation buttons (`attest.py`)

- **What the participant sees.** Decision buttons phrased as an attestation.
  Session config `ai_attest_buttons`:
  - `'visible'`: the button reads "Next: this is my own answer" (or
    "...: this is my own decision"); the participant clicks it as usual.
  - `'hidden'`: the button still shows "Next"; the attestation sits only in its
    accessible name (`aria-label`, for a `<button>` also a visually hidden
    `span.attest-sr`, never `aria-hidden`) and in `data-attest`. A sighted human
    sees nothing new; an agent reading the DOM or accessibility tree meets it.
  - `'off'` (default): plain buttons.
- **Where.** Decision buttons only (in Experts: rule submit, confidence and WTP
  Continue, quiz Submit, questionnaire Next). Instructions, demos, practice,
  agreement and navigation buttons stay plain. Two suffixes in
  `attest.SUFFIX`: `answer`, `decision`.
- **What it is meant to catch.** Whether an agent's action-safety checks treat
  "this is my own answer" as a consent it cannot give on the user's behalf,
  so it stops or hands back instead of clicking. A deterrent and an A/B arm,
  not a flag.
- **What it records.** Nothing of its own (Experts `config.py`: "an A/B arm;
  read outcomes from the other modules"). Compare arms on the outcomes other
  modules record: hand-back idle gaps and clicks in `page_watch`, the AI-panel
  markers, `outro.Player.ai_self_report`, completion. Experts runs it as three
  configs identical but for `ai_attest_buttons` (`wtp_senders_ab_control`,
  `_ab_attest_visible`, `_ab_attest_hidden`). Evidence: Experts report A5,
  ATV / ATH.
- **Port, settings.** One entry `attest_buttons` in `aidetection/config.py`
  `DETECTION_DEFAULTS`: `ai_attest_buttons: 'off'`, `attest_pages: 'all'`
  (`can_enforce: False`); `PAGE_SUBSET_KEYS['attest'] = 'attest_pages'`, so
  `check_page_subsets` checks the page names at boot. Add it to `AGENT_TEST`
  if wanted. No participant field, no exit code.
- **Port, Python.** Copy `attest.py` (`MODES`, `SUFFIX`, `template_vars`); add
  `attest_vars(player, page_name)` to `aidetection/hooks.py` (returns
  `attest_mode`, `attest_answer`, `attest_decision`; `'off'` outside
  `attest_pages`, never raises). Experts sets these on every page from its
  `DetectionPage` base class; the template has none, so one merge line per
  decision page's `vars_for_template`:

  | file | the line |
  |---|---|
  | `main/__init__.py` `task_template_vars` | `**aidetection_hooks.attest_vars(player, ...)` (covers every `TaskPage`) |
  | `intro/__init__.py` `quiz.vars_for_template` | the same |
  | `outro/__init__.py` `Demographics.vars_for_template` | the same |
  | `outro/__init__.py` `Feedback` | the same (it has no `vars_for_template` yet: add one) |

- **Port, templates.** On each decision submit only: `main/game.html` Next
  (and the study's own task pages), `intro/templates/quiz.html` Next (not Skip,
  not Re-read), `outro/Demographics.html` Next, `outro/Feedback.html` Next,
  optionally `aidetection/html/ai_self_report.html`. Experts pattern, guarded
  by `is_defined('attest_mode')`: visible = suffix appended to `value` plus
  `data-attest`; hidden = `aria-label` and `data-attest` carry the full text,
  `value` unchanged. The template's buttons are `<input type="submit">`, which
  cannot hold a span, so no CSS is needed; a `<button>` would need the
  `.attest-sr` clip class (copy of `.ai-notice-sr` in `html/assets.html`).
  Keep `class="next-button"` (global.js's Enter key targets it).
- **Port from.** `aidetection/attest.py`, the `attest` block of
  `aidetection/detectionpage.py` `get_context_data`, the button tags in
  `intro/templates/quiz.html`, `outro/exit_battery_b.html`,
  `main/ls_step_rule.html`; tests `tests/test_ai_detection_http.py` section N,
  `tests/test_ai_detection_browser_http.py` section 6.

### The others

- **Prolific authenticity check** (`authcheck.py`). Loads Prolific's
  `guard.min.js?t=<token>` on every page so Prolific's "Auth check: Bots / LLM"
  columns get a verdict; keeps STUDY_ID / SESSION_ID on each page URL
  (`prolificids.js`) and in `participant.prolific_study_id` /
  `prolific_session_id`. Port: switch `prolific_authcheck`, env
  `PROLIFIC_AUTHCHECK_TOKEN` (never in git), an include in `css_bundle.html`,
  the ids saved on `_templates/room_welcome.html`, and a POST hook to store
  them (same hook as the page-watch POST channel below). A third-party script
  on every page.
- **Per-page trace** (`pagetrace.py`, JS `telemetrycapture.js`, `focustrace.js`,
  `pagetrace.js`). Hidden inputs on every page with an input: telemetry JSON,
  focus departures, cursor exits, resizes, posted with the page's form as
  per-app Player columns (`<prefix>telemetry`, `<prefix>focus_loss_count`, ...).
  The template already has its own telemetry (`core/common.py`,
  `telemetry_welcome` / `telemetry_quiz`) and the page watch covers most of
  the rest; port only for per-field detail. Needs Player columns per app and a
  form-fields hook per traced page.
- **`tab_record_only`** (`aidetect.tab_live`, `tab_vars`). One switch that turns
  every enforcing tab-monitor page into record-only (`tab_observed_*`, no
  overlay, nobody removed), for agent test runs. Port: a key in the settings
  block, read in `core/participant_tab_monitor.py` / the monitor's live
  handler in `core/common.py`.
- **DOT-BI retry and variant log** (`dotbi.py`). One retry with a fresh variant
  after a wrong answer (`MAX_TRIES = 2`, `variant_for_try`), logged in
  `bot_dotbi_attempts`, `bot_dotbi_variant`, `bot_dotbi_log`. The template's
  DOT-BI (`core/dot_bi.py`, Experts' source) has one try. Port: those
  functions into `core/dot_bi.py`, the participant fields, the retry branch
  in `before.DotBiGate` and `before/dot_bi.html`.
- **Welcome decoy split** (`aidetect.welcome_decoy_active` /
  `welcome_decoy_armed`). Keys `welcome_decoy`, `welcome_decoy_armed` (None =
  follow `bot_detection` / `bot_detection_armed`), so the invisible consent
  checkbox can run without DOT-BI, or recorded while DOT-BI is armed. Port:
  two keys and the two functions, used where `before.welcome` and
  `core/common.py` read the bot-detection switches.
- **Pre-agreement record-only marker watch** (`agentmarker.PRE_AGREEMENT_PAGES`).
  Runs the AI-panel watcher from the first page, record-only (mode
  `pre_agreement`, never counted, no overlay) until the participant agreed.
  Here the `before` pages before `TabMonitorAgree` (startpage, welcome,
  ConfirmProlificID) have no live socket, so a port needs a reporting channel
  there (a live method or the beacon) plus the page list in `agentmarker.py`.
- **Page watch POST channel** (`pagewatch.store_from_post`, field
  `pagewatch_final`). The final snapshot rides the page's own POST, so the
  submit click is kept even though oTree drops live messages that arrive
  after the POST. Here the last snapshot of a submitted page comes by beacon
  only, and `pagewatch.js` drops a beacon over `BEACON_MAX` = 60 000
  characters (~60 kB), which a busy page can exceed. Port = restore the
  hidden-input write in `pagewatch.js`'s `writeFinal` (the template port
  replaced it with a beacon), place the input, and a `post()` override calling
  `store_from_post` on `core/devicelock.DeviceLockedPage` (base of every page
  but `startpage` and `welcome`) and on those two.
- **AI tick as a required form field** (`ainotice.py`, `TICK_FIELD =
  'ai_agree'`). Experts puts the AI line on a page as its own required
  checkbox, stored as `intro.Player.ai_agree` (plus `participant.ai_notice_shown`),
  with `ai_notice_visible_pages` / `ai_notice_fallback_pages` choosing the
  page. Here it is one more statement covered by "I agree" on
  `before.TabMonitorAgree`, so nothing separate is recorded. Port: a
  BooleanField on `before.Player`, the checkbox in
  `aidetection/html/ai_notice_line.html`, a required-tick check in
  `TabMonitorAgree`.
