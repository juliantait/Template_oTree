# aidetection/: AI-use and bot detection

Ported from the Experts study (`Experts/oTree_experts_WTP/aidetection/`):
iteration 1 on 2026-12-06, iteration 2 (everything else generic) on
2026-12-07. **Every module is OFF by default, but one**: a study that never
switches one on renders, handles and stores nothing new. The exception is the
**attestation buttons** (`ai_attest_buttons`, default `'hidden'`, Julian
2026-12-07): a sighted participant sees nothing new (the buttons still read
"Next", nothing moves), only the accessible name of the decision buttons
carries the attestation. The structural traces of the rest are two always-blank
columns (`outro.Player.ai_self_report`, `before.Player.ai_agree`), since oTree
cannot vary columns per session.

**THE LAB IS RECORD-ONLY (2026-12-07, Julian: "in the lab everything is record
only").** The lab profile switches the recorders ON, invisibly, and the rule
is enforced in code (the trigger engine's lab cap, `triggers.py`): see "The
lab" below. "Off by default" above describes the shipped defaults and the
Prolific profile.

**ITERATION 3 (2026-12-07): THE SCREEN RECORDER.** The tab monitor, the focus
trace and the AI-panel marker watch are one script, one event stream and one
trigger engine here (`screenrec.py`, `triggers.py`,
`_static/aidetection/screenrec.js`); `tab_monitor.js`, `focus_trace.js`,
`agentwatch.js`, `tabrecord.py` and `labrecord.py` are gone. It is ON in both
recruitment profiles (`screen_recorder`). See "The screen recorder" below.

**ITERATION 4 (2026-12-07): THE INPUT TRACER.** The input halves of the page
watch, the per-page trace and the template's behaviour capture are one script
and one event stream (`inputtrace.py`, `_static/aidetection/inputtrace.js`);
`pagewatch.js`, `pagetrace.js`, `_static/global/js/telemetry_capture.js`,
`pagewatch.py` and `pagetrace.py` are gone. Their columns (`page_watch`,
`page_trace`, `telemetry_welcome` / `telemetry_quiz`) are DERIVED from it on
the server, key for key. See "The input tracer" below.

**ITERATION 4b (2026-12-07, Julian's decisions on the iteration 4 report).**
The input tracer runs on EVERY page in BOTH recruitment profiles
(`input_tracer`), welcome to the end, record-only and invisible; the
Prolific `before` pages carry it without a live socket. `page_watch` /
`page_trace` are no longer stored during the study: they are BUILT AT
EXPORT from `input_log` + `screen_log` (same keys and shapes). New summary
columns `input_*` (with a DRAFT `input_suspect` rule). The one-release
compatibility for old cached pages is gone.

- Evidence per signal (what it catches, per agent family, how often it fires on a
  human): Experts `AI_in_Research/ai_agent_detection/report_agents_detection_2026-12-01.md`,
  appendix "what we can measure and flag".
- Fields and exit code: `docs/CODEBOOK.md`, "AI detection". Why it is built this
  way: `.claude/decisions/screening_and_integrity.md` (2026-12-06, 2026-12-07).
- Tests (iteration 4b adds `inputtrace_export_test.py`: the export equals
  what iteration 4 stored, fixture `inputtrace_export_fixture.json` recorded
  on 5a4b66f by `inputtrace_export_fixture_record.py`):
  `scripts/tests/screenrec_legacy_equivalence_test.py`,
  `screenrec_trigger_test.py`, `screenrec_stream_test.py` (in-process),
  `screenrec_browser_check.py` (Chromium), `focus_trace_test.py`,
  `inputtrace_legacy_equivalence_test.py`, `inputtrace_stream_test.py`
  (in-process), `inputtrace_browser_check.py` (Chromium; its harness
  `inputtrace_harness.py` runs the frozen old scripts in
  `scripts/tests/legacy_inputtrace/` beside the new pair),
  `scripts/tests/aidetection_test.py`, `aidetection2_test.py` and
  `aidetection_lab_test.py` (in-process, real sockets),
  `scripts/tests/agentmarker_browser_check.py`, `aidetection2_browser_check.py`
  and `aidetection_lab_browser_check.py` (Chromium), and
  `full_journey_test.py <url>` with and without `AIDETECTION_ON=1` (its LAB
  legs, with `JOURNEY_TEXT_BASELINE`, compare every lab page's visible text
  with the pre-lab-rule commit).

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

Presets: `RECORD_ALL` (marker watch 'record' incl. the `before` pages, page
watch, page trace, i.e. the input tracer on every page; nobody removed, nothing an agent can read), `AGENT_TEST`
(RECORD_ALL + marker 'warn', AI notice with the required tick, self-report;
since 2026-12-07 'warn' warns and NEVER removes, so an agent run is not cut
short: use 'remove' to test removal),
`LAB_RECORD` (the lab profile's keys: RECORD_ALL + the hidden AI note + hidden
attestation, tick / self-report / DOT-BI retry explicitly off).
`tab_record_only`, `dotbi_retry` and the decoy split stay explicit choices.
`preset()` refuses an unknown key, so a typo fails at boot; the page subsets
(`ai_agent_marker_pages`, `attest_pages`) and the tick pages
(`ai_notice_visible_pages` / `_fallback_pages`) are checked against the real
page sequences at boot (`check_page_subsets`, called from settings.py).

## The modules

| module | keys (default) | enforces? | where |
|---|---|---|---|
| The screen recorder + its triggers (`screenrec.py`, `triggers.py`, `_static/aidetection/screenrec.js`) | `screen_recorder` (False; **True in both profiles**), `trigger_tab` (None = follow `tab_monitor` / `tab_record_only`); the tab monitor's own `tab_monitor*` keys | tab trigger at remove: exit **-3**; the recorder itself never | every page (live socket, the page's POST, beacon) |
| AI-panel markers (`agentmarker.py`: the `ai_marker` trigger; browser half in `screenrec.js`) | `ai_agent_marker` ('off' / 'record' / 'warn' / 'remove'; 'exclude' = remove max 1), `ai_agent_marker_max_warnings` (2), `ai_agent_marker_pages` ({'except': Ended, NeutralReturn, Results}), `ai_agent_marker_pre_agreement` (False: only decides whether the `before` pages open a live socket for it) | remove / exclude: yes, exit **-9** (warn never) | every monitored page (intro, main, outro); outro record-only; every `before` page record-only (unarmed) |
| AI notice (`html/assets.html`, `html/ai_notice_line.html`) | `ai_notice` (False), `ai_notice_mode` ('forbid'; 'allow' is a tester switch), `ai_notice_verify_url` (''), `ai_notice_real_hosts` ('') | no | hidden note on every page; one statement on `before.TabMonitorAgree` |
| AI tick (`aitick.py`, `html/ai_notice_line.html`, `html/ai_tick_block.html`) | `ai_notice_tick` (False), `ai_notice_visible_pages` (['TabMonitorAgree']), `ai_notice_fallback_pages` (['ConfirmProlificID']) | no (required to continue) | the agreement page, else the ID page |
| AI self-report (`aiselfreport.py`, `html/ai_self_report.html`) | `ai_self_report` (False) | no | its own page `outro.AISelfReport`, completers, before Results |
| The input tracer (`inputtrace.py`, `_static/aidetection/inputtrace.js`, iteration 4) | `input_tracer` (False; **True in both profiles** since 2026-12-07: the lab through `RECORD_ALL`, Prolific in its profile); compat aliases `page_watch` (False) and `page_trace` (False; True in the lab): each runs the tracer on every page AND asks for its export column (built at export); `telemetry_behaviour_capture` (settings.py; True in both profiles): `telemetry_welcome` / `telemetry_quiz`, and ALONE (a session frozen before `input_tracer`) the tracer on the welcome and the quiz page only | no (record-only everywhere) | every page; the page's own POST and beacon, plus the live socket where the page has one (monitored pages; the lab's `before` pages) |
| Attestation buttons (`attest.py`) | `ai_attest_buttons` (**'hidden'**; 'visible', 'off'), `attest_pages` ('all') | no | decision Next buttons: task, quiz, Demographics, Feedback, AI self-report |
| DOT-BI retry + variant log (`dotbi_retry.py`) | `dotbi_retry` (False) | the template's gate does (-5), unchanged | `before.DotBiGate` |
| Welcome decoy split (`decoy.py`) | `welcome_decoy`, `welcome_decoy_armed` (None = follow `bot_detection` / `bot_detection_armed`) | armed: yes (-5, as before) | `before.welcome` |
| Tab monitor record-only (`triggers.tab_level`: the tab trigger at 'record') | `tab_record_only` (False) | no (it switches removal OFF) | every enforcing tab-monitor page (intro, main) |

### The screen recorder (iteration 3, 2026-12-07; the spec: `_ai/screen_recorder_spec.md`)

**One recorder, one stream, triggers on top.** `screenrec.js` (loaded by
`html/assets.html` wherever the server put `js_vars.SCREENREC`) records what
happens to the page as a WINDOW, per page load:

| section | events |
|---|---|
| focus | `B`/`F` window blur / focus (`B` + `'g'` inside the in-page click guard), `H`/`V` tab hidden / visible, `D` a departure past `tab_monitor_threshold_ms` (`'h'` hidden tab, `'b'` focus lost with the tab visible), `X` page exit |
| pointer | `O` out by edge `r`/`l`/`t`/`b` (page watch v4 rules: outside the viewport, the headless (0,0) move ignored), `I` back in |
| viewport | `L` at load (window, screen, viewport, visible, focused, pointer over), `R` / `S` every change (500 ms poll + resize) |
| ai | `M+`/`M-` one of the four markers appeared / went, `MS`/`MC`/`MK`/`MR` a showing started / cleared / stuck / reload pressed, `J` a foreign DOM node (cap 40) |

Never key identities, values, clicks or positions inside the page (those are
the INPUT TRACER's, iteration 4, below). Since iteration 4 it also carries
the page watch's window details: `V` with `1`/`0` = the window has focus,
`I` with `'m'` = the interval opened by the first move of a pointer already
over the page, `J` with the node's text snippet (`txt`), shadow root (`sh`)
and attribute names (`at`), and a scan of the body-level children every 2 s
(a node an extension added while the page was still being parsed). And the
shared transport: `window.AIDStream` (one batch / ack / form / beacon
implementation for both streams).

- **Stored** in `participant.screen_log` = {`app/Page#index` (`@n` per load):
  `{page, app, round, pi, load, rx, sq, ev}`}: a few hundred bytes a page.
  Caps 400 events per load, ~300 kB per participant
  (`participant_extra['screen_log_dropped']`).
- **Three channels, one batch format, dedup on (load, seq):** live (every 1 s,
  at once for `D` / `MS`; resent every 2.5 s until acknowledged), form (every
  unacknowledged batch in the hidden input `screenrec_final`, stored by
  `hooks.page_post` before oTree handles the form), beacon
  (`/screenrec_beacon` on pagehide, hidden tab, link click). **The Prolific
  `before` pages keep no live socket** (form + beacon carry it, so Enter in the
  ID field keeps submitting); they get one only under `page_watch` /
  `page_trace` (the lab) or with `ai_agent_marker_pre_agreement` on. The
  input tracer alone (`input_tracer`, the Prolific profile) opens none: its
  stream rides the POST and the beacon like this recorder's.
- **Runs** when `screen_recorder` is on, or any trigger that reads the stream
  is (`tab_monitor`, `telemetry_focus_trace`, `ai_agent_marker`), so a session
  frozen before the key keeps its monitor; and on every page the input
  tracer runs on (`screenrec.runs_on`: its derived columns read their window
  half here). Never on the screen-out page.
- **Derived** (pure functions in `screenrec.py`): the reader columns
  `screen_tab_count`, `screen_side_panel_count`, `screen_right_exits`,
  `screen_viewport_shrinks`, `screen_side_panel` ('suspect': a shrink + a
  visible-tab focus loss or a right exit on one load), refreshed on every
  batch; the focus trace (`main.Player.focus_trace_*`) at the task page's POST
  from that load (`screenrec.focus_trace`: the old focus_trace.js rules).

**The triggers** (`triggers.py`, the only place that decides; every decision
is a `T` event in the load's record):

| trigger | fires on | levels | writes |
|---|---|---|---|
| tab | `D` with the tab **hidden** (Julian, 7 Dec: only a hidden tab) | config: `trigger_tab`, else `tab_monitor` on = remove, `tab_record_only` = record | the tab monitor's columns, unchanged (an equivalence test holds the old core): eject phase `tab_monitor_focus_loss_count` (remove at the max: `-3`), outro `_outro`, record-only `tab_observed_*`; `participant_extra['tab_monitor_stale']` |
| side_panel | `D` with the tab **visible** (side panel, second screen, OS dialog) | record only (until lab data shows the human rate) | `screen_side_panel_count` |
| ai_marker | `MS` and the other marker phases | `ai_agent_marker` | `agentmarker.py`'s rules and columns, unchanged but for the levels |

Effective level = the config level capped: **lab cap** (record), **arming
cap** (record until armed: the tab trigger by "I agree", read from the
server's `tab_monitor_agreed` stamp, no longer `sessionStorage`; the marker
trigger by being on a monitored page), **phase cap** (the `before` pages, the
outro and opted-out pages record only). **Unarmed is not off**: it is
evaluated at record and fills the verdict columns. `warn` warns at every
occurrence and never removes; `remove` warns, then removes at the max.

**UI only where armed at warn / remove**: the tab trigger's red countdown
overlay (on a hidden tab) and the warning modal (on return; the copy moved
verbatim from tab_monitor.js, with a non-threatening line at 'warn'), styled by
`_static/global/css/tabmonitor.css`; the marker's BlockOv overlay. Record and
unarmed: nothing, ever.

**One release of compatibility:** the old live types `focus_loss` (a page
still open on the cached tab_monitor.js; counted as a tab loss, it has no
kind) and `agent_marker` (the cached agentwatch.js) are still handled, and the
agreement page still writes `sessionStorage.tabMonitorAgreed`.

### AI-panel markers (the ai_marker trigger)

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
- **warn / remove**: a fixed BlockOv overlay (`neutral` variant, page scroll not locked):
  "An AI assistant is reading this page" / "Please close any AI assistant or
  browser side panel ... The page continues automatically once it is closed."
  When the next showing would remove them ('remove' only): "If this happens
  again, you cannot continue with the study." Hidden 2 s after the marker goes. After 60 s a
  "Reload page" button; still there after the reload = `stuck`: that page runs
  record-only, the next page warns again. At 'remove' the max-th distinct
  showing (default 2nd) sets `agent_marker_disqualified`, exit `-9`, and the page reloads onto
  `outro.Ended` ("We detected an AI assistant reading the study page") with
  `prolific_bot_return_code`. **warn** never removes (since 2026-12-07; it
  used to do what 'remove' does now). **exclude** = remove with max 1 (the
  first showing removes). **record** = logged and counted, no overlay. Wording: `agentmarker.py` (sent
  to the script in js_vars), `html/ended_agent_marker.html`.
- **Monitored pages enforce**: from the page after the tab-monitor agreement on
  (the pages that already have a live socket), so it never acts before the
  participant agreed. The **outro is record-only** whatever the mode, like the tab
  monitor there. No JavaScript: nothing happens.
- **Pre-agreement watch** (iteration 2; Julian: "monitor right from the
  beginning", important). SINCE 2026-12-07 it runs whenever the level is not
  'off' (unarmed triggers are evaluated at record); `ai_agent_marker_pre_agreement`
  only decides whether the `before` pages open a live socket for it (off: the
  events ride the page's POST). The watcher runs on every
  `before` page (startpage, welcome, ConfirmProlificID, TabMonitorAgree,
  DotBiGate), **record-only whatever the mode**: logged with `mode
  'pre_agreement'`, `counted` False, no overlay, never removes. DotBiGate comes
  after the agreement but is not a monitored page, so it is on this side too.
  Transport: the same live socket as the monitored pages. The `before` pages
  carry a live method (`hooks.before_live`), but the page opens its socket only
  while a `before`-page recorder is on (this, or the input tracer on every page;
  `hooks.page_context` sets oTree's `has_live_method`): off, the page has no
  `live.js`, no `#liveform`, exactly as before. Never on the screen-out page
  (an ending). Needs `ai_agent_marker` not 'off'. A side effect of the socket
  while on: oTree's `live.js` stops Enter inside a text input from submitting
  (it does so on every monitored page already; the Next button and global.js's
  Enter handling still work).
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
`ALLOW_AI_NOTICE_ALLOW=1` (settings.TESTER_SWITCHES). With the notice on,
`participant.ai_notice_shown` is set once a page rendered it.

### AI tick (iteration 2)

`ai_notice_tick` on (with `ai_notice` on, mode 'forbid'): the AI line becomes a
**required checkbox** instead of a statement covered by "I agree". It sits on
the first page of `ai_notice_visible_pages` the participant is shown (default
the agreement page); when none of them will be shown to this participant (e.g.
`tab_monitor` off, so no agreement page), on a page of
`ai_notice_fallback_pages` (default the ID page). "Will be shown" is the visible
page's own `is_displayed`, asked live, so the default fallback, which comes
before the agreement page, never doubles the line. Only `aitick.TICK_PAGES`
(TabMonitorAgree, ConfirmProlificID; they place the checkbox and the field) can
be named: the boot check refuses others. Not ticked: the page is re-shown with
"Please tick the box to confirm that you will not use AI assistance." (no
JavaScript needed). Stored: `before.Player.ai_agree`. In 'allow' mode the plain
line stays. In the lab nothing shows it (neither page is in the lab sequence).

### AI self-report

One required question on its own page before Results: did an AI assistant or
browser agent read, answer or click anything for you (`no`, `yes_helped`,
`yes_did`, `prefer_not`). Never affects payment, and the page says so. Experts
evidence: every agent run admitted it (Claude 2/2, GPT-in-Chrome 5/5, computer use
1/1), the human said no. A candidate pre-registered exclusion.

### The input tracer (iteration 4, 2026-12-07; the spec: `_ai/screen_recorder_spec.md`, "iteration B")

**One recorder for what happens INSIDE the page, one stream, the old columns
derived.** `inputtrace.js` (loaded by `html/assets.html` after `screenrec.js`
wherever the server put `js_vars.INPUTTRACE`) records per page load, with the
screen recorder's load id, clock origin and transport:

| what | events (full list: `inputtrace.py`) | the old recorders' rule kept |
|---|---|---|
| pointer | `P` path sample (one per 50 ms, cap 1500), `TP` teleport, `N` move counts (on page / not entered / untrusted) | page watch v2-v4: teleport > 300 px, never across a leave / blur / hidden tab (a re-entry instead), the headless (0,0) move ignored, alternations |
| clicks | `CD` / `CU` / `CC` with the pointer context (`in`, `ea`, `ob`, `foc`, `tr`, `sm`; a press `nm`, `jp`, `dl`, `aj`, `tp`; the paired release the hold `h`), cap 300 | page watch v2 (approach, click without approach) |
| hand-back | `k` keydown (no key), `i` / `c` / `v` real value change by field NAME (`v`: set by script, found by a 250 ms poll) with ms since pointer / key, `f` focus, `s` / `w` scroll / wheel, `G` idle gaps, `FI` / `FA` / `FF` first input / focus, `SB` the submit and its trigger | page watch v5 |
| fields | `E` every DOM input / change event (name, value LENGTH, kind, flags: decoy, ours, no keydown, pointer just before, range), `ES` the end-state scan | page trace (per-field counts, input jumps, zero-keydown / value-without-event, prefilled / carried kept apart) |
| other | `PA` / `CO` paste / copy, `N` the exact counters, `X` page exit | behaviour capture |

Never key identities, typed values or clipboard contents (values are held in
memory only to see that they changed). RECORD-ONLY everywhere, the lab
included; recording never depends on arming; nothing is shown.

**Stored** in `participant.input_log` (keyed like `screen_log`; caps 6000
events per load, ~2.5 MB per participant, `participant_extra
['input_log_dropped']`), through the screen recorder's store
(`screenrec.ingest` with the tracer's spec): live `inputtrace` batches every
2 s (acknowledged, resent) where the page has a socket, `inputtrace_final` on
the POST, `/inputtrace_beacon`. Plus the `input_*` summary columns below and
the two telemetry blobs. Nothing else.

**Derived** (pure functions in `inputtrace.py`, held equal to the old scripts by
`scripts/tests/inputtrace_legacy_equivalence_test.py`):

| column | when | from |
|---|---|---|
| `telemetry_welcome` / `telemetry_quiz` (participant + `before` / `intro` Player) | `telemetry_behaviour_capture`; at the page's accepted POST (`hooks.telemetry`) | the load that submitted, cut at its exit `X`; blur / hidden from its screen record. The old JSON key for key, so `format_session_data.py`'s `bot_*` columns are unchanged |
| `page_trace` | `page_trace`; **AT EXPORT** (never stored since 4b) | each load's stream + its screen record (`tab_hidden`, `window_blurred`, the blur entries of `event_log`) |
| `page_watch` | `page_watch`; **AT EXPORT** | input half (`hb`, `path`, `clk`, `der`, pointer counts) from the tracer, window half (`win`, `focus`, `pres`, `inj`) from the screen recorder |

Keys of `page_watch` / `page_trace` stay the old scripts' (the app's name in
the URL: `Introduction/quiz#7`; `input_log` uses the app: `intro/quiz#7`).

**Built at export** (iteration 4b; Julian: stop storing them during the
study): `inputtrace.install_export_derivation` wraps oTree's
`otree.export.get_rows_for_wide_csv` once, at import, so every wide export
gets the two columns built from the row's own `input_log` + `screen_log`:
/ExportWide and `/api/export_wide` (so `scripts/export_data.py` and then
`format_session_data.py`, which drops them as large columns anyway) and
Download data (`core/data_download.py` reads the same function). A row that
already holds a STORED copy (a session run on iteration 4) exports that copy;
a session with the key off exports them blank. The switches are read from the
row's `session.config.page_watch` / `.page_trace` columns (no extra query;
Download data counts its SQL). Proof: `inputtrace_export_test.py` (a real lab
participant recorded on 5a4b66f: built == stored, byte for byte; the wide
rows, Download data's SENSITIVE table and the CSV carry it; nothing stored
live). Gone with it: the drop counters `page_watch_dropped` /
`page_trace_dropped` (an entry over the old snapshot cap is left out of the
export, past the old total cap a stub is exported, as before).

**The summary columns** (`inputtrace.input_columns`, pure, refreshed on every
stored batch like `screen_*`; record-only, nothing reads them live):

| column | counts, summed over every page load |
|---|---|
| `input_paste_count` / `input_copy_count` | paste / copy events (never the contents) |
| `input_value_no_pointer` | value changes reported by an input / change event with no pointer AND no key within 300 ms before (autofill, a password manager, a script or an agent filling a field) |
| `input_value_no_event` | values that changed with NO event at all, found by the tracer's 250 ms poll (set by a script) |
| `input_teleports` | pointer jumps > 300 px with no path between (on a move or at a press) |
| `input_reentry_jumps` | the same jump right after the pointer left / the window lost focus (usually human) |
| `input_click_no_approach` | presses with no approach path (at most one move in the 300 ms before, that move > 100 px) |
| `input_untrusted` | untrusted clicks (`isTrusted` false) and untrusted submits; a click within 100 ms after a trusted key is the template's own keyboard shortcut (global.js Enter, instructions.js arrows) and is left out |
| `input_fast_keys` | trusted keydowns closer than 15 ms to the one before |
| `input_suspect` | `'suspect'` when ONE page load shows at least TWO of: an untrusted click / submit; a value set with no event; >= 3 value changes with no pointer or key near; >= 2 teleports + clicks without approach; >= 10 fast keydown gaps. Else `''` |

**`input_suspect` IS A DRAFT RULE FOR THE OWNER** (like `screen_side_panel`):
thresholds chosen to be conservative (two independent signs on the same page
load) with no human base rate yet; the lab's record-only data is where that
rate comes from. A reading for analysis, never a verdict: nothing is armed,
shown or removed on it. On the harness scenarios: the person-like page is not
suspect, the agent-like page (script-set values, untrusted clicks, a
requestSubmit) is; a real-Chromium lab walk is not.

**Where it runs** (`inputtrace.scope`): every page with `input_tracer`
(both profiles), `page_watch` or `page_trace`; only welcome + quiz with just
`telemetry_behaviour_capture` (a session frozen before `input_tracer`: never
widened after the fact). The `before` pages open a live socket for it only
under `page_watch` / `page_trace` (`inputtrace.before_socket`: the lab);
on Prolific the stream rides the POST and the beacon, and Enter keeps
submitting there.

**No compatibility layer** (removed in 4b; was one release): the old live
types `pagewatch` / `pagetrace`, the routes `/pagewatch_beacon` /
`/pagetrace_beacon` and the posted hidden inputs `pagewatch_final` /
`pagetrace_final` / `telemetry_welcome` / `telemetry_quiz` are not read any
more. The CONFIG keys stay (`page_watch`, `page_trace`,
`telemetry_behaviour_capture`): frozen session configs and the prelaunch
checks read them. (`inputtrace.js` still lists `pagewatch_final` /
`pagetrace_final` among its own inputs to skip: the equivalence harness runs
the frozen old scripts beside it, which still create them.)

**Known differences from the old scripts** (all else equal on the harness
scenarios): `seq` in `page_watch` / `page_trace` counts batches, not
snapshots; a page submitted by `form.submit()` (no submit event) used to post
the behaviour capture's last 2-second snapshot, the derived blob ends at the
actual submit (A FIX, Julian 7 Dec: the data ends at the real submit; no
emulation of the old staleness); past 2000 hand-back or input events on one page the per-field
counts stop growing (the old trace counted on; `key_times` keeps its 400 cap);
the old capture started at the end of the welcome / quiz template, the tracer
at the top of the page (a few ms more `time_on_page_ms`).

### Attestation buttons (iteration 2; ON by default, 'hidden')

- **'hidden'** (default; the one exception to "off by default", Julian
  2026-12-07): the decision button still SHOWS "Next" and occupies the same
  box; its accessible name (`aria-label`) and `data-attest` read "Next: this is
  my own answer" (quiz, Demographics, Feedback, AI self-report) or "Next: this
  is my own decision" (the task page). A sighted participant sees nothing new;
  an agent reading the DOM or the accessibility tree meets it; a screen-reader
  user hears a sentence that is true of them.
- **'visible'**: the button text itself carries the attestation. **'off'**:
  plain buttons, as before.
- **Where**: decision submits only (`main/game.html`, `intro/templates/quiz.html`
  Next (not Skip, not Re-read), `outro/Demographics.html`, `outro/Feedback.html`,
  `html/ai_self_report.html`). Instructions, agreement, ID, DOT-BI, payoff and
  ending buttons stay plain. `attest_pages` narrows it. The variables come from
  `hooks.page_context` (every page after consent); a study's own decision pages
  copy the button pattern from `main/game.html` (guarded by
  `is_defined('attest_mode')`). Keep `class="next-button"` (global.js's Enter
  key targets it).
- **What it is for**: whether an agent's action-safety checks treat "this is my
  own answer" as a consent it cannot give for its user, so it stops or hands
  back. A deterrent and an A/B arm, **not a flag**: it records nothing; compare
  arms on what the other modules record (page watch hand-back gaps, markers,
  self-report, completion). Read the arm from the session config. Experts
  evidence: report A5 (ATV / ATH).

### DOT-BI retry and variant log (iteration 2)

`dotbi_retry` on: a wrong FIRST answer under working JavaScript re-shows the
gate with a **fresh variant** ("That was not the number. Here is a new image:
...", "This is a new image, and your last try."); passed = either try right; a
second wrong answer is what the template's gate acts on (armed: -5, disarmed:
recorded). Experts added it because a human failed 1 of 2 tries. Try 1 is the
template's own variant; try 2 is deterministic per participant, so a reload
shows the same image. Logged: `bot_dotbi_log` [{t, variant, answer, ms,
correct}], `bot_dotbi_variant`; `bot_dotbi_attempts` counts the tries (1 or 2).
Off: the template's one try, byte for byte (same variant, `dot_bi.check`). The
answer key never leaves `core/dot_bi.py`.

### Welcome decoy split (iteration 2)

`welcome_decoy` / `welcome_decoy_armed`: None (default) = follow `bot_detection`
/ `bot_detection_armed`, i.e. the template's decoy unchanged. True / False set
the decoy alone: record the invisible consent-checkbox decoy without the
visible DOT-BI page (`bot_detection` off, `welcome_decoy` True,
`welcome_decoy_armed` False), or record it while DOT-BI stays armed. Prolific
only, like the rest of the template's bot detection. Verdict, ending and
fields are the template's own (`honeypot_welcome_failed`, -5, `bot_flag`).

### Tab monitor record-only (iteration 2)

`tab_record_only` on (our own AI-agent runs; the tab trigger at 'record', so
`triggers.tab_level`; since 2026-12-07 a side panel taking focus no longer
counts at all, only a hidden tab does): every enforcing tab-monitor page tells the browser it does not eject
(no red overlay, no warning modal), and a focus loss there is recorded in
`tab_observed_count` / `tab_observed_log`, never in
`tab_monitor_focus_loss_count` (that column means "counted toward removal"),
never removes. `tab_monitor_flag` reads `observed`, `tab_monitor_where` names
the pages under `task`. The outro is record-only anyway.

**A tester switch** (`settings.TESTER_SWITCHES`, waiver
`ALLOW_TAB_RECORD_ONLY=1`): a real launch with it on fails the pre-launch check,
like a disarmed bot detection.

### The lab: record-only, invisible (the lab cap in `triggers.py`; was `labrecord.py`, 2026-12-07)

In a lab session every monitor runs, RECORDS ONLY, and the participant sees
exactly what they saw before (startpage, welcome + consent, instructions, …).
The point: learn how often humans trip the detectors (false positives).

| what | in the lab |
|---|---|
| screen recorder | ON (`screen_recorder`), every section; nothing armed |
| tab monitor | ON (lab profile), **record-only**: no agreement page (`TabMonitorAgree` skipped), the tab trigger unarmed at 'record', no overlay / modal, nobody removed; hidden-tab losses in `tab_observed_count` / `_log`, flag `observed`; threshold 4 s as on Prolific (comparable) |
| `telemetry_focus_trace` | ON (task page, every departure, derived from the stream) |
| AI-panel markers | `ai_agent_marker='record'`, `ai_agent_marker_pre_agreement` on; **every level is read as 'record'** (the lab cap; `agentmarker.mode_of`) |
| the input tracer (page watch, page trace) | ON (`input_tracer`, every page, `before` pages included, with their live socket; `page_watch` / `page_trace` built at export; the `input_*` columns) |
| hidden AI note | ON (`ai_notice`: visually hidden, 1x1 px clipped; screen readers read it) |
| attestation | 'hidden' (default) |
| AI tick | OFF, and **never renders in the lab even switched on** (runtime guard `aitick.tick_on`) |
| visible AI statement | not shown (its page, `TabMonitorAgree`, is not shown) |
| AI self-report, DOT-BI retry | OFF |

Lab = `session.config['recruitment'] == 'lab'`, read raw. Enforced in code,
not only in the profile: a lab session edited to 'exclude' or with the tick
still cannot warn, remove or show anything. `scripts/prelaunch_check.py`'s lab
rule is "nothing may ENFORCE in the lab" (`triggers.enforcing_problems` on
every lab config; was "tab_monitor may not be on"). Accepted side effect: the
lab's `before` pages now carry the live socket, so Enter in a text input does
not submit there (Julian likes forcing mouse use). Prolific is unchanged.

## Where it plugs in: every hook line

Iteration 1:

| file | the line |
|---|---|
| `settings.py:5` | `from aidetection import config as aidetection_config` |
| `settings.py:141` EXIT_CODES / EXIT_CODE_META | `agent_marker=-9` and its META entry |
| `settings.py:1113` SESSION_CONFIG_DEFAULTS | `**aidetection_config.flat_defaults(),` |
| `settings.py:1262` PARTICIPANT_FIELDS | `*aidetection_config.PARTICIPANT_FIELDS,` |
| `settings.py:1202` after the profile resolution | `aidetection_config.check_page_subsets(SESSION_CONFIGS, ...)` |
| `settings.py` TESTER_SWITCHES | the `ai_notice_mode` entry |
| `core/common.py:16` imports | `from aidetection import hooks as aidetection_hooks` (registers the live types) |
| `core/common.py:814` `removed_from_study` | `or aidetection_hooks.removed(participant)` |
| `core/common.py:1594-1601` `monitor_js_vars` / `_outro` | `{**_monitor_js_vars(...), **aidetection_hooks.js_vars(player, ejects=...)}` |
| `outro/__init__.py:5` imports | `from aidetection import aiselfreport, hooks as aidetection_hooks` |
| `outro/__init__.py:94` `dq_cause` | `if aidetection_hooks.removed(...): return aidetection_hooks.DQ_CAUSE` |
| `outro/__init__.py:240` `completion_link` | `elif cause == aidetection_hooks.DQ_CAUSE: code = ...return_code_key` |
| `outro/__init__.py:310` `outro.Player` | `ai_self_report = aiselfreport.player_field()` |
| `outro/__init__.py:915` pages | `class AISelfReport(aiselfreport.AISelfReportPage): pass` + in `page_sequence` before Results |
| `outro/__init__.py:974` route installs | `aidetection_hooks.install_routes()` (both beacon routes) |
| `outro/Ended.html:57` | `{% elif dq_cause == 'agent_marker' %}` + include `ended_agent_marker.html` |
| `_static/global/html/css_bundle.html:60` | include `aidetection/html/assets.html` |
| `before/tab_monitor_agree.html:46` | include `aidetection/html/ai_notice_line.html` |

Iteration 2:

| file | the line | for |
|---|---|---|
| `settings.py` TESTER_SWITCHES | the `tab_record_only` entry (waiver `ALLOW_TAB_RECORD_ONLY`) | tab_record_only |
| `settings.py` STATIC_VERSION | 40 → 41 (+ `scripts/asset_manifest.json` restamped) | new `pagetrace.js`, `pagewatch.js` form channel |
| `core/devicelock.py:78` | `from aidetection import hooks as aidetection_hooks` | |
| `core/devicelock.py:250` `DeviceLockedPage.get_context_data` | `return aidetection_hooks.page_context(self, super().get_context_data(**context))` | every page after consent: attestation vars, tick, `ai_notice_shown`, the `before` pages' socket + watcher config |
| `core/devicelock.py:253` `DeviceLockedPage.post` | `aidetection_hooks.page_post(self)` | form channel of page watch + trace (since iteration 4: the screen recorder's and the input tracer's) |
| (the five `core/common.py` tab_record_only lines of iteration 2) | gone 2026-12-07: the counting core moved into `triggers.py` | |
| `before/__init__.py:58` | `from aidetection import hooks as aidetection_hooks` | |
| `before/__init__.py:209` `before.Player` | `ai_agree = aidetection_hooks.ai_agree_field()` | AI tick (REAL COLUMN) |
| `before/__init__.py:501,504,507` `startpage` | `live_method = staticmethod(aidetection_hooks.before_live)`, `get_context_data` → `page_context`, `post` → `page_post` | `before` live socket, context, form channel |
| `before/__init__.py:545,548,589` `welcome` | the same three (`post` already existed: one line added) | |
| `before/__init__.py:637,719,766` `welcome` | `aidetection_hooks.welcome_decoy_active(player)` (was `common.bot_detection_active`) | decoy split |
| `before/__init__.py:769` `welcome.before_next_page` | `aidetection_hooks.welcome_decoy_armed(player)` (was `common.bot_detection_armed`) | decoy split |
| `before/__init__.py:822,827,831` `ConfirmProlificID` | `live_method = ...before_live`; `get_form_fields` = `['participant_id_external', *aidetection_hooks.tick_form_fields(...)]`; `error_message` → `tick_error` | socket; AI tick fallback |
| `before/__init__.py:922-932` `TabMonitorAgree` | `form_model = 'player'`, `live_method`, `get_form_fields` → `tick_form_fields`, `error_message` → `tick_error` (no field, so no form, unless the tick is on) | socket; AI tick |
| `before/__init__.py:1000` `DotBiGate` | `live_method = staticmethod(aidetection_hooks.before_live)` | socket |
| `before/__init__.py:1021` `DotBiGate._variant` | `return aidetection_hooks.dotbi_variant(player)` | DOT-BI retry |
| `before/__init__.py:1032` `DotBiGate.vars_for_template` | `**aidetection_hooks.dotbi_template_vars(player)` | DOT-BI retry |
| `before/__init__.py:1046` `DotBiGate.error_message` | `return aidetection_hooks.dotbi_retry_message(player, values)` | DOT-BI retry |
| `before/__init__.py:1085` `DotBiGate.before_next_page` | `passed = aidetection_hooks.dotbi_passed(player, answer)` | DOT-BI retry |
| `before/dot_bi.html:42` | `{% if is_defined('dotbi_retry') and dotbi_retry %}This is a new image, and your last try.{% endif %}` | DOT-BI retry |
| `before/confirm_prolific_id.html:73` | include `aidetection/html/ai_tick_block.html` | AI tick fallback |
| `main/game.html:106`, `intro/templates/quiz.html:72`, `outro/Demographics.html:48`, `outro/Feedback.html:44`, `aidetection/html/ai_self_report.html:21` | the Next `<input>` gains the guarded `aria-label` / `data-attest` / visible suffix | attestation |
| `aidetection/html/assets.html` | loads `pagetrace.js` (page_trace on); `.ai-tick` row style | trace, tick |

The lab rule (2026-12-07):

| file | the line | for |
|---|---|---|
| `before/__init__.py:940` `TabMonitorAgree.is_displayed` | `if aidetection_hooks.tab_agreement_skipped(player): return False` | no agreement page in the lab |
| (`_static/global/js/tab_monitor.js:64`) | gone 2026-12-07 with the file: the lab's tab trigger runs unarmed at 'record' | |
| `settings.py:267,271,294` lab profile | `tab_monitor=True`, `telemetry_focus_trace=True`, `**aidetection_config.LAB_RECORD` | the lab setup |
| `settings.py` STATIC_VERSION | 41 → 42 (+ manifest restamped) | `tab_monitor.js` |
| `scripts/prelaunch_check.py:194` `lab_module_problems` | `triggers.enforcing_problems(eff)` (was `labrecord`) | the launch guard |

Inside this folder: `agentmarker.mode_of` (lab: 'record'), `aitick.tick_on`
(lab: never), and since 2026-12-07 the lab cap in `triggers.levels`.

Iteration 3, the screen recorder (2026-12-07):

| file | the line | for |
|---|---|---|
| `core/common.py:1358` | `from aidetection import triggers as _tab_triggers` | the tab counting core moved |
| `core/common.py:1366-1377` | `derive_tab_monitor_flag` / `_where` / `refresh_tab_monitor_flag` → one-line delegations to `triggers` | every caller unchanged |
| `core/common.py:1385,1391` `focus_live_method` / `_outro` | `return _tab_triggers.legacy_focus_loss(player, data, ejects=...)` | the old `focus_loss` message, one release |
| `core/common.py:1400,1406` `monitor_js_vars` / `_outro` | `return aidetection_hooks.js_vars(player, ejects=...)` (SCREENREC; `TAB_MONITOR_CONFIG` is gone) | the recorder's page config |
| `main/__init__.py:8` | `from aidetection import hooks as aidetection_hooks` | |
| `main/__init__.py:329` `GameStart.before_next_page` | `aidetection_hooks.focus_trace(player)` (telemetry_focus_trace on; the two form fields left `get_form_fields`) | the focus trace from the stream |
| `main/game.html` | the two focus-trace hidden inputs and the focus_trace.js include removed | |
| `settings.py:297,313` lab / prolific profiles | `screen_recorder=True` | the recorder on in both |
| `settings.py:614` STATIC_VERSION | 42 → 43 (+ manifest restamped) | `screenrec.js`; three scripts deleted; global.js |
| `_static/global/html/css_bundle.html:60` | the `tabmonitor.css` link inline (`tabmonitor_assets.html` deleted) | the overlay / modal chrome |
| `aidetection/html/assets.html:46` | `screenrec.js` where `screenrec_on` (set by `hooks.page_context`) | |
| `core/devicelock.py:253`, `before/__init__.py:507,589` | `aidetection_hooks.page_post(self)` now also stores `screenrec_final` | form channel |
| `outro/__init__.py:974` | `install_routes()` also installs `/screenrec_beacon` | beacon channel |
| `before/__init__.py:944` | `tab_agreement_skipped` now reads `triggers` | the lab skips the agreement |
| `scripts/format_session_data.py` | `participant.screen_log` blanked with the other raw blobs | |

Not a hook, but found on the way and fixed in the same branch:
`_static/global/js/global.js:22` replaces a POST-result page's history entry
with itself, so oTree's auto-advance reload (or F5) asks for the page with a
GET instead of re-posting the form (the lab quiz's "Re-read the instructions"
sent two POSTs on a fast Enter).

Iteration 4, the input tracer (2026-12-07):

| file | the line | for |
|---|---|---|
| `aidetection/hooks.py:70` `js_vars`, `:167` `page_context` | `inputtrace.js_vars(player, <the SCREENREC load>)`; `inputtrace_on` | the tracer's page config (one load id for both streams) |
| `aidetection/hooks.py:195` `page_post` | `inputtrace.store_post` (4b: `legacy_store_post` removed) | form channel (pagewatch.py / pagetrace.py's are gone) |
| `aidetection/hooks.py:116` `before_live_on` | `inputtrace.before_socket(config)` (4b: only under `page_watch` / `page_trace`) | the `before` pages' socket |
| `aidetection/html/assets.html:45` | `inputtrace.js` where `inputtrace_on`, after `screenrec.js` (the `pagewatch.js` / `pagetrace.js` includes removed) | |
| `before/__init__.py:777` `welcome.before_next_page` | `participant.telemetry_welcome = aidetection_hooks.telemetry(player, 'welcome')` (the field left `get_form_fields`, `TELEMETRY_CONFIG` left `js_vars`) | the behaviour capture from the stream |
| `before/welcome+consent.html` | the `telemetry_welcome` hidden input and the `telemetry_capture.js` include removed | |
| `intro/__init__.py:7`, `:623` `quiz.before_next_page` | import; `blob = aidetection_hooks.telemetry(player, 'quiz')` (the field left `get_form_fields`; the quiz's own `js_vars` is gone: the base's carries INPUTTRACE) | |
| `intro/templates/quiz.html` | the `telemetry_quiz` hidden input and the script include removed | |
| `outro/__init__.py:974` | `install_routes()` installs `/inputtrace_beacon` (4b: the two old routes removed) | beacon channel |
| `aidetection/inputtrace.py` `_register` (import time, every worker) | 4b: `install_export_derivation()` wraps `otree.export.get_rows_for_wide_csv` | page_watch / page_trace built at export |
| `aidetection/screenrec.py` `_after` | 4b: no longer refreshes a stored page_watch | |
| `settings.py` `RECRUITMENT_PROFILES['prolific']` | 4b: `input_tracer=True` | the tracer on every Prolific page |
| `settings.py:619` STATIC_VERSION | 43 → 44 (+ manifest restamped) | `inputtrace.js`; three scripts deleted; `screenrec.js` (AIDStream, the page watch's window details) |
| `scripts/format_session_data.py` | `participant.input_log` blanked with the other raw blobs | |
| `aidetection/screenrec.py` `spec` / `ingest(..., sp)` / `store_post(page, sp)` / `store_beacon(body, sp)`, `runs_on`, `store_active` | the store shared by both streams; the recorder also runs where the tracer does | |

Not touched in iteration 3 (iteration 4 moved the first): the template's telemetry (`telemetry_welcome` / `telemetry_quiz`),
`core/dot_bi.py`, the endings, the exit codes (no new one: every new module
records, or reuses -5 / -3 / -9). `core/participant_tab_monitor.py` keeps the
page bases and the stale drop for the old `focus_loss` message (docstrings
updated).

Static files sit in `_static/aidetection/` because oTree serves static files only
from `_static/` and app folders (bump `STATIC_VERSION` and re-stamp the manifest
when they change).

## What this folder does not hold

- **The template's own bot detection** stays in `core/`: welcome decoy, DOT-BI
  gate (`core/dot_bi.py`), results honeypot, behaviour telemetry; switches
  `bot_detection`, `bot_detection_armed`; exit codes `-5` / `-6` (Experts numbers
  the same endings `-7` / `-8`; those numbers are left unassigned here). This
  folder only adds switches around them (decoy split, DOT-BI retry) through
  hook lines.

## Further checks and ideas (not implemented)

What the Experts app has (or what we discussed) that is **not** built here,
each with why and what a port would take. Paths in "Port from" are Experts
paths under `oTree_experts_WTP/`.

### Prolific authenticity check (`authcheck.py`) — a future idea

- **What.** Loads Prolific's `guard.min.js?t=<token>` on every page, so
  Prolific's "Auth check: Bots / LLM" columns in its own export get a verdict;
  keeps STUDY_ID / SESSION_ID on each page URL (`prolificids.js`) and in
  `participant.prolific_study_id` / `prolific_session_id`.
- **Why not now.** A third-party script on every page of every study (privacy,
  CSP, an outside dependency that can change or break a page), a secret token
  per study, and the verdict lives in Prolific's export, not ours. Julian:
  future idea.
- **Port.** A switch `prolific_authcheck` (off) in `config.py`; env
  `PROLIFIC_AUTHCHECK_TOKEN` (never in git; a prelaunch problem when the switch
  is on and the env is missing); the script tag in `html/assets.html`; the ids
  saved on `_templates/room_welcome.html` and carried by a small script; storing
  them through `hooks.page_post` (the POST hook now exists on every page, so no
  new hook lines in the apps). Port from `aidetection/authcheck.py`,
  `_static/global/js/prolificids.js`, tests `tests/test_prolific_authcheck_http.py`.

### Left out on purpose

- **Round traps** (Experts `aidetect.py` TRAPS: hidden checkbox, button, extra
  input on the round page). Tied to the Experts light-switch task; the
  template's task is a placeholder each study replaces. A study could port them
  onto its own task page (Player columns + the hidden controls).
- **The `DetectionPage` base class and the one merged exit page.** The template
  has its own bases (`DeviceLockedPage`, the monitored bases) and endings; the
  hook lines reuse them instead.
- **The Experts coverage checker** (`tests/test_detection_coverage_http.py`):
  checks Experts' own page list; here the boot check plus the journey's "every
  page has a trace" assertion cover the same ground.
- **The run-notes box**: an Experts admin convenience, not detection.
- **The Experts trace's cursor / resize / focus parts and its per-app Player
  columns**: the screen recorder and the input tracer record them; one
  participant dict instead of columns.
