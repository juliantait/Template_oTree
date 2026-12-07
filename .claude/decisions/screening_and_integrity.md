# Decisions: Screening and integrity

Read when you touch the tab monitor, the focus trace, or bot and inattention detection.
Part of the template's decision log; how to read and write an entry is in
[`README.md`](README.md). Newest first.

---

## The input tracer on every page in both profiles; page_watch / page_trace built at export; input_* columns; compatibility removed — 2026-12-07 (iteration 4b)

Julian's decisions on the iteration 4 report (`_ai/inputtrace_report.md`;
this iteration's report `_ai/inputtrace2_report.md`, both untracked), each
binding. They supersede four bullets of the entry below (marked there).

1. **Input is tracked from start to finish, on both profiles.**
   `input_tracer=True` in `RECRUITMENT_PROFILES['prolific']` (the lab has it
   through `LAB_RECORD`): every page from welcome to the end, the `before`
   pages included, record-only and invisible. *Kept:* the Prolific `before`
   pages open NO live socket for it (`inputtrace.before_socket` is true only
   under the old `page_watch` / `page_trace` keys, i.e. the lab): the stream
   rides the page's POST and the beacon, so Enter in the ID field keeps
   submitting, as it always did on Prolific. *Rejected:* opening the socket
   whenever `input_tracer` is on (iteration 4's rule): it would change a
   Prolific participant's Enter key for a record-only recorder that needs no
   live reply. *Kept too:* `telemetry_behaviour_capture` ALONE still means
   welcome + quiz only, because that is a session frozen before
   `input_tracer` existed; its footprint is never widened after the fact.
2. **The one-release compatibility is gone**: the live types `pagewatch` /
   `pagetrace`, `/pagewatch_beacon` / `/pagetrace_beacon`, the posted hidden
   inputs `pagewatch_final` / `pagetrace_final` / `telemetry_welcome` /
   `telemetry_quiz` (`legacy_store_post`, `note_legacy_post`). The CONFIG
   keys `page_watch`, `page_trace`, `telemetry_behaviour_capture` stay as
   aliases: frozen session configs and the prelaunch checks read them. Do not
   "finish the clean-up" by deleting them. (`inputtrace.js` keeps
   `pagewatch_final` / `pagetrace_final` in its own skip list: the equivalence
   harness runs the frozen old scripts beside it, which still create those
   inputs; removing them would make the tracer count them as fields there.)
3. **The `form.submit()` difference is a FIX, not a regression**: the old
   behaviour capture posted its last 2-second snapshot when a page was
   submitted by `form.submit()` (no submit event); the derived blob ends at
   the real submit. No emulation of the old staleness. *Rejected:* replaying
   the 2 s timer to stay byte-equal on that path.
4. **Names approved**: `input_tracer` (config), `input_log` (field).
5. **`input_*` summary columns, like `screen_*`** (participant fields,
   `inputtrace.input_columns`, refreshed on every stored batch, record-only):
   paste / copy counts, value changes with no pointer or key near, values set
   with no event, teleports, re-entry jumps, clicks without approach,
   untrusted clicks / submits (a click within 100 ms after a trusted key is
   the template's own keyboard shortcut and is left out: global.js clicks
   the Next button on Enter, instructions.js on the arrow keys, both
   untrusted), fast keydown gaps, and `input_suspect`, a DRAFT rule for the
   owner: two of five signs on ONE page load. Two signs, one load, because
   each sign alone has a human source (autofill, a re-entering pointer, key
   rollover); the thresholds await the lab's base rate. Nothing reads them
   live; nothing is armed or shown.
6. **page_watch / page_trace are no longer stored during the study; they are
   BUILT AT EXPORT** (added to this iteration's scope by Julian; supersedes
   "derived fields are materialised" below and the open question about it).
   `inputtrace.install_export_derivation` wraps
   `otree.export.get_rows_for_wide_csv` once at import: the single row
   source of /ExportWide, `/api/export_wide` (so `scripts/export_data.py`
   and `format_session_data.py`) and Download data. Same keys and shapes;
   a row that already holds a STORED copy (a session run on iteration 4)
   exports it unchanged; a session with the key off exports them blank. The
   participant fields stay declared (old rows, the export column). The
   switches are read from the row's own `session.config.*` columns, so
   Download data's SQL count does not change. *Rejected:* building them in
   `format_session_data.py` from the CSV (a second implementation, and it
   drops them as large columns anyway); patching only Download data (the
   raw /ExportWide would lose them). *Cost:* the export of a lab session
   does the derivation work (one pass per participant), and the old drop
   counters `page_watch_dropped` / `page_trace_dropped` are no longer
   written (the caps still apply: an over-cap entry is left out, past the
   total a stub, as before). The wrapper is a monkeypatch of oTree: a new
   oTree that renames the function makes the install print a NOT INSTALLED
   line and the columns export blank, while Download data's own drift check
   (`_checked_export`) still fails loudly on the rename.

**Enforced:** `scripts/tests/inputtrace_export_test.py` (a real lab
participant recorded on 5a4b66f by `inputtrace_export_fixture_record.py`,
fixture `inputtrace_export_fixture.json`: built == stored byte for byte; the
wide rows, Download data's SENSITIVE table and the export CSV carry it; a
stored copy wins; keys off = blank; live batches never store the copies),
`inputtrace_stream_test.py` (B2 the shipped Prolific profile: the tracer on
every page to Results, the `before` pages without a socket; C the old hidden
input ignored; G the old types and routes gone; H the input_* columns and the
draft rule), `inputtrace_browser_check.py` (lab: the export has every page,
vars has none, a person is not suspect; Prolific: every page, no socket on the
`before` pages), `full_journey_test.py` (OFF: the tracer on every page and its
stream in input_log for every page; ON / LAB: page_trace / page_watch read
from /api/export_wide), `aidetection*_test.py`, `bot_detection_test.py` (the
lab's telemetry derived from posted streams).

---

## The input tracer: one recorder for input, the old input columns derived from its stream — 2026-12-07

AI detection iteration 4 (the screen recorder spec's "iteration B",
`_ai/screen_recorder_spec.md`; report `_ai/inputtrace_report.md`, both
untracked). Three browser recorders measured the participant's input three
ways (the page watch's path / clicks / hand-back block, the per-page trace,
the template's welcome + quiz behaviour capture); they are now ONE script
(`_static/aidetection/inputtrace.js`), ONE event stream per page load
(`participant.input_log`, `aidetection/inputtrace.py`) through the screen
recorder's store and transport (one implementation: `screenrec.ingest` with a
stream spec, `window.AIDStream` in `screenrec.js`). Deleted: `pagewatch.js`,
`pagetrace.js`, `_static/global/js/telemetry_capture.js`,
`aidetection/pagewatch.py`, `aidetection/pagetrace.py`; the page watch's
window half (sizes, departures, presence edges, injected nodes) is the screen
recorder's (it gained the few details it lacked: focus at `V`, the move that
opens presence, the injected node's text / shadow / attribute names, the 2 s
body scan).

Julian's decisions (7 Dec), each binding:

1. **Minimal sprawl**: `aidetection/` + `_static/aidetection/` only.
2. **Input tracer and challenges are separate categories**: decoy, DOT-BI,
   honeypot, attestation, AI tick / notice, self-report untouched.
3. **Every existing column stays, DERIVED**: `telemetry_welcome` /
   `telemetry_quiz` (Player and participant copies; the `bot_*` columns of
   `format_session_data.py` unchanged), `page_watch`, `page_trace` (same keys,
   shapes and key names: the app's name in the URL, `Introduction/quiz#7`).
4. **Lab: record-only and invisible; recording never depends on arming; same
   thresholds online and in the lab.** The tracer has no trigger and no UI.
5. **Privacy unchanged**: never key identities, typed values or clipboard
   contents (an `E` event carries a value's LENGTH, as the old input-jump
   rule needed).
6. **Transport like the screen recorder**; caps per page and total as before.
7. **Config**: one new key `input_tracer` in `aidetection/config.py`; the old
   keys stay as COMPAT ALIASES (`page_watch`, `page_trace`: tracer on every
   page + their derived field; `telemetry_behaviour_capture`: tracer on the
   welcome and quiz pages only + the two blobs), so frozen sessions and the
   prelaunch checks keep working.

Further decisions made while building (say so if wrong):

- **Prolific's footprint does not grow.** (SUPERSEDED the same day by
  iteration 4b, entry above: the tracer runs on every Prolific page.) With only
  `telemetry_behaviour_capture` (the Prolific profile) the tracer runs on the
  welcome and the quiz page, as the old capture did, never on every page; the
  welcome page keeps no live socket (its stream rides the POST, Enter in a
  field keeps submitting). *Rejected:* the tracer on every Prolific page
  (more data on participants than before: Julian's call, not made here).
- **The screen recorder runs wherever the tracer does** (`screenrec.runs_on`),
  even with `screen_recorder` off, because the derived columns read blur /
  hidden from its stream. Both shipped profiles run it anyway.
- **The telemetry blob is derived at the page's accepted POST**
  (`hooks.telemetry` in `welcome` / `quiz` `before_next_page`) from the load
  that submitted, cut at its exit event; it is no longer a form field, so
  nothing the browser posts under that name is taken as the blob, except
  from an old cached page, one release, when no stream came.
- **Derived fields are materialised in `participant.vars`** (SUPERSEDED by
  4b: `page_watch` / `page_trace` are built at export) as the streams
  arrive (`page_watch` / `page_trace` only while their keys are on), not
  computed at export, so oTree's own export and Download data show them
  unchanged. Cost: the lab stores the stream and its derivations (an open
  question for Julian: retire the materialised copies later).
- **One release of compatibility** (REMOVED in 4b) for pages still open on the old scripts:
  the live types `pagewatch` / `pagetrace`, the hidden inputs
  `pagewatch_final` / `pagetrace_final` / `telemetry_*`, the two old beacon
  routes.
- **Known differences** (the rest equal): `seq` counts batches; a page
  submitted by `form.submit()` (no submit event) used to post the capture's
  last 2-second snapshot, the derived blob ends at the actual submit (4b:
  confirmed as a fix); past
  2000 hand-back / input events on one page the per-field counts stop.

**Enforced:** `scripts/tests/inputtrace_legacy_equivalence_test.py` (the old
scripts' outputs recorded by `inputtrace_harness.py` beside the new pair on
one page under one fake clock, frozen in `inputtrace_equivalence_fixture.json`;
every derived key equal; red with `INPUTTRACE_EQ_PERTURB=1`),
`inputtrace_browser_check.py` (the same comparison live against the frozen
copies in `scripts/tests/legacy_inputtrace/`, then a lab and a Prolific
journey in Chromium, no-JS), `inputtrace_stream_test.py` (scope, sockets,
the derived columns at the POST, compat, caps), `aidetection*_test.py`,
`task_page_test.py` (the quiz keeps the base's js_vars), the journey's
recorder legs.

---

## The screen recorder: one recorder, one stream, triggers on top; only a hidden tab is a tab violation — 2026-12-07

AI detection iteration 3 (spec `_ai/screen_recorder_spec.md`, inventory
`_ai/screen_recorder_inventory.md`, both untracked). Five browser recorders
measured "the window" five different ways (tab monitor, focus trace, telemetry,
page trace, page watch); the tab monitor, the focus trace and the AI-panel
marker watch are now ONE script (`_static/aidetection/screenrec.js`), ONE
compact event stream per page load (`participant.screen_log`,
`aidetection/screenrec.py`) and ONE trigger engine (`aidetection/triggers.py`)
that alone decides what an event does. Deleted: `tab_monitor.js`,
`focus_trace.js`, `agentwatch.js`, `tabmonitor_assets.html`,
`aidetection/tabrecord.py`, `aidetection/labrecord.py` (their rules live in
`triggers.py`). Code stays in `aidetection/` + `_static/aidetection/`
(everything in one place, Julian); `core/common.py` keeps one-line delegations
so no caller changed.

Julian's decisions (7 Dec), each binding:

1. **Levels `off` / `record` / `warn` / `remove`.** `warn` warns at every
   occurrence and NEVER removes; `remove` warns, then removes at the max-th
   (the old tab monitor; the old marker `'warn'`). The marker's `'exclude'`
   stays working as an alias: `remove` with max 1. **Consequence, on
   purpose:** a config with `ai_agent_marker='warn'` (the `AGENT_TEST` preset)
   no longer removes at the 2nd showing; use `'remove'` for the old behaviour.
   The tab trigger's level: new key `trigger_tab` (None = follow the old keys,
   so a frozen session keeps its behaviour: `tab_monitor` on = `remove`,
   `tab_record_only` = `record`).
2. **Only a HIDDEN tab is a tab violation.** A departure past
   `tab_monitor_threshold_ms` counts toward `tab_monitor_*` only with the tab
   hidden (`visibilitychange`). A focus loss while the tab stays visible (a
   browser side panel such as Claude in Chrome, a second screen, an OS
   dialog) is NOT a tab violation any more: it feeds a separate **side-panel
   trigger, record-only** (`screen_side_panel_count`, a `T` event), until lab
   data shows how often humans do it. **This changes the Prolific tab
   monitor:** before, a blur alone held for 4 s warned and (the 2nd) removed.
   *Accepted cost:* an alt-tab to another application that leaves the browser
   window visible is no longer a violation (most OSes and Chrome report a
   fully covered window as hidden, a partly covered one not). *Rejected:*
   keeping blur in the tab trigger, which is what made AI side panels and
   second screens look like tab switches. The red countdown overlay now runs
   on a hidden tab only, so in practice a participant sees the modal on
   return, rarely the overlay.
3. **Unarmed triggers are evaluated at `record`.** The lab (nothing armed) and
   the pages before the agreement fill the verdict columns ("what would have
   fired"): `screen_tab_count` / `screen_side_panel_count` on every page,
   `tab_observed_*` on the lab's monitored pages, the marker log with mode
   `pre_agreement` on the `before` pages (so `ai_agent_marker_pre_agreement`
   now only decides whether those pages open a live socket; without it the
   events ride the page's POST).
4. **The input tracer is the next iteration.** Mouse path, clicks, keys,
   paste, the page trace and behaviour capture are untouched; the page watch
   keeps its duplicate focus / window / injection parts until then. (Done
   2026-12-07, iteration 4: entry above.)
5. **Every existing column stays**, derived from the stream:
   `tab_monitor_*`, `tab_observed_*`, `agent_marker_*`,
   `main.Player.focus_trace_*` (now computed on the server at the task POST
   from that load's events, old rules; the two hidden inputs are gone).
   `screen_log` is one raw-export column.

Further decisions made while building (say so if wrong):

- **Arming moved to the server**: the stage stamp `tab_monitor_agreed`, not
  `sessionStorage` (a second spelling of "armed" that a cleared storage or a
  second tab gets wrong). The agreement page still writes the flag for one
  release; `focus_loss` (the old message) is still handled for one release,
  counted as a tab loss (it has no kind).
- **The lab threshold stays 4 s**, comparable to Prolific; the focus trace
  still records every departure. The hidden AI note stays in the lab.
- **Prolific `before` pages keep no live socket** (deviation from the spec,
  which gave them one whenever the recorder runs): the recorder there sends
  by the page's POST and the beacon, so Enter in the Prolific ID field keeps
  submitting. The lab's `before` pages have their socket as before.
- **Missed-at-least fixed**: the server total now includes
  `tab_observed_count`. The old core compared the client's running count
  with the two removal / outro counters only, so after record-only losses
  (every lab session, `tab_record_only`) the first outro loss reported a false
  `tab_monitor_focus_losses_missed_at_least`.
- **The client click guard is one rule** (blur while the mouse is down or
  within 300 ms of mousedown / mouseup), the union of the tab monitor's and
  the focus trace's former two.

**Enforced:** `scripts/tests/screenrec_legacy_equivalence_test.py` (the old
counting core frozen in the test; every legacy column equal on the same
sequences, both through a stream `D` event and the old `focus_loss`; red with
the frozen or the production threshold perturbed),
`screenrec_trigger_test.py` (levels, arming x phase, lab cap, side panel,
hidden-only, markers; red with the lab cap and the hidden-only rule neutered),
`screenrec_stream_test.py`, `screenrec_browser_check.py` (Chromium, real
socket, POST and beacon fallbacks, the side-panel scenario, the no-JS submit),
`focus_trace_test.py`, `aidetection*_test.py`, the journey's lab legs.

---

## The lab is record-only: every monitor runs, nothing is shown, nobody is removed — 2026-12-07

> **Code moved 2026-12-07 (the screen recorder, entry above):** `labrecord.py` /
> `tabrecord.py` are now the trigger engine's lab cap and the tab trigger at
> `record` (`aidetection/triggers.py`); `TAB_MONITOR_ARMED` is gone (the lab's
> tab trigger runs unarmed at `record`, which is what it did); only a hidden
> tab counts. The decisions below stand.

Julian: "in the lab everything is record only." One rule: in a lab session every
monitor runs, RECORDS ONLY, and is invisible to the participant. Lab participants
see exactly what they saw before (startpage, welcome + consent, instructions, …:
no new page, overlay, warning, modal or text) while we gather data on human use,
to learn the detectors' false-positive rates. Code: `aidetection/labrecord.py`
(the rule), `aidetection/tabrecord.py` (the tab-monitor path), the lab profile
in `settings.py` (+ `aidetection/config.LAB_RECORD`).

- **The tab monitor is ON in the lab, record-only, without its agreement page.**
  Supersedes "a lab session that turns the monitor on gets the agreement page
  too" (2026-08-12) and the prelaunch rule "tab_monitor may not be on in the lab".
  Focus losses go to `tab_observed_count` / `_log`, flag `observed`, through the
  `tab_record_only` machinery; `before.TabMonitorAgree` is skipped
  (`hooks.tab_agreement_skipped`), and since nothing else arms `tab_monitor.js`
  the server sends `js_vars.TAB_MONITOR_ARMED` on the lab's monitored pages
  (STATIC_VERSION 42). *Why not set `tab_record_only=True` in the lab profile:*
  that key **stays a Prolific tester switch** (ALLOW_* waiver, for our own AI
  agents); the lab is the normal setup and must never need a waiver.
- **Enforced in code, not only in the profile.** A lab session reads
  `ai_agent_marker` 'warn' / 'exclude' as 'record' (`agentmarker.mode_of`), the
  tab monitor never enforces (`tabrecord.on`), and the agreement page never
  shows, so a misconfigured lab session (edited in the admin, or a fork's
  config) still cannot warn, remove or tell anyone anything. "Lab" = the
  session's `recruitment` read raw (resolved into every config at import).
- **The AI tick is Prolific-only: a RUNTIME GUARD** (`aitick.tick_on` refuses in
  the lab), chosen over a boot check because a boot check sees only the configs
  in `settings.py`, not a session created with the tick switched on through the
  admin's editable fields.
- **The lab profile turns on** the marker watch ('record', also on the `before`
  pages), page watch, page trace, `telemetry_focus_trace`, the hidden AI note
  (visually hidden: 1x1 px, clipped; measured in the browser check) and the
  hidden attestation (already default). **Off:** the tick, the visible AI
  statement (its page is not shown anyway), `ai_self_report` (a visible page),
  `dotbi_retry` (bot detection is off in the lab anyway). Prolific is unchanged.
- **Accepted side effects (Julian, 2026-12-07).** With the recorders on, the
  lab's `before` pages carry oTree's live socket, so `live.js` blocks Enter in
  text inputs there, as on every monitored page already: accepted, Julian likes
  forcing mouse use. The hidden attestation stays ('hidden' confirmed). A
  screen-reader user hears the hidden note; it is addressed to AI assistants
  and harmless to a human (as on Prolific).
- **prelaunch_check's lab rule is now "may not ENFORCE in the lab"**: it asks
  `labrecord.enforcing_problems` of every lab config and fails only if the rule
  would not hold (plus `quiz_comprehension_dq`, unchanged). *Rejected:* keeping
  "tab_monitor may not be on": it would forbid the record-only monitor that is
  now the lab default.
- **What a lab "observation" means.** `tab_observed_count` counts departures
  held past `tab_monitor_threshold_ms` (4 s), deduped, as the Prolific counter
  does; `focus_trace_departures` (task page) counts every departure. Neither
  removes anyone; the experimenter dashboard does not show lab observations.

**Enforced:** `scripts/tests/aidetection_lab_test.py` (in-process: the profile,
the pure rule, prelaunch, a shipped and a misconfigured lab session, the
Prolific paired presence; red with the rule neutered and with the old
prelaunch), `full_journey_test.py` LAB legs (page order, no visible AI markup,
every recorder stored, the misconfigured lab finishes; every page's visible
text equal to main 9ce071a's per treatment cell; red on main and with the rule
neutered), `aidetection_lab_browser_check.py` (Chromium: arms without
agreement, blur recorded with no overlay, hidden note 1x1 clipped on every
page, focus trace, misconfigured exclude records), `render_check --diff`,
`prelaunch_check.lab_module_problems`.

---

## AI detection iteration 2: the rest of Experts' generic modules; attestation ON by default — 2026-12-07

Julian: "bring in everything" generic from Experts, same design rules as
iteration 1 (code in `aidetection/`, one hook line per place, one settings
block, reuse template machinery). Built: pre-agreement marker watch, AI tick,
per-page trace, page-watch POST channel, attestation buttons, DOT-BI retry,
welcome decoy split, `tab_record_only`. Details and every hook line:
`aidetection/README.md`.

- **The attestation buttons are ON by default ('hidden')**, the one deliberate
  exception to "every switch OFF" (Julian, 2026-12-07). Why it is safe: 'hidden'
  changes nothing a sighted participant sees (value stays "Next", the box does
  not move: render_check --diff and the browser check's box comparison), only
  `aria-label` / `data-attest` of the decision buttons. A screen-reader user
  hears "Next: this is my own answer", which is true of a human. It records
  nothing; it is an A/B arm read from the session config. *Rejected:* off by
  default (Julian wants every study to carry the hidden arm). Do not "fix" the
  default back to 'off' to match the other modules.
- **The `before` pages use the same live socket as the monitored pages** (Julian:
  "every page follows the same idea"), not a beacon or a hidden input. Every
  `before` page binds `hooks.before_live` (the shared live channel only), but
  `hooks.page_context` sets oTree's `has_live_method` to False unless a
  `before`-page recorder is on (pre-agreement watch, page watch, page trace), so
  off the page has no `live.js`, no `#liveform`, no socket: byte-for-byte the old
  page for the participant. Checked first: startpage is a normal Page; the room
  gate is `_templates/` (not a page); the welcome decoy and the no-JS paths do
  not touch the socket. One side effect while on: oTree's `live.js` swallows
  Enter inside text inputs (as on every monitored page already). Never on the
  screen-out page (an ending). *Rejected:* a beacon route for markers (a second
  transport for one concept).
- **Pre-agreement is record-only whatever the mode**, on every `before` page
  incl. DotBiGate (after the agreement, but unmonitored): logged `mode
  'pre_agreement'`, never counted. Enforcement still starts only after the
  agreement, as the participant was told.
- **Per-page trace kept beside the template's telemetry, not replacing it.** It
  is a superset of `telemetry_capture.js` (per-field detail, end-state scan,
  every page); the template's `telemetry_welcome` / `telemetry_quiz` still feed
  `format_session_data.py`'s flags, so they stay. The Experts cursor / resize /
  focus parts were not ported (the page watch records them); stored as one
  participant dict like the page watch instead of Experts' per-app Player
  columns, so no hook per page and no schema per study.
- **The page-watch final snapshot rides the POST again** (`hooks.page_post` on
  `DeviceLockedPage`, `startpage`, `welcome`). The iteration-1 beacon at the
  submit dropped snapshots over ~60 kB. Latest per page load still wins, so a
  pagehide beacon or a live message serialised after the form one may replace
  it: by design, it holds strictly more.
- **The AI tick lives on `before` pages only** (`before.Player.ai_agree`, a real
  column, blank when off). Fallback (`ai_notice_fallback_pages`, default the ID
  page) applies when no visible page will be shown, asked live through the
  visible page's own `is_displayed`, because the default fallback comes BEFORE
  the agreement page in the sequence (Experts' fallback came after). Boot check:
  only the pages that place the tick can be named.
- **`tab_record_only` records into its own fields** (`tab_observed_*`), never
  into `tab_monitor_focus_loss_count` (which means "counted toward removal",
  and would make the flag read `warned` for someone never warned); the flag
  reads `observed`. It is a **tester switch** (waiver `ALLOW_TAB_RECORD_ONLY`),
  like a disarmed bot detection: a real launch must not ship the monitor's
  removal off by accident.
- **DOT-BI retry is one more try, not a knob** (`dotbi_retry` bool,
  `MAX_TRIES = 2`, Experts' value): try 1 is the template's variant unchanged;
  the wrong first try is graded in `error_message` (the only place oTree
  re-renders). **The decoy split's** None = follow, so the default is the
  template's decoy unchanged; Prolific-only, like all of bucket A.
- **No new exit code.** Every new module records, or reuses `-5`; `-7` / `-8`
  stay unassigned.
- **Not built: the Prolific authenticity check** (a third-party script on every
  page plus a secret token; Julian: future idea). README "Further checks and
  ideas".

**Enforced:** `scripts/tests/aidetection2_test.py` (81 checks, in-process; red
with the hooks reverted: 29 FAIL across every section),
`scripts/tests/aidetection2_browser_check.py` (Chromium: pre-agreement record
on welcome, a whole journey with a trace and page-watch entry for every page
and the final snapshots by POST, the hidden attestation's accessible name and
unchanged box, the tick; red with the hooks reverted and, for the POST channel,
with iteration 1's `pagewatch.js`), `full_journey_test.py` OFF (hidden
attestation present, no `before` socket, no trace) and ON (a trace entry for
every page, `before` sockets, the tick), the boot check, `tester_switches_test`.

---

## AI detection lives in its own folder, off by default, plugged in by one-line hooks — 2026-12-06

AI detection iteration 1, ported from the Experts study (`Experts/oTree_experts_WTP/aidetection/`).
Julian's design rules: as little invasive as possible; all code in `aidetection/`
with its README; one hook line per place it plugs in; one settings block
(`aidetection/config.py`, spread into SESSION_CONFIG_DEFAULTS); off by default, so
a study that never turns it on behaves exactly as before; reuse what the template
has (BlockOv, `core/livechannel.py`, EXIT_CODES / EXIT_CODE_META, TESTER_SWITCHES,
`core/otree_routes.py`).

- **Ported:** the AI-panel markers (`ai_agent_marker` off / record / warn /
  exclude, exit **-9**), the AI notice (hidden note + one agreement statement), the
  AI self-report (its own outro page before Results), the page watch recorder.
  Module list, hook lines and evidence: `aidetection/README.md`.
- **Not moved:** the template's own bot detection (welcome decoy, DOT-BI, results
  honeypot, telemetry; `-5` / `-6`) stays in `core/`. Moving it is churn with no
  behaviour change and would touch every test that names it; the README points to
  it. *Rejected:* starting from the Experts folder wholesale (its gates duplicate
  ours under other exit numbers, `-7` / `-8`).
- **`-7` / `-8` stay unassigned.** The template had the bot-return and no-JS
  endings first as `-5` / `-6`; renumbering would change existing data meaning.
  Unassigned (not reused) so one number never means two things across the two
  codebases. `-9` is the same in both.
- **Monitored pages only, outro record-only.** The marker watcher runs where the
  tab monitor's live socket already is (every page after `before.TabMonitorAgree`),
  which also gives "enforce only after agreement" for free. The outro never
  removes anybody (the tab monitor's asymmetry: the task is over). *Rejected for
  now:* Experts' pre-agreement record-only watch on the entry pages (needs a live
  socket on `before`, i.e. a live method on pages that have none). *Superseded
  2026-12-07 (iteration 2, above): built, record-only, over a live socket the
  `before` pages open only while switched on.*
- **The phase is read from the page class** (`agentmarker._page_ejects`: an
  OutroMonitoredPage is record-only), looked up from the server's record of the
  current page, never from the browser. Unknown = record-only (the safe direction).
- **Removal reuses the template's endings:** `common.removed_from_study` and
  `outro.dq_cause` each gain one line, `outro/Ended.html` one branch with its own
  sentence, the Prolific code is `prolific_bot_return_code` (as in Experts; already
  guarded at launch). No new ending page.
- **`ai_notice_mode='allow'` is a tester switch** (waiver `ALLOW_AI_NOTICE_ALLOW`),
  not Experts' boot hard stop: the template has one registry for test-phase values.
- **The visible AI line is a statement in the agreement list**, confirmed by "I
  agree" like the others, not Experts' required tick: the template's agreement
  shape has no tick boxes, and a tick needs a form field on a `before` page.
  *2026-12-07: the tick exists as an option (`ai_notice_tick`, off); the
  statement stays the default.*
- **Page watch without the POST channel:** the final snapshot at a submit goes out
  as a beacon (no POST hook exists on every page). Snapshots over the ~60 kB
  beacon limit rely on the 2-s live messages. *Superseded 2026-12-07: the POST
  channel is back (iteration 2, above).*
- **Static files in `_static/aidetection/`**, the one exception to "all in
  `aidetection/`": oTree serves static files only from `_static/` and app folders.

**Enforced:** `scripts/tests/aidetection_test.py` (in-process, real sockets: OFF
renders and writes nothing; each module on; red with the hooks reverted: 43
FAIL then a crash), `scripts/tests/agentmarker_browser_check.py` (Chromium,
injected markers; red with the hooks reverted), `full_journey_test.py` with and
without `AIDETECTION_ON=1`, the boot check `aidetection_config.check_page_subsets`.

---

## A stale tab's focus loss is not counted — 2026-12-06

Ported from the Experts study (commit 648d5ea, `tabmonitor.drop_stale`). oTree
routes a live message by page CLASS NAME only, so a tab left open on round 1's
task page reached the participant's row on round 2's, and its focus losses
counted, up to a disqualification. Such a loss is not a departure from the
study at all: it fires when the participant leaves the OLD tab, usually to go
back to the live one. `common._monitor_js_vars` now puts the page index into
`TAB_MONITOR_CONFIG.page_index`, `tab_monitor.js` sends it with every focus
loss, and `participant_tab_monitor.drop_stale` (in the one live-method wrapper
both phases bind) drops a report naming another index before the counting core,
logging it in `participant_extra['tab_monitor_stale']`.

- **A report with no index counts as before** (a page served before the change,
  still open): absence of evidence is not evidence of a stale tab.
- **The stale tab is not told.** oTree answers live messages only to the sockets
  of the participant's CURRENT page index, so a reply would land on the live tab.
- **No switch.** Experts kept `tab_ignore_stale` (default on); here counting a
  stale tab's report is a defect, not a design choice, and a switch only coherent
  at one value is the knob CLAUDE.md warns about. *Rejected* for that reason.
- **Placed in `participant_tab_monitor`, not in `common._apply_focus_loss`**, so
  the counting core keeps one job and the stale check sits beside the live
  channel dispatch that also reads the page index (`livechannel.is_stale`, the
  same helper the round clock uses).

**Enforced:** `scripts/tests/tab_monitor_stale_test.py` (real sockets, both
phases, the no-index case, six stale reports over a threshold of 3; red with the
drop removed: 9 checks), `scripts/tests/tab_monitor_stale_browser_check.py`
(Chromium: the report really carries `page_index`; red with it removed from
`tab_monitor.js`).

---

## One shared live channel and one blocking overlay — 2026-12-06

Ported from the Experts study (commit 648d5ea, 2026-12-03), where both were
built as groundwork for an AI-side-panel warn mode; that warn mode is a later
port, so these two pieces ship now with no AI-specific code in them.

- **`core/livechannel.py`.** oTree gives a page one `live_method`; on every page
  after the agreement it is the tab monitor's. A message type that belongs to
  every monitored page now REGISTERS (`livechannel.register(type, handler)`)
  instead of growing a branch in each live method: the monitored bases bind
  `participant_tab_monitor.monitored_live_method` / `outro_live_method`, which
  call `livechannel.dispatch` first and fall through to the monitor's handler
  for everything else, and `outro.results_live_method` now delegates to
  `outro_live_method` (not to `common.focus_live_method_outro` directly, which
  would skip the channel). The monitor's own `focus_loss` and the clock's
  `page_clock` cannot be registered (refused with a `ValueError`), and a raising
  handler is swallowed so it can never take the monitor down with it.
  **Not routed through it:** the round clock (`page_clock.TimedPage`) keeps its
  per-class wrapper, because its handler needs the page class and a global
  registry keyed on the type does not have it. It shares the page-index helpers
  (`current_index`, `is_stale`) instead, so "which page is this message from"
  has one implementation. *Rejected:* the Experts signature `handler(player,
  data, page)`; this template's live methods are plain staticmethods with no
  page class to pass.
- **The blocking overlay (`blockov`) is a SKIN on tier 3 of the notification
  ladder, not a fifth popup.** Experts built it as its own fixed component with
  its own z-index; here the ladder already has "the study has stopped" (tier 3,
  `popup--takeover`), so the markup is `popup popup--takeover blockov
  blockov--<variant>` and `blockov.css` only adds the dark backdrop for the
  `device` / `neutral` variants and the white message box with a coloured edge
  (`excluded` keeps the takeover's red). Server partial
  `_static/global/html/blockov.html` (renders visible, needs no JavaScript),
  script twin `BlockOv.show/hide` (`blockov.js`, textContent only), both linked
  from `css_bundle.html` after the tab-monitor assets (it overrides the
  takeover's background at equal specificity, so order matters). Left out of the
  port on purpose: Experts' `BlockOv.note`, because the round clock's reload
  note already has its one implementation (`.clock-note`, `page_clock.js`). The
  tab monitor's own red overlay stays `.tabmon-overlay` (it has a countdown and
  owns the disqualification route). `BlockOv.show`'s optional action button is
  for an action that does not dismiss (reload, say); a notice that can be closed
  is a tier-2 modal.

**Enforced:** `scripts/tests/live_channel_test.py` (a registered type answered
over a real monitored page's socket with the monitor still counting behind it, a
raising handler, the outro and Results' dispatcher, reserved types, `is_stale`,
the partial's escaping and the asset links; red with the dispatch removed);
`scripts/tests/blockov_render_check.py` (measured in Chromium at 1280x720 and
390x844; red with `blockov.css` emptied); `task_page_test.py` §1 pins the bound
live methods by identity.

---

## DOT-BI keeps its place while the image loads — 2026-12-02

Julian: "make the DOT-BI appear with a placeholder of the same size ... so it
doesn't flicker in location when it finally actually loads". Two jumps, both fixed.

- **The image box is reserved from the first paint.** The ~2.5 MB GIF had only
  `width: 400px; height: auto`, so its box was 2px tall until it loaded and the
  label, number box and Continue then moved down ~186px (1280px) / ~129px (390px).
  The `<img>` now carries `width="400" height="336"` (the variants' real size;
  the browser maps it to `aspect-ratio: auto 400 / 336`) and `.dotbi-image` in
  base.css repeats the ratio, with a light `--sunken` fill as the neutral
  placeholder that the opaque GIF paints over. *Rejected:* a fixed `height` (squashes
  the image at phone width) and a JS-sized placeholder (only works once JS runs).
  If a fork vendors variants of another size, change the 400/336 in both places.
- **The challenge is revealed while the page is parsed, not by `dot_bi.js`.** The
  script loads at the end of the body, so the browser could paint the no-JS
  fallback first and then swap it for the challenge (measured CLS ~0.10). An
  inline script at the top of `.dotbi-wrap` now adds `.dotbi-ready` and sets the
  "JS ran" flag (`bot_dotbi_js` moved to the top of the wrapper for that);
  `dot_bi.js` repeats both (idempotent) and still does timing and `required`.
  With JS off neither runs, so the `-6` route is unchanged.
- Enforced: measured once (`_ai/dotbi_placeholder_measure_2026-12-02.txt`: 0px
  shift at 1280 and 390, CLS 0 from the DOT-BI); no test pins the geometry.
  `bot_detection_test.py` §2 still pins the no-JS route.

## AI-bot & inattentive-participant detection — the two-bucket build — 2026-09-08

Built from `_ai/ai_bot_detection_spec.md` (design settled by Julian 2026-09-07).
Adds a detection layer that distinguishes "a bot arrived" from the existing
tab-monitor / comprehension / device gates, keeps it invisible in the lab, and
can be disarmed for the AI bots we run to test our own studies. The design rests
on an **A/B split**, and every piece below is placed to keep that split coherent.

- **Two orthogonal new controls, not one.** `bot_detection` is the MODULE flag
  (bucket A on/off), resolved ON in the prolific profile and absent/OFF in the
  lab, read via raw `common.flag` (missing ⇒ off). `bot_detection_armed` is a
  **fourth independent axis** in `SESSION_CONFIG_DEFAULTS` (default `True`),
  **not** in any recruitment profile and **not** tied to DEBUG or study type,
  read via `common.cfg` (missing ⇒ armed, the safe direction). *Why two, kept
  apart:* the module can be present-but-not-ejecting so our AI testers run the
  gates and record verdicts without being screened out — and that has to work in
  **study mode** (`OTREE_PRODUCTION=1`), which is exactly when a DEBUG- or
  study-type-tied switch would be unreachable. Enforced: `common.bot_detection_active`
  (module runs) vs `common.bot_detection_armed` (and ejects); the fourth-axis
  header in `settings.py`; `scripts/tests/bot_detection_test.py` §3.

- **A disarmed launch LOUD-FAILS but is OVERRIDABLE — the tension is the point.**
  Because the switch is reachable in production, `settings._prelaunch_problems`
  makes `bot_detection_armed=False` a hard-stop (so `scripts/prelaunch_check.py`
  exits non-zero and the boot banner prints it in the `####` block), for ANY
  recruitment and regardless of DEBUG. It is deliberately waivable by an explicit
  `ALLOW_DISARMED_BOT_DETECTION=1`, which turns the failure into a printed,
  acknowledged waiver line (`_disarmed_waiver_line`, shared by the banner and the
  script). Since 2026-12-06 this is the first entry of the tester-switch registry
  (`settings.TESTER_SWITCHES`; settings_and_parameters.md, "Tester switches are one
  registry"), and the three helper names are views of it. *Rejected:* softening to an advisory (a forgotten disarm would ship a
  wide-open study) and hardening to unskippable (a disarmed study-mode bot run
  must be possible on purpose). Enforced: `bot_detection_test.py` §7 pins all
  three cases.

- **Two ejectors, both GENTLE, one shared ending.** The welcome decoy honeypot
  (A1, `before.welcome`) and the DOT-BI visual gate (A2, `before.DotBiGate`) both
  set exit `-5 bot_return`, split by `participant.bot_detection_cause` ∈
  {`honeypot_welcome`, `dot_bi`}, and route to ONE non-accusatory
  `outro.NeutralReturn` screen (prominent RETURN button, "no penalty" wording,
  never revealing the mechanism). *Why gentle, not a DQ:* a real human can trip
  either (a password manager ticking a hidden control; a `prefers-reduced-motion`
  reader who genuinely cannot solve a motion challenge), so it must never accuse
  — the false-positive class and the gentle handling are tied. The collapsed-
  distinction rule is satisfied by the CAUSE (two populations, one code), and
  `-5`/`-6` are kept apart from the punitive `-2`/`-3`. Enforced:
  `common.is_neutral_return` (one predicate read by the routing belt and the
  page), `Ended.is_displayed` narrowed to cede these, `bot_detection_test.py`
  §1/§1b.

- **No-JavaScript at DOT-BI is its OWN code (`-6 no_javascript`), and the
  off-switch does not touch it.** JS-capability is not a bot signal, so it gets a
  separate neutral code and its own return code, but the same gentle screen. It
  fires whenever the module is active and JS did not run — armed or disarmed —
  because a disarmed session still owes a JS-less participant the friendly return.
  The DOT-BI page is progressive-enhancement: challenge hidden by default (static
  CSS), `dot_bi.js` reveals it and sets a "JS ran" flag; its absence at submit is
  how the server routes to `-6`. Enforced: `bot_detection_test.py` §2;
  `before.DotBiGate.before_next_page`.

- **DOT-BI answer served under an OPAQUE id; graded server-side; never leaks.**
  The upstream repo encodes the answer only in the filename stem, so a subset of
  15 variants is vendored under opaque ids (`_static/global/img/dot_bi/dotbi_NN.gif`,
  ~37 MB, GIFs unaltered) and the id→answer map lives in `core/dot_bi.py`, server-side,
  never under `_static/` and never sent to the client. *Format choice:* kept the
  original GIFs, NOT re-encoded — lossy compression of the random-noise texture
  can destroy the concealment and human-solvability could not be verified here,
  so per the spec we keep GIFs and ship fewer. MIT LICENSE + ATTRIBUTION retained
  beside the variants. Enforced: `bot_detection_test.py` §5 (answer/number/filename
  absent from the page; opaque id is the media reference).

- **Bucket B is record-only and recorded EVERYWHERE, including the lab.** The
  results-stage "Completed" checkbox honeypot (decoy label / truthful field name
  `honeypot_results_failed`) and the welcome/quiz behaviour capture
  (`telemetry_welcome`/`telemetry_quiz`, one shared `telemetry_capture.js`
  re-authored from the Mission Possible tracker approach) never eject and keep
  recording even when the off-switch is on. *The results checkbox lives ON the
  terminal `Results` page as a LIVE-DATA field, not a form-submit field (Julian,
  2026-09-08).* `Results` is terminal — its no-JS completion link is a real `<a>`
  (heavily pinned, render_check leg AF), and a form submit there would send the
  participant to oTree's `OutOfRangeNotification` with no way back to Prolific
  (verified in the oTree source). So the checkbox pushes its state over the
  **live socket** — the SAME channel as the tab-monitor `live_method`
  (`outro.results_live_method` delegates to it) — with NO extra screen and the
  terminal page fully intact. THE DEFAULT IS THE TRIP: reaching `Results` records
  `10`, and only a socket-pushed TICK records `0` (compliant); a no-JS human
  stays at the default `10`, which is fine for a record-only end-stage honeypot
  since a no-JS bot is already stopped at the DOT-BI gate. Init stays `0` so a
  NON-completer who never reached `Results` reads `0` ("complied OR never
  reached", disambiguated by `exit_code`). An earlier build used a standalone
  `CompletionCheck` page before `Results`; it was removed because it added a
  screen and Julian wanted the checkbox on `Results` with the link untouched. The
  derived AI-likelihood flags are computed EX-POST in
  `scripts/format_session_data.py` (thresholds 75 ms / 50 chars, re-tunable in
  one place), which then blanks the raw JSON in the analysis-ready export.
  Enforced: `bot_detection_test.py` §4/§6 (incl. a direct `results_live_method`
  record-logic check), `bot_render_check.py` (checkbox visible + link intact on
  Results), `scripts/tests/telemetry_derivation_test.py`.

- **The prolific profile now ships the gates armed, so every prolific-completing
  walker must pass them.** The DOT-BI answer is computed the server's way in ONE
  shared test helper (`scripts/tests/bot_walker.py`, `dot_bi` loaded by path, the
  participant code as the variant seed) and the welcome decoy is passed by leaving
  its checkbox untouched. A real bot has neither the repo module nor the
  participant seed, so the test's ability to solve the gate is a property of the
  harness, not a leak. `frozen_config_test`'s `STRIPPED` list gained the new keys.

---

## Passive focus trace ported alongside the tab monitor, as a separate observer — 2026-08-18

> **Superseded in part 2026-12-07 (the screen recorder):** `focus_trace.js`
> and the two hidden inputs are gone; the same two columns are derived on the
> server from the screen recorder's stream of the task page, by the same rules
> (blur + hidden pair once, the in-page click guard, an interval open at
> submit counted, navigation not a departure). It still measures only and
> never touches the tab-monitor counters.

Ported the passive focus/multitasking trace from `exp_pilots` (which forked from
this template) as NET-NEW per-page MEASUREMENT, added ALONGSIDE the existing tab
monitor and never on top of it. The template already logs a rich tab-monitor
event log and DISQUALIFIES on long departures; what it lacked is a passive,
per-page record of how much time the page spent unfocused/hidden and how many
times the participant left — as measurement, not enforcement.

**What it is.** A new browser file `_static/global/js/focus_trace.js` and two
per-round `main.Player` columns, gated by a new telemetry flag. Both columns are
`blank=True`, filled by hidden inputs on the task page's own form (the
`client_ms` mechanism, never a side request), and read with `field_maybe_none`.

**Naming (proposed for Julian to confirm).** The bare `exp_pilots` names collide
here — `focus_loss_count` reads as a sibling of the template's
`tab_monitor_focus_loss_count`, which means a *different* thing — so the trace
takes its own non-colliding `focus_trace_` family:
* flag: **`telemetry_focus_trace`** (telemetry family; ON in the prolific
  profile, OFF in lab, like `telemetry_passive_capture` / `_device_capture`);
* columns: **`focus_trace_departures`** (was `focus_loss_count`) and
  **`focus_trace_unfocused_ms`** (was `focus_unfocused_ms`);
* hidden-input ids match the column names; the JS is its own static file.

**The separate-observer guarantee (the load-bearing part).** `tab_monitor.js` /
`tab_monitor.py` are UNCHANGED. `focus_trace.js` adds only its own DOM listeners
(`blur`, `focus`, `visibilitychange`, `mousedown`), keeps only its own state,
and NEVER calls `preventDefault`, NEVER calls `liveSend`, NEVER reads or writes
any tab-monitor variable, and NEVER disqualifies. DOM listeners are additive, so
two independent listeners on the same event cannot interfere. It is a NO-OP on
any page without its hidden inputs, and the whole body is wrapped so
instrumentation can never break a page. This is deliberately the same design
`exp_pilots` used, and for the same reason: the cost of entangling measurement
with the disqualification path is a participant wrongly ejected (or wrongly not).

**Verified against the exp_pilots CLAIMS, not the docs.** A real-Chromium check
drives synthetic `blur`/`visibilitychange`/`mousedown` at the actual JS and
confirms: one departure counts once however the browser reports it (blur +
visibilitychange dedupe via the open-interval guard); a blur within 300 ms of a
mousedown is ignored; the unfocused ms include an interval still open at submit;
a clean page posts 0 / 0.0. And that the trace ARRIVES in `main.Player`
end-to-end, independent of the tab monitor (positive trace, zero violations).

**Rejected — storing in the participant JSON bucket to dodge the schema change.**
It would have kept the upgrade path hot-deployable, but it breaks parity with
the sibling `client_ms` telemetry (a real `main.Player` column) and with
`exp_pilots` (per-round `main.Player` fields), and the per-round export wants
real columns. So the trace is two real columns, and the schema-change cost is
accepted and documented (below).

**Enforced:** `scripts/tests/focus_trace_test.py` (wiring both ways, arrival,
no-JS safety, independence from the tab monitor incl. a source-level check that
`focus_trace.js` names no tab-monitor symbol, and the exp_pilots claims in a real
browser); `scripts/tests/http_flow_test.py` and `frozen_config_test.py` extended
for the two new fields; `docs/CODEBOOK.md` ("Passive focus trace").

**Schema-change consequence (the same rule as `round_payoff`).** This appends
two `main.Player` columns, and oTree's `create_all` never ALTERs an existing
table, so deploying it over a database that predates the columns 500s on every
page that loads the model — it needs `otree resetdb`, exactly like every prior
added column (docs/CODEBOOK.md deploy note). The template has no live data, so this is
free here; a STUDY already running must add the trace at a reset boundary, never
hot over live sessions (the CLAUDE.md rule on schema changes). The local
predeploy fixture (`_ai/live_data/`, gitignored) was regenerated on the current
schema so `predeploy_check.sh` upgrade mode returns to its documented 8/9
baseline (only the deliberate REPLACE_* completion-code check fails).

---

## The tab monitor is named the tab monitor everywhere in the code and data — the "AI-safety" name survives only in the participant's agreement — 2026-08-17

Decided by Julian. The integrity module that watches whether the study tab
loses focus was called the "AI-safety" monitor in much of the code and docs —
the class `AISafetyAgree`, the script `ai_safety_monitor.js`, the js_vars key
`AI_SAFETY_CONFIG`, the `sessionStorage.aiSafetyAgreed` handshake, the stage
value `ai_safety_agreed`, and a scatter of comments and prose. **That name
overclaims: the mechanism detects a tab losing focus, not AI use.** So the
mechanism is now named the *tab monitor* wherever the code or docs NAME or
DOCUMENT it: `AISafetyAgree` → `TabMonitorAgree`, `ai_safety_monitor.js` →
`tab_monitor.js` (snake_case, matching `quiz.js`/`global.js`), the config and
handshake identifiers → `TAB_MONITOR_CONFIG` / `tabMonitorAgreed`, and the stage
value → `tab_monitor_agreed`.

**What deliberately did NOT change: the participant-facing copy.** The agreement
page still asks the participant not to switch to other tabs "(including AI
assistants)" and still frames the promise as an AI-safety agreement — because
that is the agreement the participant is actually making about how they take
part, not a description of the mechanism. The mechanism naming and the study
framing are two different things, and only the first overclaimed.

**The stage value was changed even though stage values are frozen** (`core/common.py`
STAGE_* block). The freeze protects LIVE studies whose exports are keyed on the
old spelling; this template has no data, a running study carries its own copy of
the code, and pushing a template change over a live session is forbidden
elsewhere. The export key is documentation too, and `ai_safety_agreed`
overclaimed in the data exactly as the prose did. The freeze rule still stands
for every other value; this is the one documented exception, recorded at the
definition so it does not read as an accident.

**Rejected:** renaming the participant copy too (that is the study framing, not a
description of the mechanism — the same line drawn for `tab_monitor_disqualified`
on 2026-08-12, see below); keeping the stage value frozen (it documents the same
overclaim in the export). **Enforced:** nothing at boot — held by this entry, the
frozen-values note in `core/common.py`, the CODEBOOK stage table, and the test suites
(`dashboard_test`, `task_page_test`, `tab_monitor_detail_test`, `full_journey_test`,
`gated_flow_test`) which reference the class and stamp and go red on a half-done
rename.

---

## The tab monitor is monitored-by-default after the agreement page — and the claim preceded the behaviour — 2026-08-13

Whole-app review B1, decided by Julian. **First, the record correction this
entry exists to hold: from 2026-08-12 to 2026-08-13 four places (this file's
armed-before-the-quiz entry, README's Prolific flow diagram, the
`TabMonitorAgree` docstring, `intro/__init__.py`'s closing comment) stated that
the instructions and the quiz were monitored, and they were not.** The
agreement page had moved but no monitor wiring existed in `intro` — no
live_method, no js_vars, no script — so the very check the move was made to
protect stayed unwatched, with nothing anywhere to say so (the enforcement
test pinned page ORDER, not coverage). The gap was found by asking where one
concept — "a monitored page" — had two implementations, and it is recorded
here because a claim that quietly becomes true later is exactly the kind of
thing a future auditor must be able to date.

**What closed it — an INVERSION, not page-by-page opt-in** (Julian's rule):
everything after `before.TabMonitorAgree` is monitored BY DEFAULT
(`participant_tab_monitor.MonitoredPage`, generalising TaskPage's J2 reasoning), and a
page can only be unmonitored by asking (`monitored = False`, one switch that
disarms all the wiring together — never `js_vars = None`, which 500s at
render because oTree calls js_vars unconditionally). The four pieces travel
as one: live_method and js_vars from the base class; script and stylesheet
through `css_bundle.html` (self-gating on `session.config.tab_monitor` and on
the page's own js_vars), so there is no per-template include left to forget —
a per-template include is how the gap happened. The client lost its
threshold-defaults fallback (a second copy of SESSION_CONFIG_DEFAULTS kept in
sync by a comment) and its `/outro/` path check (a second spelling of "which
pages are monitored"): the server's js_vars are now the one authority.
`intro.intro_page_visible` gates on the new `common.removed_from_study` belt
(one membership list for every removal mechanism, used by main too), so a
mid-quiz disqualification's reload lands on the ending.

**THE PHASE ASYMMETRY — same monitor, same counting, different consequence
(Julian): intro + main EJECT at the threshold; the outro RECORDS ONLY and
never ejects.** By the outro the task is over and the data already collected,
so disqualifying somebody who has completed the whole study — for tabbing
away while typing bank details, or to fetch their Prolific tab — would cost a
real participant for no benefit. Outro violations land in their OWN column
(`tab_monitor_focus_loss_count_outro`), so a completed-with-violations participant is
distinguishable from a nearly-ejected one (`tab_monitor_focus_loss_count` keeps meaning
"how close to disqualification"); the dedup set is shared so no event counts
twice. The client is told its phase (`ejects: false`) and shows no overlay
and no warning modal in the outro — the modal's threat would be a lie there.
The asymmetry is stated, with its why, at every site that could read as
inconsistent: `common._apply_focus_loss`, `core/participant_tab_monitor.py`, the top of
`outro/__init__.py`, settings' integrity block, README (section + diagram),
CODEBOOK ("Tab-monitor violation counts"), docs/conventions.md.
**Rejected:** page-by-page opt-in (the model that produced the gap — a
checklist cannot make forgetting impossible); ejecting in the outro
(cost-without-benefit above, plus a mechanical trap: `Ended` sits FIRST in
outro's sequence, so a mid-outro ejection has no ending page ahead of it to
land on); and a client-side warning without counting or counting with the
old threatening modal in the outro (each a new collapsed distinction).
**Enforced:** `participant_tab_monitor.assert_monitored_page_sequence` runs at IMPORT at
the bottom of `intro`, `main` and `outro` and refuses to BOOT over a page
that is neither monitored nor explicitly opted out — you can only get an
unmonitored page by asking for one. `scripts/tests/task_page_test.py` (reworked)
pins the bindings by identity, the quiz page's served monitor config
end-to-end, the record-only outro (violations past the threshold disqualify
nobody and stay in their own column), the Results dispatcher (one live
channel, both message types), and the checker refusing a dodger.

---

## The tab monitor is armed before the instructions and quiz, not after — 2026-08-12

> **CORRECTED 2026-08-13 — see the monitored-by-default entry above.** This
> entry implied the move made the instructions and quiz monitored. It did
> not: only the AGREEMENT moved; no monitor wiring existed in `intro`, so the
> quiz stayed unwatched for a day while four documents said otherwise. The
> enforcement below pinned page ORDER, never coverage — which is how the gap
> survived its own test. Coverage is now real, and enforced at boot.

The agreement page moved from the end of `intro` to `before`: armed after the
quiz, the very check that gates entry was unmonitored — a participant could
consult an AI assistant during it, which is exactly what the page warns
against.
**Enforced:** the page lives in `before.TabMonitorAgree`; a comment in
`intro/__init__.py` forbids moving it back; `scripts/tests/gated_flow_test.py` asserts
the agreement is not after the quiz.
