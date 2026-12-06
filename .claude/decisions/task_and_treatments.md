# Decisions: Task and treatments

Read when you swap or edit the task in `main`, the task pages, or treatment assignment.
Part of the template's decision log; how to read and write an entry is in
[`README.md`](README.md). Newest first.

Cross-reference: "the monitored-by-default entry above" in the `TaskPage` entry is
in [`screening_and_integrity.md`](screening_and_integrity.md).

---

## The slider is placed by touch on a phone — 2026-12-06

Ported from the Experts study (commit f910904, 2026-12-04), only the part this
template needs. Experts found two faults on a real iPhone (iOS 18.7, Safari):

1. **iOS Safari moves a native range only by dragging its thumb**; a tap on the
   line does nothing. With the thumb hidden until the first answer (the
   no-starting-value design, `.is-unset`), an iPhone user had nothing to tap
   and nothing visible to grab: a sending slider was never placed. **The
   template has the same control** (`slider_elicit.js` + `.is-unset` hiding the
   thumb), so it has the same fault on iOS. Not reproducible here (no iOS, and
   Playwright's Linux WebKit was not installed); taken from the Experts device
   finding, whose control is the same native range with the same hidden thumb.
2. **The line was 25px wide at 390px** in Experts (word ends and the value in
   one row). **Not this template's case:** `.slider-elicit` gives the line its
   own full-width row; measured 286px at 390px. Experts' phone layout CSS was
   therefore not ported.

Measured here in Chromium with touch emulation (`slider_touch_browser_check.py`
against the unchanged script): a tap already set the value (Chromium, unlike
iOS, handles taps natively), sideways drags worked, but **an up/down swipe that
started on the line set the value to where the finger landed** (25 became 85).

**Port:** `slider_elicit.js` `touchSlider` places the value from the finger on
touch screens: a tap sets the value under the finger, a sideways drag moves it
and the page does not scroll, a mostly vertical swipe scrolls and sets nothing
(direction decided on the first move). While a finger is on the line and 500 ms
after, the browser's own range events are ignored. The value goes through the
same path as a mouse move, with **no synthetic `input` event** (an untrusted
event reads as script activity to detectors). Mouse and keyboard are unchanged;
with no JavaScript the native control is unchanged. The finger-to-value mapping
assumes the 30px thumb in base.css (`THUMB_PX`); change both together.

**Enforced:** `scripts/tests/slider_touch_browser_check.py` (Chromium, touch
emulation: tap, vertical swipe, sideways drag, the stored value, a desktop
click; red on the swipe without the port). **Not enforced:** the iOS tap, which
needs real iOS or WebKit (see Experts `tests/setup_webkit.sh` for a rootless
WebKit install).

---

## The server-side round clock: every game round is timed by default, the server holds the clock — 2026-12-03

Ported from the Experts study's round clock (Julian, 2026-12-03: "a game round
there is timed with a maximum by default and the warning that you already
opened this round built in, and make the warning disappear after 5 seconds").
Generic: `core/page_clock.TimedPage`, a page base; `main.GameStart` uses it.

- **Timed by default.** `round_time_limit_s` (120) in `SESSION_CONFIG_DEFAULTS`,
  read through `common.cfg`; **0 = untimed** (no countdown, no script, no hidden
  field, nothing stored). A page with another limit sets its own
  `time_limit_key`.
- **The clock starts only once the page is on screen** (`page_clock.js`
  `whenShown`: window load, fonts ready, the card laid out, the tab visible, two
  painted frames). Then the browser sends `{type: 'page_clock', ev: 'start'}`
  over the live socket and the server stamps it on arrival, once (first wins).
  Serving stamps nothing. Until then the bar shows the full time.
- **A reload continues the clock.** Each GET is counted (`TimedPage.get`, GET
  only, so a form-error re-render is not a reload). The server hands the time
  used to the page (js_vars) and renders the time left into the top bar, and a
  fixed note says "You already opened this round. The clock kept running."
  (+ " The time ran out while the page was closed."). It closes itself after
  `round_clock_note_s` (5 s; 0 = only OK) and has an OK button.
- **Blocking the start message cannot buy time**: a reload with no start takes
  the FIRST serve as the start (`src` served), on the second serve only.
- **Server enforcement.** A serve after start + limit closes the round as a
  time-out on the server; the page locks the answer, shows the note and submits
  itself when the note closes. At submit (`page_clock.finish`), a round the
  server closed, or a submit more than `GRACE_S` (5 s) after the limit, is a
  time-out with `server_timeout` 1 and **the slider is stored empty (pays 0)**,
  since anything posted came after the time. An on-page time-out (0:00, the page
  submits itself with `round_clock_timed_out=1`) keeps the value placed in time;
  that flag is believed only near the limit.
- **Stale tabs.** oTree routes live messages by page class name, so round 1's
  GameStart tab reaches round 2's row; messages carry `page_index` and one from
  another index is ignored (logged).
- **Wiring.** `TimedPage.__init_subclass__` WRAPS live_method and js_vars: the
  clock's message type is answered there, every other message DELEGATED to the
  inherited monitor handler, and the monitor's js_vars SPREAD under the clock's
  (the four-pieces rule, core/participant_tab_monitor.py).
- **Look.** The round top bar (`_static/global/html/round_topbar.html`, base.css
  "round top bar"): round left, "Time left", a slim bar and m:ss right, amber in
  the last 10 s, the Experts look (Julian: "a very elegant look"). It replaces
  the progress strip on the task page so the round is said once; the payoff
  page keeps the strip. No "what happens if time runs out" line on the round,
  on purpose (Julian).
- **Data.** Three new `main.Player` columns, `round_clock_json`,
  `round_clock_reloads`, `round_clock_timed_out` (new columns, not the spares:
  the template has no live data to protect). CODEBOOK, "The server-side round
  clock".
- **Left out:** Experts' draft restore (re-applying unsubmitted picks after a
  reload). It is task-specific (each task has its own unsubmitted state); for
  the shipped slider a reload simply starts the slider blank again.

**Rejected:** oTree's built-in `timeout_seconds`. It also survives a reload, but
it starts when the page is SERVED, so a slow load or a background tab eats the
participant's time unseen, it has no "you already opened this" note, and its
auto-submit posts default values for every field. **Rejected:** the clock in
the browser only (the Experts original): a reload restarted it.

**Known gaps.** No JavaScript, or a blocked start message and no reload: the
round is untimed for that person (nothing ever started). A frozen session
created before the keys becomes timed at the shipped 120 s after a deploy.

**Enforced:** `scripts/tests/round_clock_test.py` (in-process HTTP + the live
socket: no start at serve, first wins, reload continues and counts, server
time-out on reopen stores empty, the first-serve fallback, late submit closed,
on-page time-out keeps the value, early claim not believed, stale tab ignored,
monitor still delegated, untimed and frozen configs, no-JS submit);
`scripts/tests/round_clock_browser_test.py` (real prodserver + Chromium: no
start while base.css is held or the tab hidden, the note on a reload, fixed, no
card movement, gone after 5 s, OK; time ran out while closed: note, self-submit,
time-out stored; on-page time-out amber then self-submit; top bar at 1280 and
390, no horizontal scroll, the timer does not move); `task_page_test.py` (the
wrapped bindings delegate to the shared monitor implementations);
`render_check.py` U (the top bar on the task page, the strip on payoff).

---

## The placeholder task is now a single-slider payoff elicitation, and the slider is a reusable component — 2026-08-18

Replaced the placeholder payoff-matrix stub (`main.GameStart` drew
`round_payoff = random.randint(1, 100)` in `before_next_page`) with a real
worked elicitation: **one slider by which the participant picks their own
payoff**, which becomes `round_payoff` and is what they are paid. It is the
reference example a future study copies, so it demonstrates the elicitation
conventions rather than inventing a throwaway game.

**What ships.** A reusable slider control — `_static/global/css/slider.css`
(`.slider-elicit`) + `_static/global/js/slider_elicit.js` — lifted from
`exp_pilots`' bet slider but STRIPPED of its two-step gating and clamped/blocked
half: one clean slider that picks a value. It sits inside a new shared framed
container, **`.elicitation`** (base.css), the box EVERY elicitation drops into —
distinct from `.panel` (quiet grey, secondary information) because it frames an
ACTIVE input region. A `.popover-anchor` "?" hint sits beside it. Specimens for
both the box and the slider are in `_static/global/html/template.html`.
`main.Player.slider_payoff_points` (int, `blank`, `0..100`) is the picked value;
`GameStart.before_next_page` copies it into `round_payoff`, and the last task
page still calls `finish_task_block` (payoff_vector + `task_done`) unchanged.

**Two behaviours lifted deliberately, and why they are not accidents.**
* **No starting value / no pre-positioned thumb.** The range carries no `value`
  attribute; the thumb is hidden until moved, and the JS strips the field's name
  on an untouched submit so it posts EMPTY. A pre-positioned thumb biases the
  answer toward wherever it sits — an untouched control that shows a number is a
  belief nobody stated. This is the whole reason there is no default; do not add
  one back.
* **No-JS safe.** With scripts blocked the thumb stays visible and the range is
  an ordinary usable control; the field is `blank=True` / `field_maybe_none`, so
  an empty submit stores 0 for the round and never 500s.

**Rejected:** porting the full two-step bet (a stable-or-growing choice gating a
bet clamped to half the scale) — far more mechanism than a placeholder needs,
and it teaches the wrong default to the next author. Kept the page NAMES
(`GameStart` / `payoff`) rather than renaming, to hold the test blast radius
down (the names live in `main_contract`, `predeploy_check`, and ~8 suites).

**Enforced:** `scripts/tests/slider_payoff_test.py` proves the chosen value
reaches `participant.payoff` (a high slider is paid that, not just show-up),
`task_done` is stamped, and an empty no-JS submit is safe;
`scripts/tests/payoff_ledger_test.py` / `full_journey_test.py` walk the slider
via `main_contract`; `render_check.py` measures the task page at three
viewports; `focus_trace_test.py`'s positive control asserts the slider renders.
The convention is written up in `.claude/skills/writing-task/SKILL.md`
("Elicitations — the shipped slider is the reference").

---

## Treatment randomisation moved from session creation to arrival, balanced on arrival — 2026-08-18

Treatment was dealt to EVERY participant in `before.creating_session` with
`itertools.cycle` — balanced by construction, but it spent a cell on anyone who
then declined consent or was screened out by the device gate. It now assigns a
cell only when a participant reaches the first instructions page
(`intro.instructing.get`), the latest safe point (instructions may themselves be
treatment-specific). Once the deck is no longer dealt at once `cycle` cannot hold
balance, so each arrival COUNTS the cells already taken in this session, takes the
LEAST-FILLED, and breaks ties AT RANDOM (a deterministic tie-break makes the next
cell guessable from the running order). Balance holds at every intermediate
moment, not merely once a session is full.

Assignments are PERMANENT: we balance who ARRIVED, not who finished. An abandoned
cell is never released or re-dealt, and a page refresh returns the cell already
held (idempotent). **Rejected / deferred (Julian):** balancing COMPLETERS
(releasing an abandoned cell so it can be re-dealt) is a real statistical choice a
multi-cell study may want; it is deliberately not done here and can be revisited
in `before/treatment_assignment.py`.

Count-and-assign is RACE-SAFE per session: two simultaneous arrivals would
otherwise both read the same least-filled cell and skew the balance. It runs under
a database row lock on the session row (`SELECT ... FOR UPDATE`), held to the
request's commit, so a second arrival blocks until the first has committed its
cell. The mechanism is a PLACEHOLDER a study swaps its real treatments into, but
the balance-on-arrival algorithm is real, not a stub.
**Enforced:** `before/treatment_assignment.py`;
`scripts/tests/treatment_assignment_test.py` (balanced arrivals, seeded-imbalance
compensation, and a declined / screened-out participant taking no cell).

---

## Task pages inherit their wiring from `TaskPage` — the template's one use of page inheritance — 2026-08-13

> **SUPERSEDED IN PART, same day — see the monitored-by-default entry above.**
> The J2 reasoning held and GENERALISED: the monitor wiring moved up into
> `participant_tab_monitor.MonitoredPage`, which every page after the agreement screen now
> subclasses, so page inheritance is no longer "used nowhere else" — it is the
> rule for three of the four apps, for exactly the reason this entry gives.
> TaskPage survives as the task-specific layer (round gating + progress vars)
> on top of that base. The monitor contract itself is still untouched.

Review item J2, approved with Julian's reasoning (recorded at the class, which
is where the next reader meets the indirection): a task page that is SILENTLY
NOT ARMED for the tab monitor is worse than the cost of a base class —
forgetting the wiring produces no error, only monitoring that never fires,
discovered from the data. `main.TaskPage` carries `is_displayed` /
`live_method` / `js_vars` / the base template vars; `GameStart` and `payoff`
subclass it; the two repeated template blocks became includes
(`task_progress_strip.html`, `tabmonitor_assets.html`). THE MONITOR CONTRACT
IS UNTOUCHED — same bindings, names and thresholds; only who types them
changed. Two gotchas live in the docstring: oTree resolves page attributes at
IMPORT, so unbinding needs an explicit override, never an omission; and
subclass, never copy, or the drift returns. Page inheritance is used nowhere
else in the template, deliberately.
**Rejected:** staying explicit-per-page with a checklist — the checklist
cannot make forgetting impossible, and the failure it guards is silent.
**Enforced:** `scripts/tests/task_page_test.py` — structurally (an empty-bodied
subclass is fully armed; identity of the bindings, not lookalikes) and
end-to-end (the served page carries the monitor config; the inherited
live_method counts a violation), plus the unbind-by-override gotcha proven in
both directions.
