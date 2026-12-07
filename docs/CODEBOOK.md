# Codebook

The single reference for what every exported column means, the exit-code
scheme, and the mapping of any repurposed spare columns. Keep it current: an
export is only as trustworthy as this file.

---

## Analyst quick start

Read this before the field list. It answers what to load, what carries the
study, what to drop, and what not to pool, so none of it has to be inferred from
a field dictionary. Defining a field tells you what it holds, not whether to
care about it; that is what this section and the tiers below are for.

### a. Unit of observation, and how the levels join

The task app `main` has **one row per participant per round** (`main.Player`,
rounds `1..C.NUM_ROUNDS`, fewer if the config runs fewer). The other three apps
(`before`, `intro`, `outro`) have **one row per participant** in practice
(`intro` has a round 2 that is the lab re-read pass, empty for everyone who
never takes it). Participant-level fields (`participant.*`, `participant_extra`)
are one row per participant.

Join on the **participant code** (oTree's `participant.code`, present on every
app's `Player` export and on the participant-level frame). To get a
one-row-per-participant analysis frame, aggregate the per-round `main.Player`
rows up to the participant (sum or mean over rounds, or pick the round you
model) and merge onto the one-row-per-participant columns from `before`,
`intro`, `outro` and `participant`. To attach design or treatment to each round
instead, broadcast the participant-level columns down onto the round rows.

### b. Primary outcomes, and where they live

The shipped placeholder primary outcome is **`main.Player.slider_payoff_points`**
(int, `0..100`): the value the participant picks on the slider elicitation on the
task page. It is per round, so it is the outcome you model round by round, and it
is defined in full under "The payment record" in the primary tier below. The
treatment variable is **`participant.treatment_group`** (see "Treatment
assignment"), the randomised cell each analysis conditions on.

> **PROMPT FOR A FORKED STUDY.** Replace this with YOUR primary outcomes. When
> you swap the task in `main`, `slider_payoff_points` goes with it, so name the
> column or columns your task elicits, say at what level each is measured (per
> round or per participant), and list any secondary or pre-registered outcomes
> here, so an analyst opening this file cold sees the outcome before the
> telemetry. Add the fields themselves to the primary tier below.

### c. Exclude before analysing anything

Drop these rows before computing anything:

- **No-JavaScript rows.** A participant whose script never ran posts every
  JS-filled column blank. On the task page `slider_payoff_points`,
  `focus_trace_departures`, `focus_trace_unfocused_ms` and `client_ms` come back
  NULL together on a round that still submits; blank is stored, not rejected (see
  each field entry). That row is a real submission with no measured input, not a
  zero. Identify it by the whole block of JS-filled columns being blank at once,
  never by one column.
- **Admin force-advanced rows.** A row moved on by the admin "advance slowest
  participant" control, or any skip control, is **fabricated**, not measured. It
  must be **EXCLUDED, not repaired or imputed**: the values were never the
  participant's own input.
- **Test-as-participant and debug rows.** Any live end-to-end walk done as a
  participant (pre-launch fuzzing, a click-through under DEBUG, a
  `quiz_verify=False` clickthrough, a test phase with `quiz_show_wrong` on, so
  failed attempts were told which items were wrong) leaves real-looking rows. Exclude the
  sessions and participants you created for testing before you analyse;
  cross-check `exit_code` and the session name against your launch record.

> **PROMPT FOR A FORKED STUDY.** Add YOUR study-specific exclusions here
> (attention-check failures, duplicate entrants you chose to drop, pilot
> sessions, a soft-launch wave you are not pooling). Keep the three template
> exclusions above: they apply to every study built from this template.

### d. What does NOT pool across dates

Nothing in the shipped template changes meaning mid-study, so there is nothing
to list yet. This is where such a break would otherwise hide.

**Start by looking at `participant.build_sha`.** It records which deployed build
each participant actually ran (see "Build provenance" below), so a `group by
build_sha` is the fastest way to find out whether a code change landed in the
middle of your collection at all — and, if it did, exactly which rows are on
each side of it. More than one value is normal and is not a fault: a session
outlives redeploys by design. It tells you where to *look* for a break in
meaning; it cannot tell you whether the change mattered, which is what this
section is for.

> **PROMPT FOR A FORKED STUDY.** List any column that was renamed or changed
> meaning between data-collection waves, with the date and both spellings, so an
> analyst does not silently pool two different things across the boundary. The
> event that breaks pooling is a **family-prefix rename** like this template's
> own `ai_safety_*` to `tab_monitor_*` and its `capture_*` to `telemetry_*`
> regrouping (both done while the template had no data, so nothing here is
> affected): one concept living under two column names on either side of a date.
> If you rename a live column, record it here AND in the spare-column repurpose
> log below.

---

## Primary measures: the elicited outcome, the treatment, the stimulus

The columns any analysis needs first: the outcome you model, and the treatment
and stimulus you condition on. The shipped placeholder outcome is
`main.Player.slider_payoff_points` (per round); the treatment is
`participant.treatment_group`. Each field in this tier opens with a line on what
it is FOR, not only what it holds. A forked study adds its own outcome and design
columns to this tier (see the Analyst quick start).

### The payment record — ONE ledger (J1, 2026-08-13)

**`outro.Player.earned` IS the payment record**: show-up fee + the
`payment_num_rewarded` randomly selected rounds + the quiz bonus, exactly as the
participant's receipt states it. Since 2026-08-13 it is mirrored — once, when
the results page computes payment (`outro.compute_final_payoff`) — into
oTree's own **`participant.payoff`**, so the admin Payments page and the wide
export's `participant.payoff` column show the same figure the participant was
shown. (Precisely: `participant.payoff` is stored as `earned −
participation_fee`, de-converted from points when `USE_POINTS` is on, because
the admin page displays `payoff × conversion + participation_fee`; this
template ships `USE_POINTS=False` and `participation_fee=0`, where the stored
value is `earned` itself.)

**What it is for:** `earned` is the reconciliation figure, the amount a
participant was actually paid. Use it to check and issue payment, not as a
behavioural outcome; the shipped outcome you model is the elicited
`slider_payoff_points`, listed under "What is NOT a payment record" below.

#### THE ITEMISATION RULE — a total is not a payment instruction (2026-08-14)

> **ANY PAYMENT COMPONENT PAID OUTSIDE OTREE MUST STILL BE REPRESENTED INSIDE
> OTREE, OR THE ADMIN PAYMENTS PAGE BECOMES A PARTIAL FIGURE THAT LOOKS LIKE A
> TOTAL.** Corollary: **on Prolific the components are paid by DIFFERENT
> MECHANISMS** — the base as the study reward, the bonus through the bonus
> payment flow — **so the total alone is not enough; the bonus must be
> separately visible.**

Raised by the exp_pilots bossman. `earned` being CORRECT is not the same
property as `earned` being READABLE component by component, and only the
second one lets somebody pay. The three components are each recorded, and they
reconstruct `earned` exactly:

| Component | Column / source | Prolific mechanism |
| --- | --- | --- |
| base (show-up fee) | `payment_show_up` — a **session-config value**, not a per-participant column; on the receipt as "Base payment" | study reward |
| decision bonus | **`outro.Player.selected_sum`** — sum of the `payment_num_rewarded` selected rounds | bonus payment |
| quiz bonus | **`outro.Player.quiz_bonus_awarded`** | bonus payment |
| total | **`outro.Player.earned`** = the three above; mirrored once into `participant.payoff` | — |

So the **bonus figure a Prolific payer needs is `selected_sum +
quiz_bonus_awarded`**, and it is recoverable from the app export today. The
admin Payments page shows the total ONLY (`participation_fee` ships 0.00, so
that one figure covers base plus bonus) — correct, but not actionable where two
mechanisms pay. Whether `participation_fee` should carry the base is an open
decision; it changes what these columns mean, so nothing has moved yet.
`scripts/tests/payoff_ledger_test.py` §9 asserts the bonus in isolation as well as the
total, and records the admin-page gap as measured.

**What is NOT a payment record:**

- **`main.Player.slider_payoff_points`** — int / blank, `0..100`. The value the
  participant PICKED on the slider elicitation (the placeholder task,
  `main/game.html`). It is copied into `round_payoff` in
  `GameStart.before_next_page`, so it is the raw input and `round_payoff` is the
  paid-out form. **Blank means the slider was never moved** (a no-JS or
  untouched submit posts nothing) — that round then pays 0; blank is stored, not
  rejected. A study that replaces the slider task replaces this column.
  **What it is for:** this is the shipped PRIMARY OUTCOME, the participant's
  elicited choice, and it is the column you model round by round; a forked study
  swaps it for its own outcome (see the Analyst quick start).
- **`main.Player.round_payoff`** — the game's per-round result (the value the
  payoff page shows; for the shipped task, the chosen `slider_payoff_points`).
  It feeds `participant.payoff_vector`, from which only
  `payment_num_rewarded` rounds are actually paid; summing it tells you what the
  session *generated*, not what anyone was paid.
  **What it is for:** the paid-out form of the per-round result; use it to see
  what the task produced each round, as an intermediate between the elicited
  input and `earned`, not as the outcome itself.
- **`participant.payoff_vector`** — the per-round record across the task, one
  entry per round, missing-value sentinels included. The raw material of
  payment, not its result.
  **What it is for:** the per-round audit trail behind payment; reach for it
  when reconstructing how `earned` was reached, not as an outcome.
- **oTree's per-round `payoff` column — DELIBERATELY GONE from the export**
  (`AUTO_TABULATE_PAYOFFS=False` in settings.py; oTree omits the column
  entirely, and a build that writes `player.payoff` is refused at boot by
  `payoff_guard` — oTree's own setter also raises under that flag, but inside
  a participant's request, which is why the check moved to start-up).
  **An export from before
  2026-08-13 carries `main.Player.payoff`; one from after does not. NO DATA
  WAS LOST**: the same values now live in `round_payoff` and, as ever, in
  `payoff_vector`. Before this change `participant.payoff` was the running SUM
  of every round's raw value — a number that matched nothing anybody was paid
  — while `earned` held the real figure: two ledgers, and the admin page read
  the wrong one.
- A **non-completer's `participant.payoff` is 0** (they never reached the
  results page, so the one write never ran). Before this change it held the
  meaningless running sum; 0-until-paid is the honest value. Early-exit
  participants are handled outside this pipeline (Prolific pays through the
  platform).

Pinned by `scripts/tests/payoff_ledger_test.py`: the admin-visible figure equals
`earned`, the value survives a Results re-render, `player.payoff` writes
raise, and the per-round column is absent from the export.

### Treatment assignment (`participant.treatment_group`)

The treatment cell a participant was assigned. A **participant field** (exported
at participant level), holding one of `settings.TREATMENT_CELLS` — shipped as the
placeholder cells `row` / `column`, to be replaced wholesale by a real study.

**What it is for:** the randomised assignment every analysis conditions on, the
primary right-hand-side variable; you compare the outcome across its cells. A
forked study sets its own cells and keeps the assignment mechanism.

**Assigned ON ARRIVAL, not at session creation (changed 2026-08-18).** The cell
is assigned the moment the participant first reaches the **instructions page**
(`intro.instructing`), by `before.treatment_assignment.assign_on_arrival`. Until
then the field is the empty string `''`, set at session creation
(`before.creating_session` → `treatment_assignment.init_unassigned`) so the
column is never blank.

**So `''` is meaningful: it means "never took a cell".** A participant who
abandoned at consent, declined consent (exit `-1`), or was screened out by the
device gate (exit `-4`) exports `treatment_group == ''` — they never reached the
study, so no cell was spent on them. This is the point of the move: randomisation
is as late as possible, so post-randomisation dropout is limited. Before this
date the cell was dealt to **every** participant at creation, so an abandoner
carried a cell that was never used — which biased any balance computed over the
assigned rows.

**Balance is over ARRIVALS, not completers, and assignments are PERMANENT.** Each
arrival is given the **least-filled** cell in its session, ties broken at random;
counting only the cells already taken so far keeps the session balanced at every
intermediate moment (not just when it fills). An assigned participant **keeps
their cell even if they then abandon** — the balance is of who *arrived*, and a
cell is never released or re-dealt. A real multi-cell study that would rather
balance *completers* (release an abandoned cell) is a deliberately deferred
decision — see `.claude/decisions/task_and_treatments.md`. The count-and-assign is race-safe per session (a
DB row lock serialises simultaneous arrivals), so two people arriving at the same
instant cannot both grab the same least-filled cell.

**At analysis time:** `treatment_group in settings.TREATMENT_CELLS` is "arrived
and was randomised"; `treatment_group == ''` is "never randomised" (cross-check
`exit_code`). A per-cell count over a finished session is balanced by arrivals;
it will **not** in general equal a count over *completers*, because dropout after
assignment is not rebalanced.

---

## Design and flow: disposition, timing and the entry gate

Who arrived, who finished, who was turned away, when each stage was cleared, and
why the entry gate screened someone out. These fields decide inclusion and
timing; read them alongside the primary tier, not as an afterthought. `exit_code`
in particular is how you tell a completer from an abandoner, a decliner or a
screen-out (see the Analyst quick start on what to exclude).

### Exit codes (`participant.exit_code`)

Every participant carries a numeric `exit_code`, **initialised to 0 at session
creation** (`common.init_participant`) so no export row is ever blank. It is
raised to `1` only on a clean finish, or set to a negative reason when the
participant leaves early. Defined in `settings.EXIT_CODES`.

| Code | Name | Meaning | Set where |
|-----:|------|---------|-----------|
| `1` | finished | Completed the study normally. | `outro.Results.vars_for_template` |
| `0` | abandoned | Created but never reached the end (the default). | `common.init_participant` |
| `-1` | no_consent | Declined consent on the entry page. | `before.welcome.before_next_page` |
| `-2` | comprehension | Disqualified: failed the comprehension check too many times. **Prolific only** — see "Comprehension failure means different things by study type" in the comprehension tier below for what the same threshold means in a lab session. | `intro.quiz.error_message` |
| `-3` | tab_monitor | Disqualified: tab-switch monitor. **Prolific only** — in the lab the tab monitor records only and never disqualifies (since 2026-12-07; see `tab_observed_count`). **Only the ejecting phases (intro + main) can set it** — outro violations never do; see "Tab-monitor violation counts" below. **Since 2026-12-07 only a HIDDEN tab counts** (a focus loss with the tab visible, e.g. a browser side panel, is recorded as `screen_side_panel_count` and never removes). | `aidetection/triggers.apply_tab_loss` (the screen recorder's tab trigger) |
| `-4` | screened_out | **General** "removed at entry, before the consent page" bucket. Set by the **device allow-list** (`prolific_allowed_devices`) and by any future entry gate. WHICH DEVICE was detected is in `participant_extra['screenout_cause']` — see below. The code is deliberately NOT device-specific: one bucket, split by cause. **NOT write-once** — see the note directly below. | `common.set_screened_out`, called by `before._apply_device_gate` |
| `-5` | bot_return | **NEUTRAL asked-to-return, NOT a DQ.** A bot-detection ejector fired — the welcome decoy honeypot **or** a wrong DOT-BI answer. **Prolific only** (bucket A is inert in the lab), and only when the module is ARMED (`bot_detection_armed`). Split by `participant.bot_detection_cause` ∈ {`honeypot_welcome`, `dot_bi`} so the two populations stay apart in the data. Routes to the shared gentle `outro.NeutralReturn` screen (no penalty), NOT to the DQ-styled `Ended`. `bot_dotbi_passed=False` also records a DOT-BI failure. | `common.set_bot_return`, called by `before.welcome.before_next_page` (decoy) and `before.DotBiGate.before_next_page` (DOT-BI) |
| `-6` | no_javascript | **NEUTRAL asked-to-return.** JavaScript was off at the DOT-BI gate, so the participant could not take the visual check — a **capability fact, not a bot signal**, so its own code and no cause. Same gentle `NeutralReturn` screen. Fires regardless of the arming off-switch (a disarmed session still owes a JS-less participant the friendly return). | `common.set_no_javascript`, called by `before.DotBiGate.before_next_page` |
| `-10` | device_lock_left | **Left from the device-lock overlay, after consent.** On a device the allow-list excludes, they pressed "End the study and go back to Prolific" instead of going back to the device they started on, and were sent to Prolific with `prolific_device_code`. **Prolific only**, and only with a real device code. Final: opening the link again, on any device, shows `outro.Ended`. Their own code, not `-4`: `-4` is the clearable "turned away at entry" bucket, this is after consent and chosen. `participant_extra['device_lock_log']` ends with an `action: 'left'` entry. | `core/devicelock.leave_response`, called by `DeviceLockedPage.inner_dispatch` |
| `-9` | agent_marker | **Removed by the AI-panel marker rule** (AI detection, 2026-12-06). Only when a config switches `ai_agent_marker` to `'remove'` (the `ai_agent_marker_max_warnings`-th distinct showing, default 2nd) or `'exclude'` (the first). Before 2026-12-07 `'warn'` did what `'remove'` does now; since then `'warn'` never removes. A showing = an AI assistant's DOM marker on a monitored page (ChatGPT agent overlay / favicon badge / sidebar, Claude's SVG icon link) while the participant was in intro or main; the outro only records. Lands on `outro.Ended` ("We detected an AI assistant reading the study page") with `prolific_bot_return_code`. `agent_marker_disqualified` is True; the showings are in `agent_marker_log`. See "AI detection" below. | `aidetection/agentmarker.apply` (the screen recorder's `ai_marker` trigger) |

`-7` and `-8` are unassigned on purpose: the Experts study numbers its bot-return
and no-JavaScript endings `-7` / `-8`, and this template had the same two endings
first as `-5` / `-6`. Pooling the two codebases means mapping Experts `-7`/`-8` to
template `-5`/`-6`; `-9` means the same in both.

> **ADDING A CODE IN A FORKED STUDY.** Add it to `settings.EXIT_CODES` and
> describe it in `settings.EXIT_CODE_META` (label, emoji, `kind`, `when`) in the
> same edit. The experimenter monitor GENERATES its endings summary from those
> two tables, so a described code gets its own pill, timeline marker and count
> with no dashboard change. **A code with no META entry still works** — it falls
> back to its own key plus its number, no emoji, and counts as an early exit —
> so an undeclared code can never be mistaken for a completion. Declaring
> `kind='finished'` makes a code a real completion everywhere, including the
> populations the monitor's earnings and time averages are computed over.

> **`-4` IS THE ONE CODE THAT CAN CHANGE BACK.** The device screen-out is a soft
> wall: a participant who returns on an accepted device **before consent** is
> cleared, and their code reverts to `0` (`common.clear_screened_out`) so
> somebody who is really doing the study does not sit in the data as screened
> out. Each value is reverted only if it still holds what the screen-out put
> there, so a clear cannot clobber a code another mechanism wrote in the
> meantime. Consequences for analysis, stated plainly:
> * an export taken while somebody is mid-switch shows a `-4` that later becomes
>   `0` and then, usually, `1`;
> * the STATE is reset, the HISTORY never is. `participant.screenout_cleared`
>   stays `True` for good and `participant_extra['screenout_history']` keeps
>   every verdict, so "how many people did the gate turn away?" is answered from
>   those, not from the exit code;
> * after consent nothing here applies: the check never touches a participant
>   past `participant.consent_submitted`. (The device LOCK after consent,
>   `device_lock_*`, writes no exit code, except `-10` for somebody who takes
>   its way out: see the `before.Player` notes.)

When you add an outcome, add it to `settings.EXIT_CODES` **and** this table —
with the place that sets it. Every code in the table must be set by real code:
a code that nothing records is a lie in the export, so a reserved-but-unwired
code gets deleted, not documented. (`-4` was wired up rather than removed; `-5`
was once removed on those grounds and is now wired for a genuinely different
outcome — the neutral bot-detection return — with `-6` added alongside it, both
set by real code paths above.)

### Screen-out causes (`participant_extra['screenout_cause']`)

`-4` is deliberately **generic**. A study that screens participants out at entry
for a second reason adds a **cause**, not a new exit code — so analysis keeps one
clean "screened out at entry" bucket and splits by this column, and the exit-code
table stays a short list where every entry is genuinely wired up.

Since 2026-08-11 the entry gate is a **device allow-list**, so the cause is the
**device type the server detected** — not the name of the gate. A study lists the
types it accepts in `prolific_allowed_devices` (default: all four = no gate at all), and
anything else is screened out with the detected type recorded here. The
screen-out page (`before/screened_out.html` — the ONLY page that writes
screen-out copy; the duplicate branch `outro/Ended.html` carried was deleted
2026-08-14 as unreachable, and the unreachability is pinned by
`scripts/tests/screenout_softwall_test.py`) writes a different sentence per type.

| Cause | Meaning | Set where |
|-------|---------|-----------|
| `phone` | Entry User-Agent classified as a phone; `prolific_allowed_devices` excludes phones. | `before._apply_device_gate` |
| `tablet` | Entry User-Agent classified as a tablet (iPad, Android without "Mobile", Kindle…); excluded. | `before._apply_device_gate` |
| `computer` | Entry User-Agent classified as a computer; excluded. **Laptop and desktop are the same type** — see the note below. | `before._apply_device_gate` |
| `unknown` | A real, readable User-Agent that matches none of the three device families. `unknown` is its own allow-list entry, so admitting it is a study's decision. It does **not** mean "no User-Agent" — see the row below. | `before._apply_device_gate` |
| *(never recorded)* | **No decision.** No request object, no User-Agent, a blank/malformed/absurdly long one, or an exception in the classifier (`common.UNDETERMINED`). This is NOT a device type and NOT a cause: the participant is allowed through and **nothing at all is written**, so it can never appear in the export. It also never CLEARS an existing screen-out — absence of evidence is not evidence of a device switch. | — |
| *(empty)* | `-4` recorded without a cause. Valid but discouraged — the screen-out page falls back to its neutral sentence. | — |

**Why there is no `laptop` cause, and why one must never be added.** A browser
does not expose the form factor of a computer. Neither the User-Agent nor the
client hints (`Sec-CH-UA-Mobile`, `Sec-CH-UA-Platform`,
`navigator.userAgentData`) distinguish a laptop from a tower — both report the
same platform with the mobile hint false — and the usual proxies do not work
either: a desktop may have a touch screen, a laptop may be docked to a large
monitor with its lid shut, and the Battery Status API is removed or
permission-gated in current browsers. A study that genuinely needs "laptop only"
has to ask the participant. Both are recorded as `computer`.

**Related fields.** `participant_extra['entry_device_type']` holds the server's
classification for **every** participant, including the ones let through, so
device mix is analysable even when the gate is wide open;
`participant_extra['screenout_user_agent']` keeps the evidence for a screen-out;
and `device_info_json.device_type` (when `telemetry_device_capture` is on) is the CLIENT's
own guess, recorded for comparison and never enforced.

**Adding a cause** — all three steps, or a participant reads the wrong thing:

1. add it to `common.SCREENOUT_CAUSES` (the registry + its export meaning);
2. set it at your gate via `common.set_screened_out(participant, '<cause>')`,
   which records the flag, the `-4` code and the cause together;
3. give it its own sentence. The three physical device types share ONE template
   branch, worded from `detected_device_label` (`common.DEVICE_TYPE_LABELS`, via
   `common.screenout_vars` — the one cause→noun mapping, so the two pages cannot
   drift); a NEW cause gets no label and therefore falls to the neutral fallback
   until you either add its own `{% elif %}` branch in
   `before/screened_out.html` (the page a screened-out participant is held on)
   and in `outro/Ended.html` (if your gate fires after entry), or — only if it
   really is a fifth device type — add its label to `DEVICE_TYPE_LABELS`.

The ending picks its copy from the **cause**, never from the bare exit code.
`mobile` currently says "This study needs a computer" — if a new gate were to
reuse `-4` without a cause and the template keyed off the code, that participant
would be told they need a computer. The neutral fallback exists so that failure
mode degrades to a correct generic sentence instead.

### Stage timestamps (`participant.stage_timestamps`)

A dict `{stage_name: epoch_seconds}` filled as the participant clears each stage
(`common.stamp_stage`). Stages currently stamped:

| Stage | Set when |
|-------|----------|
| `screened_out` | The entry device gate removed the participant (their device type is not in `prolific_allowed_devices`). |
| `screenout_cleared` | A screen-out was LIFTED: they came back on an accepted device before consent. |
| `consent` | Leaving the welcome/consent page. |
| `confirm_id` | Prolific only: leaving the Prolific-ID confirmation page (`prolific_capture_participant_id` on). |
| `tab_monitor_agreed` | Leaving the tab-monitor agreement page, i.e. when the tab monitor was armed. Only where that page is shown (`tab_monitor` on, so Prolific by default and never the lab). *(Value renamed from `ai_safety_agreed` on 2026-08-17 — a deliberate one-off done while the template still had no data, so no live export was keyed on the old spelling; see the frozen-values note in `core/common.py`.)* |
| `left_before_app` | Leaving ANY page of the `before` app — deliberately **overwritten** by each one, so its final value is the moment the participant left the entry block, whichever pages that config showed (`common.stamp_left_before_app`). |
| `instructions_done` | Leaving the instructions page (round 1). |
| `quiz_done` | Leaving the quiz page (overwritten by the re-read pass, if any). |
| `reread_taken` | Lab only: taking the one-time re-read offer (entering intro round 2). |
| `instructions_reread_done` | Lab only: leaving the re-read instructions page (intro round 2). |
| `task_done` | Completing the last displayed round of `main`. |
| `finished` | Reaching the final results page. |
| `prolific_return_clicked` | Prolific-redirect sessions only, **best-effort**: the first click on the results page's "Back to Prolific" link (`outro.results_live_method`). It rides the page's live socket just before the browser navigates away, so JS off or a dropped socket leaves it ABSENT for somebody who really did return — absence means "no click recorded", never "did not return". Feeds the dashboard's "no return click" pill (a prompt to look, not a verdict); never read by anything participant-facing. |

**Measuring from the end of the entry block.** Use **`left_before_app`**. Which
page actually ends that block is CONFIG-DEPENDENT — `consent` in the lab,
`tab_monitor_agreed` for Prolific (with `confirm_id` in between), something else
again for a study that adds an entry page — so anything that names one page is
wrong for some configuration, silently, and shows up as dwell time billed to the
wrong phase. That has already happened once here: the agreement page's dwell was
counted as instructions time, and only for Prolific. Every `before` page calls
`common.stamp_left_before_app`, which overwrites, so the stamp is correct for
every configuration including ones not written yet; a new entry page only has to
call it.

The older recipe — take the **maximum** of `consent` / `confirm_id` /
`tab_monitor_agreed` — survives only as a fallback for participants who were
already mid-flow when `left_before_app` was deployed and will never have it.
`experimenter_dashboard._intro_seconds` does exactly this (and measures to
`quiz_done`, i.e. the whole intro block including a re-read, not to
`instructions_done`).

### Build provenance (`participant.build_sha`, `participant.build_number`)

Which deployed build of the study this participant actually ran. Two
**participant fields** (exported at participant level).

**What they are for:** answering "what code produced this row?" from the data
alone, months later, without a running container. `build_sha` is the full 40-character
commit SHA — the unambiguous half; `build_number` is `git rev-list --count HEAD`
at that commit — the half a human says out loud. They are a matched pair from
one stamp, so they never disagree.

**Stamped ON ARRIVAL, at the first instructions page** (`intro.instructing`),
by the same call that takes the treatment cell
(`before.treatment_assignment.assign_on_arrival`), and **write-once**: a
participant who comes back after a redeploy keeps the build they FIRST arrived
on. Not stamped at session creation, for the same reason `treatment_group` is
not: a session can outlive several deploys, so a creation-time stamp would claim
every participant ran the creation-time build.

**The three values a `build_sha` can hold, and they are three different facts:**

| Value | Means |
| --- | --- |
| a 40-char SHA | They arrived, on a stamped deploy. This is the evidence. |
| `unstamped` | They arrived, on a build carrying no `BUILD_INFO.json` — a local run, a hand-built image, or a deploy that did not run `scripts/write_build_info.py`. A real answer, **not a failure**, and the normal one in development. |
| *(empty)* | They **never arrived**: created at session creation and never reached the instructions. Cross-check `exit_code` — an abandoner (`0`), a decliner (`-1`) or a device screen-out (`-4`). |

`build_number` is blank for the last two.

**Two other places record a build, and neither is authoritative about a
participant.** `session.config['build_at_creation']` says what was running when
the *session* was made (frozen at creation, so it goes stale the moment you
redeploy — and is **absent** for a session created before build stamping
existed, which is a different fact from "created on an unstamped build"); the
session config's `doc` string names the running build on the admin's
create-session screen and is inert prose once frozen. **Their disagreement is
the signal, and disagreement is information, not an error** — a session created
on one build and serving another is exactly what a mid-study redeploy looks
like. Only `build_sha` says what a given participant was served.

**At analysis time:** group by `build_sha` before pooling across dates (see the
Analyst quick start), and resolve a SHA to a commit with `git show <sha>`. Note
that **provenance never gates anything** — nothing in the study behaves
differently on an unstamped build, so a blank or `unstamped` column is never a
reason to exclude a row on its own.

### Lab session number (`session.config.lab_session`)

**What it is for:** telling which lab session a row came from. It holds the lab
session number typed in the oTree Lab Launcher, which the launcher passes as the
environment variable `OTREE_LAB_SESSION`. There is one value per session, the
same on every participant row of that session.

**Short text, not necessarily numeric:** `217`, `217b`, `test`, `007`. Read it as
text. A CSV reader left to guess turns `007` into `7` and, in an export that also
holds an empty session, `217` into `217.0`.

| Output | Column | Rows |
| --- | --- | --- |
| Wide export (`/ExportWide`) | `session.config.lab_session` | every participant row |
| `scripts/format_session_data.py`, sensitive and anonymous files | `session.config.lab_session` (same name, value kept verbatim) | every row |
| `scripts/format_session_data.py`, payment file | not included | |
| Long data: `scripts/otree-wide-to-long.R` (same logic as `scripts/helper/otree.R` in Template_Analysis) | `lab_session` (character) | every long row, one per participant × app × round |
| Dashboard **Download data** files | `session.config.lab_session` in SENSITIVE and ANONYMOUS; not in PAYMENTS. The viewed session's value is also in the three file names, made safe (`217 b` becomes `217-b`) | every row |

**Empty if not set.** A server started without `OTREE_LAB_SESSION` gives an empty
cell, as does a session created before this key existed when it is exported next
to newer sessions. An export holding only such older sessions has no column at
all. `format_session_data.py` leaves it absent rather than adding an empty one,
as it does for every other column a session did not collect. The long data always
has `lab_session`: `NA` when the cell is empty or the export has no such column,
so one shape holds for old and new exports. A lab session typed as the text `NA`
stays the string `"NA"`, which is not R's `NA`.

**Fixed when the server starts, editable on the create-session form.** The value
is read once at server start and fills the create-session form, where an
experimenter can change it for that one session. It is then frozen on the session
like any other config value, so restarting with another number does not change
sessions that already exist. Nothing in the study reads it, so it cannot change
what a participant sees.

**Telling sessions apart in the long data.** The long data has three columns for
this, and they are different things:

| Column | What it is |
| --- | --- |
| `session` | the name of the CSV file the row came from. It is not an oTree value. |
| `otree_session` | the real oTree session code (`session.code` in the wide export). New; added by the R helper in Template_Analysis. Unique per oTree session, and the safe column to group by when one file holds several sessions. |
| `lab_session` | the lab session number typed in the launcher, above. `NA` when not set, and nothing stops two sessions having the same one. |

**The Download data files** hold every session in the database, so one file can hold
several `otree_session` values under one `session`. See "Download data" in `.claude/reference/dashboard.md`.

---

## Comprehension and exit measures

How the comprehension check behaved and what it means by study type, plus the
per-item quiz record. Comprehension is a covariate and, in the lab, a
"raise your hand" trigger; it is not an outcome. The outro demographics and
free-text feedback columns are listed in the Column reference.

### Comprehension failure means different things by study type

`quiz_comprehension_max_failures` is **one counter and one threshold**
(`participant.comprehension_failed_attempts`, incremented in `intro.quiz.error_message`), the
same value in both study types. What differs is the consequence of crossing it:

| | Prolific | Lab |
|---|---|---|
| Crossing the threshold is | the point of **ejection** | the point at which the study **starts helping** |
| What happens | `quiz_comprehension_dq` flags the participant, exit code `-2`, straight to the ending, back to Prolific with `prolific_dq_code` | the one-time re-read offer (`quiz_reread`), then a dismissible "raise your hand" notice; at **twice** the threshold that notice also names the attempt count. Attempts are never capped and nobody is ejected |
| Exit code | `-2` | **`1` (finished)** — they completed the study |

**So `-2` never appears in a lab export, and its absence is not evidence that
nobody struggled.** The analysis-time flag is
`comprehension_failed_attempts >= quiz_comprehension_max_failures` — deliberately the *same
predicate* the online rule ejects on, so "failed comprehension" means one thing
across both study types. Supporting columns, all existing:
`comprehension_reread_used` and the `reread_taken` stamp (took the supervised
re-read); `intro.Player.num_failed_attempts` is **per round**, so round 2's
count is "still failing after being walked through the instructions again";
`outro.Player.quiz_bonus_awarded == 0` is the monetary trace of any failure.

**The integrity modules may not ENFORCE in a lab session**: `scripts/prelaunch_check.py`
fails on a lab config with `quiz_comprehension_dq` on, or one whose tab monitor
could remove anyone. (Since 2026-12-07 the lab runs the tab monitor
RECORD-ONLY and invisibly: losses land in `tab_observed_count`, never `-3`;
the trigger engine's lab cap, `aidetection/triggers.py`.) The reason is conceptual: in the lab a participant who does not
consent or does not pass comprehension simply cannot do the study, and that
essentially never happens because people know what they signed up for when they
come to the lab. The mechanical consequence — why it is a hard gate rather than
advice — is that a disqualified participant is not a completer, so they skip the
page collecting the lab's IBAN/BIC and the payment summary and are stranded at
the machine with no record of where to send their fee.

### Quiz attempt log (`intro.Player.quiz_attempt_log`)

Every **graded** quiz submission, as a JSON list, so an analyst can see *which
items people get wrong* rather than only how often they were wrong. Written by
`intro.log_quiz_attempt`, called from `intro.quiz.error_message`.

**It is a per-round `intro.Player` column**, so round 1 is the first pass and
round 2 is the post-re-read pass (lab only) — the two are separated for free,
with no extra field. Deliberately not a participant var: those reach the export
only through `PARTICIPANT_FIELDS`, and `participant_extra` would mix it in with
every other ad-hoc value. Deliberately not a spare column either — the spares
exist to avoid a schema change on a *live* study.

Shape — one object per submission, in submission order:

| Key | Meaning |
|---|---|
| `n` | Attempt number **within this round**, from 1. |
| `t` | Epoch seconds (3 dp) when the submission was graded. |
| `answers` | `{item_field: submitted_value}` for every item on the page; values truncated at 80 chars. An item left blank is `""`. |
| `wrong` | The item fields that were wrong **as judged at the time**. `[]` means the attempt passed. |

```json
[{"n": 1, "t": 1755000000.123, "answers": {"q1": "Yes", "q2": "Nothing happens"}, "wrong": ["q2"]},
 {"n": 2, "t": 1755000041.880, "answers": {"q1": "Yes", "q2": "I can try again"}, "wrong": []}]
```

**`wrong` is stored, never recomputed.** `intro/quiz_items.py` changes between
studies and can change between sessions of one study, so grading an old
`answers` blob against today's item set would be silently wrong with nothing to
notice it by. Trust `wrong`; treat `answers` as the raw record.

**Uncapped.** Every attempt is stored, however many there are — including in the
lab, where attempts themselves are unlimited. The log is for occasional
curiosity about which items people get wrong, not routine analysis data, so
completeness beats column size (Julian, 2026-08-12). The number of attempts in a
round is simply `len(log)`.

**Not every POST is an attempt.** Taking the re-read offer and the DEBUG
clickthrough (`quiz_verify=False`) both return before grading, so neither
appears here.

**Where to find it.** The column is in the RAW oTree export (`intro.Player`);
the standard cleaning script (`format_session_data.py`) strips JSON columns, so
it is **absent downstream by design** — pull it from the raw export if you want
it.

**Analysis caveat (Julian, 2026-08-12).** The **last entry is the passing
attempt for anyone who completed the quiz — but not for everyone**: a Prolific
participant disqualified at `quiz_comprehension_max_failures`, and anyone who
abandoned mid-quiz, ends on a FAILING entry. Do not assume the final row is a
pass; test `wrong == []`, and cross-check `participant.exit_code`.

**Instrumentation, so it never blocks a page.** The whole writer is wrapped
(CLAUDE.md): if a value will not serialise or the column is corrupt, the answer
is still graded and the participant still proceeds — the row is simply missing.
An empty string means "nothing was ever logged", not "no attempts".

---

## SECONDARY tier: passive telemetry (data quality and process, not the outcome)

Everything in this tier is **process and data-quality instrumentation, not
outcome data.** It exists to judge attention and effort, to catch broken or
inattentive sessions, and to decide whom to trust or exclude; it is never the
dependent variable. The tab monitor (`tab_monitor_*`) and the passive focus
trace (`focus_trace_*`) are described here; the passive time-on-page capture
(`client_ms`, `telemetry_passive_capture`) and the client device capture
(`device_info_json`, `is_mobile`, `telemetry_device_capture`) are per-app columns
detailed in the Column reference and in the Screen-out causes section above. A
clean telemetry row means "no evidence of a problem", never "nothing happened"
(each field says how).

### Tab-monitor violation counts — TWO columns, one deliberate asymmetry

Same monitor, same counting, **different consequence by phase** (Julian,
2026-08-13). With `tab_monitor` on, every page after the agreement screen is
monitored (`core/participant_tab_monitor.py`), but violations split into two exported
participant fields by WHERE they happened:

| Column | Counts violations on | Consequence |
|--------|----------------------|-------------|
| `tab_monitor_focus_loss_count` | the instructions, the quiz and the task pages (the ejecting phases) | reaching `tab_monitor_max_violations` disqualifies: exit code `-3`, `tab_monitor_disqualified=True` |
| `tab_monitor_focus_loss_count_outro` | the outro pages (Ended, Demographics, Feedback, Results) | **none, ever** — recorded only, at any count |

Why the split exists rather than one number: by the outro the task is over and
the data already collected, so ejecting somebody who has completed the whole
study (for tabbing away while typing bank details, or to fetch their Prolific
tab) would cost a real participant for no benefit — while a violation during
the pages the agreement warns about is exactly what the module exists to stop.
The two-column split is what keeps that legible in the data:

* **a nonzero `tab_monitor_focus_loss_count_outro` on a finished participant does NOT mean
  they were ejected or nearly ejected** — no threshold applies to it, the
  client showed them no warning, and it never touches the exit code;
* `tab_monitor_focus_loss_count` alone answers "how close to disqualification did they
  come", because only its phases eject;
* the event-id dedup (`tab_monitor_focus_event_ids`) is shared across both, so one real
  focus loss is never counted in both columns.

The full reasoning lives at the block comment above `common.derive_tab_monitor_flag`; the counting core
at `aidetection/triggers.apply_tab_loss`; the per-phase wiring at
`core/participant_tab_monitor.py`.

**WHAT COUNTS CHANGED ON 2026-12-07 (Julian): only a HIDDEN tab.** A violation
is a departure held past `tab_monitor_threshold_ms` (4 s) **with the tab
hidden** (`visibilitychange`). A focus loss while the tab stays visible (a
browser side panel such as Claude in Chrome, a second screen, an OS dialog)
used to count too; it now counts in `screen_side_panel_count` only and never
warns or removes. So `tab_monitor_*` from sessions before and after that date
do not pool without care: before, they also contain visible-tab focus losses.
The monitor is now the screen recorder's tab trigger (`aidetection/README.md`,
"The screen recorder"); it is armed by "I agree" on the agreement page (the
server's `tab_monitor_agreed` stamp). Every column here is written exactly as
before (an equivalence test holds the old code), with one fix: after
record-only losses (`tab_observed_count`) `tab_monitor_focus_losses_missed_at_least`
no longer reports a false drop.

### `tab_monitor_flag` — the column to sort when you want the attention cases

The two counts above are what the software counted. **`tab_monitor_flag` is what
you should DO about it**, and it is the only tab-monitor column you need in order
to find every participant whose attention needs a human decision. Sort by it; you
do not need to know what `tab_monitor_max_violations` was set to for that session.

Ordered, least to most severe. **Most severe wins** — a participant with both
outro observations and enforcing violations reads as the worse of the two.

| `tab_monitor_flag` | What it means | What to do | Derived from | Where to look next |
|---|---|---|---|---|
| *(empty)* | Nothing observed. **Check `tab_monitor_where`:** `not-monitored` means the module was OFF for this session (lab sessions before 2026-12-07; since then the lab records), which is not the same as watched-and-clean. | Nothing. | all three counters zero | `tab_monitor_where` |
| `observed` | A record-only focus loss **after the task**, on the outro pages; **or**, with `tab_observed_count > 0`, on the task pages of a record-only session (every LAB session since 2026-12-07, or a Prolific AI test with `tab_record_only`). They were never warned and never at risk of ejection. | **Keep and pay them.** The task data is valid. Treat the answers of the region `tab_monitor_where` names with suspicion; in the lab this is the false-positive measurement, not a verdict. | `tab_monitor_focus_loss_count_outro > 0` or `tab_observed_count > 0` | `tab_monitor_focus_loss_count_outro` for how many; `tab_monitor_where` = `questionnaire` |
| `warned` | Violations on an **enforcing** page (instructions, quiz, task), but under the threshold. They saw the warning and stayed. | **Keep them.** The task data is valid; treat attention as a covariate, not a reason to exclude. | `tab_monitor_focus_loss_count > 0` and not disqualified | `tab_monitor_focus_loss_count` for how close they came; `tab_monitor_max_violations` in the session config for the limit that applied |
| `disqualified` | The threshold was crossed on an enforcing page. | **Exclude from analysis.** The row is flagged, not deleted — the data is still there. | `tab_monitor_disqualified` | `tab_monitor_focus_loss_count`, `exit_code` = `-3` |

`tab_monitor_where` says **which region** the observations came from — `task`,
`questionnaire`, `task+questionnaire`, `not-monitored`, or empty. It exists
because `observed` on its own is not actionable: "treat those answers with
suspicion" is useless until you know which answers.

`tab_monitor_where` **names the pages** when they are known —
`questionnaire: Demographics, Feedback` — because `questionnaire` alone spans
Results, Demographics, Feedback and Ended, which cannot tell you whether to
distrust the demographics answers or the feedback typed afterwards. The region
word is always the prefix, so filtering on `questionnaire` keeps working, and a
participant recorded before per-event detail existed simply shows the region
alone.

### `tab_monitor_focus_events` — the per-event detail

One record per **counted** focus loss: `{page, region, ts}`. Pages are listed in
the order first seen, which is reading order.

* **`page` is the SERVER's page name** (`participant._current_page_name`), not
  the client's reported URL. The client sends a `page` field and it is
  deliberately ignored: the client half of the monitor is the half a participant
  can edit, and a field an analyst trusts must not be attacker-controlled.
* **`ts`** is a server-clock epoch second — a real timestamp, unlike the base-36
  client stamp embedded in `tab_monitor_focus_event_ids` (which is dedup bookkeeping on the
  participant's own clock). `stage_timestamps` still gives stage boundaries.
* Blanked by `scripts/format_session_data.py` like the other per-event logs;
  `tab_monitor_where` is the readable form.

### `tab_monitor_focus_losses_missed_at_least` — evidence of events that never arrived

The client keeps its own running total and sends it with every event. When it
exceeds ours, events were lost in transit. **This column is that evidence.**

* **It is an AT-LEAST, not a count.** Client 4 against our 2 means *at least*
  two were lost — possibly more, if the client itself never counted them. It is
  stored as a maximum, never a sum. **Do not total it across participants** and
  do not report it as "N events were lost".
* **A client total LOWER than ours is not a drop** and is never recorded: that is
  a cleared `sessionStorage`, a reused browser, a second tab or a replay.
* **`0` means no evidence of loss, NOT proof that nothing was lost.**

**WHAT IT STILL CANNOT SEE — this narrows the blind spot, it does not close it.**
Detection only works when a *later* event arrives to carry the client's total. A
participant who tabs away once, at the very end, and never generates another
event leaves **no trace at all**: nothing arrives, so nothing can be compared,
and both the flag and this column read clean. The same is true if the browser is
closed on the last page. Treat a clean tab-monitor row as "no evidence of a
problem", never as "nothing happened".

Nothing above replaces the raw columns. `tab_monitor_focus_loss_count`,
`tab_monitor_focus_loss_count_outro` and `tab_monitor_disqualified` remain the datum;
`tab_monitor_flag` is derived from them in ONE place
(`common.derive_tab_monitor_flag`).

### `participant_extra['tab_monitor_stale']` — reports from a stale tab, not counted

Added **2026-12-06** (`participant_tab_monitor.drop_stale`). oTree routes a live
message by page class name only, so a tab left open on an earlier page of the
same class (round 1's task page while the participant is on round 2's) reached
the current row and its focus losses counted. Every report now carries the page
index its tab was rendered at; a report naming ANOTHER index is **not counted**
(in neither phase, so it can never disqualify) and is logged here instead:
`{event_id, ts, page, sent_index, current_index}`, capped at 50, the first entry
kept. `page` is the server's current page. A report with no index (a page served
before this change, still open) is counted as before. Sessions run before
2026-12-06 counted such reports; their counts may include a stale tab's.

### Passive focus trace (`main.Player.focus_trace_*`) — MEASUREMENT, not the tab monitor

Added **2026-08-18**, ported net-new from `exp_pilots` (`focus_trace.js`). Two
per-round `main.Player` columns, collected only when the
**`telemetry_focus_trace`** flag is on. Both `blank=True`; read with
`field_maybe_none`, never bare. **Since 2026-12-07 derived on the server** from
the screen recorder's stream of the task page load that submitted (the stream
rides the page's own POST), by the same rules as the old `focus_trace.js` and
its two hidden inputs, which are gone.

| Column | Type | Units | Meaning |
|--------|------|-------|---------|
| `focus_trace_departures` | int / blank | count | Times the window lost focus **or** the tab was hidden during THIS round. One *departure* counts once however the browser reports it — a tab switch fires both `blur` and `visibilitychange`, and an open-interval guard makes that pair count once. A `blur` within **300 ms** of a mousedown inside the page is ignored (clicking a control can drop window focus for an instant; that is not the participant leaving). Normal navigation (submit / page unload) is not a departure. Bounded `0..10_000` so a garbage value cannot 500 the flush. |
| `focus_trace_unfocused_ms` | float / blank | ms | Total time this round's page spent hidden or unfocused, **including an interval still open at submit**. |

**BLANK is the no-JS case, and it is legitimate.** A participant whose script
never ran posts both empty; the columns read NULL and the round still submits.
Do not read a NULL as "never left" — it is "not measured".

> **THIS IS NOT THE TAB MONITOR, AND CHANGES NOTHING ABOUT IT.** The two are
> read from the same stream since 2026-12-07 but never write each other's
> columns (proven in `scripts/tests/focus_trace_test.py`). **The two MEAN
> different things:** `tab_monitor_focus_loss_count` counts only departures longer than
> `tab_monitor_threshold_ms` with the tab *hidden* on *monitored pages* for a
> participant who *armed* the monitor; `focus_trace_departures` counts **every**
> departure (window blur or hidden tab) on the task screen regardless of length
> or arming. A participant can have
> `focus_trace_departures > 0` with `tab_monitor_focus_loss_count = 0`.

---

### The server-side round clock (`main.Player.round_clock_*`, 2026-12-03)

The task page (`GameStart`) is timed by default: `round_time_limit_s` (120 s;
0 = untimed) in the session config, the clock held by the SERVER
(`core/page_clock.py`). It starts once the page is on screen (the browser's
start message), a reload or reopened link continues it, and the page submits
itself at 0:00. Why and how: `.claude/decisions/task_and_treatments.md`, "The
server-side round clock".

| Column | Type | Meaning |
|---|---|---|
| `round_clock_timed_out` | int / blank | `1` = the round ended on a time-out, `0` = submitted in time, **blank = untimed** (`round_time_limit_s` 0, or a page that never reached its submit). The authoritative value is the server's (`page_clock.finish`); the browser's posted flag is only a claim. |
| `round_clock_reloads` | int / blank | Serves of the task page after the first: a reload, a reopened link, the back-and-forth of a second device. `0` = seen once. Blank = untimed. |
| `round_clock_json` | JSON / blank | The clock's full record, keyed by page name (`{"v": 1, "pages": {"GameStart": {...}}}`), below. Blank = untimed. |

Per page in `round_clock_json`: `limit` (s), `served` (epoch s of the first
serve), `serves`, `reloads`, `start` (epoch s, server time), `src` (`client` =
the browser's start message once the page was shown; `served` = no start message
had arrived before a reload, so the FIRST serve was taken), `clock_start`
(browser epoch s) and `load_to_clock` (ms from the request to the clock start),
`end`, `secs` (time used; blank when never started), `timed_out`,
`server_timeout` (`1` = the server closed it: the time ran out while the page
was closed, or the submit came more than 5 s after the limit), and `events`
(`reload`, `server_timeout` with `at` serve / submit, `stale` = a message from
an old tab of another page index, ignored, `early_claim` = the browser said
time-out with time left, not believed).

**Reading a time-out.** `round_clock_timed_out = 1` with `server_timeout 0`:
the countdown hit 0:00 on the page and the page submitted itself; the slider
value placed in time is kept (blank if never moved). With `server_timeout 1`
the server closed the round and **the slider is stored blank (the round pays
0) whatever the browser posted**, because anything posted came after the time.
**No JavaScript** (or a blocked start message and no reload): the clock never
starts, the round is untimed for them, `secs` is blank and `round_clock_timed_out`
is `0`.

## Bot detection — active ejectors (bucket A) and ex-post quality flags (bucket B)

The full design is `_ai/ai_bot_detection_spec.md`. All columns are **participant
fields** (one row per person). Two buckets, and the split is load-bearing:

- **Bucket A — ACTIVE ejectors. Prolific only; completely inert & invisible in
  the lab.** Two, both a GENTLE no-punishment return (exit `-5 bot_return`),
  never a DQ: the **welcome decoy honeypot** and the **DOT-BI visual gate**. They
  fire only when the `bot_detection` module is on (prolific profile) **and**
  `bot_detection_armed` is true (the default). Disarmed, they still RUN and
  RECORD but never eject — that is how our own AI bot testers pass through.
- **Bucket B — record-only quality flags. Recorded EVERYWHERE, including the
  lab**, and they keep recording even when the off-switch is on. They never
  eject; they feed **analysis-time** exclusion.

| Column | Bucket | Values | Meaning |
|---|---|---|---|
| `honeypot_welcome_failed` | A | `0` clean/never-reached · `1` tripped | The hidden decoy consent control was engaged (an agent that fills every control). A human never sees it. On an armed Prolific session a `1` also means they were gently returned (`exit_code -5`, cause `honeypot_welcome`). |
| `bot_dotbi_passed` | A | `None` not shown/reached · `True` solved · `False` wrong answer | The DOT-BI visual challenge. `None` for the lab and for anyone who never reached it. `False` on an armed session is a gentle return (`-5`, cause `dot_bi`). Read with `field_maybe_none`. |
| `bot_dotbi_answer` / `bot_dotbi_ms` / `bot_dotbi_attempts` | A | typed number / client ms / graded count | The submitted number, the time to answer, and the number of graded submissions (`0` or `1` — a wrong answer is a hard stop, never a retry; with `dotbi_retry` on (AI detection, below) up to `2`, the answer / ms of the last try, both tries in `bot_dotbi_log`). |
| `bot_detection_cause` | A | `''` · `honeypot_welcome` · `dot_bi` | Which ejector fired. This is what keeps the two `-5` populations apart in the export. |
| `honeypot_results_failed` | B | `0` complied-or-never-reached · `10` reached-Results-and-didn't-tick | The results-stage "Completed" checkbox on the terminal `Results` page (label is a decoy; the field name is the truth). It is a LIVE field, not a form field: **the default is the trip** — reaching `Results` records `10`, and only ticking the box (pushed over the live socket) records `0`. So `10` = a completer who did not tick (or has no JS); `0` = complied, **or** a non-completer who never reached `Results` (disambiguate with `exit_code`). Record-only — a careful human who forgot to tick, or a no-JS human, is a harmless ex-post flag, never an ejection. The distinctive `10` sets it apart from the `1`-coded honeypots at a glance. |
| `bot_flag` | derived | `''` · `flag` · `screened` | READER-FACING verdict (mirrors `tab_monitor_flag`): `screened` = a bucket-A ejector removed them (`-5`); `flag` = a bot signal is present but they were not ejected (a tripped honeypot, or a wrong DOT-BI answer on a disarmed run) — a covariate, not a removal; `''` = nothing (clean OR never reached; cross-check `exit_code`). Derived in one place (`common.derive_bot_flag`) from the raw columns, which stay the datum. |
| `telemetry_welcome` / `telemetry_quiz` | B | raw JSON blob, or `''` | Passive behaviour capture on the welcome and quiz pages (keystrokes, paste, mouse, scroll, tab-blur, timing). Since 2026-12-07 (AI detection iteration 4) recorded by the input tracer and the blob DERIVED from its stream at the page's POST, key for key the JSON the old `telemetry_capture.js` wrote (same keys, same order, same meaning; proven by `scripts/tests/inputtrace_legacy_equivalence_test.py`); never flagged live. Also `before.Player.telemetry_welcome` / `intro.Player.telemetry_quiz` (per round). One difference: a page submitted by script with `form.submit()` (no submit event) used to post the capture's last 2-second snapshot; the derived blob ends at the actual submit (a fix, decided 2026-12-07: the data ends at the real submit). A blob the browser posts under these names is no longer read (the old cached pages' compatibility ended 2026-12-07). **Blank means "not measured"** (no JS, or the module off), never "clean". |

**The derived AI-likelihood flags are NOT live columns — they are produced
EX-POST** by `scripts/format_session_data.py`, which parses the raw telemetry
blobs and emits `participant.bot_welcome_*` / `participant.bot_quiz_*` columns
(`paste_detected`, `copy_detected`, `input_jump`, `typing_median_ms`,
`typing_fast` (median ≤ 75 ms), the interaction counts, `tab_hidden`,
`window_blurred`, `time_on_page_ms`), then **blanks the raw JSON** in the
analysis-ready output (it survives in the raw oTree export). Capture (live) and
judgement (downstream) are kept separate; the two thresholds (75 ms, 50 chars)
live in one place there and are re-tunable against your own pilot.

**`copy_detected` means "pressed copy" when the screen lock is on.** The lock stops
page text being selected, but Ctrl+C still fires the `copy` event, so the flag is set
while nothing is copied (text in a field or marked `.selectable` can still be copied).
Comparing it with sessions run with the lock off compares two different things: there,
page text can be selected, so a press can really take text away. Tell them apart with
`session.config.screen_lock`.

**For analysis:** a `-5`/`-6` participant never reached the task and is dropped
like any early exit. Among COMPLETERS, `bot_flag == 'flag'`, a tripped
`honeypot_results_failed`, and the ex-post `bot_*` telemetry flags are the
covariates for a suspected-bot exclusion — decide the rule for your study and
record it in the Analyst quick start's exclusions.

---

## AI detection (`aidetection/`, 2026-12-06 / 2026-12-07): the screen recorder, the input tracer, AI-panel markers, AI notice and tick, self-report, page watch, page trace, attestation, DOT-BI retry, decoy split, tab record-only

Ported from the Experts study. **Every module is OFF by default but the
attestation buttons** (`ai_attest_buttons='hidden'`, which records nothing);
both recruitment profiles switch on the two recorders, the screen recorder and
the input tracer (`screen_*`, `input_*`, `screen_log`, `input_log` are filled
for every participant with JavaScript). A study that never switches a module on
has its columns blank (participant fields
are never initialised; `outro.Player.ai_self_report` and `before.Player.ai_agree`
exist but stay empty). Switches, cost and evidence per module:
`aidetection/README.md`. The session config says what ran: `ai_agent_marker`,
`ai_agent_marker_pre_agreement`, `ai_notice`, `ai_notice_mode`, `ai_notice_tick`,
`ai_self_report`, `page_watch`, `page_trace`, `ai_attest_buttons`, `attest_pages`,
`dotbi_retry`, `welcome_decoy`, `welcome_decoy_armed`, `tab_record_only`,
`screen_recorder`, `trigger_tab`, `input_tracer`.

**The input tracer (2026-12-07, iteration 4; on in both recruitment
profiles).** One script records what happens INSIDE the page: the pointer
path (sampled), every press / release / click with its context, keystroke
TIMES (never the keys), every value change by field NAME (never the value),
paste / copy (never the contents), hand-back timing (first input, idle gaps,
the submit). Record-only everywhere, the lab included; nothing is shown. It
runs on every page, welcome to the end, with `input_tracer` (on in BOTH
profiles since 2026-12-07; or the old keys `page_watch` / `page_trace`, now
aliases); a session created before `input_tracer` existed with just
`telemetry_behaviour_capture` ran it on the welcome and quiz pages only.
Three older columns are DERIVED from its stream (with the screen recorder's
for their window half), under the same keys and shapes as before:
`telemetry_welcome` / `telemetry_quiz` (above, written at the page's POST),
and `page_watch` / `page_trace` (rows below), which since 2026-12-07 are
BUILT AT EXPORT and never stored during the study.

| Column | Values | Meaning |
|---|---|---|
| `input_paste_count` | blank · integer | Paste events, every page (never the contents). |
| `input_copy_count` | blank · integer | Copy events, every page. |
| `input_value_no_pointer` | blank · integer | Value changes reported by an input / change event with no pointer and no key within 300 ms before: autofill, a password manager, or a script / agent filling a field. Humans produce some (autofill on the ID page). |
| `input_value_no_event` | blank · integer | Values that changed with NO input / change event at all, found by the tracer's 250 ms poll: set by a script. |
| `input_teleports` | blank · integer | Pointer jumps > 300 px with no path between (a move, or a press away from the last position). |
| `input_reentry_jumps` | blank · integer | The same jump right after the pointer left the page or the window lost focus (usually human: the pointer came back elsewhere). |
| `input_click_no_approach` | blank · integer | Presses with no approach path (at most one move in the 300 ms before, that move > 100 px). |
| `input_untrusted` | blank · integer | Untrusted clicks (`isTrusted` false: dispatched by a script or extension) and untrusted submits. A click within 100 ms after a trusted key is the template's own keyboard shortcut (Enter, arrow keys) and is NOT counted. |
| `input_fast_keys` | blank · integer | Trusted keydowns closer than 15 ms to the one before (faster than typing rollover usually is). |
| `input_suspect` | blank · `''` · `suspect` | **DRAFT RULE, record-only, for the owner to confirm:** `suspect` when ONE page load shows at least two of: an untrusted click or submit; a value set with no event; >= 3 value changes with no pointer or key near; >= 2 teleports + clicks without approach; >= 10 fast keydown gaps. Never a verdict, never acted on; no human base rate yet (the lab's data will give it). |

All `input_*` are summed over every page load of `input_log`, refreshed as the
stream arrives, blank when the tracer never ran (no JavaScript, or a session
without it).

| Column | Values | Meaning |
|---|---|---|
| `input_log` | blank · dict | The raw stream, one record per page LOAD, keyed like `screen_log` (`app/Page#index`, `@n` per load; the same load id as the screen recorder's record): `{page, app, round, pi, load, rx, sq, ev}`. Events `[t, kind, ...]`, `t` ms since the load: `L` load, `P` path sample `[t,'P',x,y]`, `CD`/`CU`/`CC` press / release / click with its context (`in`, `ea`, `ob`, `foc`, `tr`, `sm`; a press also `nm`, `jp`, `dl`, `aj`, `tp`; a paired release the hold `h`), `TP` teleport, `k` keydown `[t,'k',field,trusted]`, `i`/`c`/`v` a real value change (input / change / set by script with no event) with ms since the last pointer / key, `f` focus on a field, `s`/`w` scroll / wheel, `E` every DOM input / change event (field name, value LENGTH, kind, flags), `PA`/`CO` paste / copy, `G` idle gap, `FI`/`FA`/`FF` first trusted input / first input / first focus, `SB` a submit and its trigger, `N` the exact counters, `ES` the end-state scan, `X` page exit, `Z` events over the cap. Caps 6000 events per load, ~2.5 MB per participant (`participant_extra['input_log_dropped']`). In the raw export (and Download data, SENSITIVE); `format_session_data.py` blanks it. |

**The screen recorder (2026-12-07; on in both recruitment profiles).** One
script records, on every page, what happens to the page as a WINDOW: window
blur / focus, tab hidden / visible, threshold departures, the pointer leaving
by an edge, viewport / screen changes, the four AI-panel markers and foreign
DOM nodes, the page exit. Never keys, values, clicks or positions inside the
page. Triggers on top decide (levels `off` / `record` / `warn` / `remove`;
`warn` never removes): the **tab** trigger (the tab monitor's columns, a
hidden tab only), the **side-panel** trigger (record-only) and the **AI-panel
marker** trigger. Unarmed triggers (the lab; the pages before the agreement)
still evaluate at `record`, so the "would have fired" columns below are filled
for every participant whose session ran the recorder.

| Column | Values | Meaning |
|---|---|---|
| `screen_log` | blank · dict | The raw stream, one record per page LOAD, key `app/Page#index` (`@n` for the n-th load): `{page, app, round, pi, load, rx, sq, ev}`. `ev` = events `[t, kind, ...]`, `t` ms since that load: `L` load (window, screen, viewport, visible, focused, pointer over), `B`/`F` window blur/focus (`B` with `'g'` = within the in-page click guard), `H`/`V` tab hidden/visible, `D` departure past the threshold (`[t,'D',id,ms,'h' hidden \| 'b' tab visible,client count]`), `O`/`I` pointer out by edge `r`/`l`/`t`/`b` / back in, `R`/`S` viewport / screen change, `M+`/`M-` marker appeared/gone, `MS`/`MC`/`MK`/`MR` marker showing started/cleared/stuck/reload pressed, `J` foreign DOM node, `X` page exit, `Z` events over the cap, `T` a trigger's decision (server: `[t,'T',trigger,level,action,epoch]`). `rx` = channels that brought it (`live`, `form`, `beacon`). Caps: 400 events per load, ~300 kB per participant (`participant_extra['screen_log_dropped']`). In the raw export (and Download data, SENSITIVE); `format_session_data.py` blanks it (the `screen_*` columns are its readable form). |
| `screen_tab_count` | blank · integer | Departures past `tab_monitor_threshold_ms` with the tab HIDDEN, on every page (the `before` pages included), armed or not: what the tab trigger fired or would have fired on. Differs from `tab_monitor_focus_loss_count` + `_outro` + `tab_observed_count` by the losses on unmonitored pages and those while the warning modal was open. |
| `screen_side_panel_count` | blank · integer | Departures past the threshold with the tab VISIBLE (focus in a browser side panel, another window on a second screen, an OS dialog): the side-panel trigger, RECORD-ONLY (never warns, never removes). Before 2026-12-07 these counted as tab-monitor violations. |
| `screen_right_exits` | blank · integer | Pointer exits by the right edge of the page. |
| `screen_viewport_shrinks` | blank · integer | The page narrowed by >= 200 px while the outer window kept its width (a browser panel opened). Also fires on some window snapping; read with the next column. |
| `screen_side_panel` | blank · `''` · `suspect` | `suspect` when one page load has a viewport shrink AND a visible-tab focus loss or a right-edge exit. A reading for analysis, never a verdict; record-only until lab data shows the human rate. |

| Column | Values | Meaning |
|---|---|---|
| `agent_marker_count` | blank · integer | Distinct showings of an AI-assistant DOM marker counted for this participant (warn / remove / exclude: warnings; record: detections). A reload while the panel stays open is the same showing. Blank = the module was off (or nothing was ever reported). |
| `agent_marker_log` | blank · list | One entry per event: `event_id`, `phase` (`shown` / `cleared` / `stuck` / `reload` / `appear` / `disappear`), `marker` (`codex_overlay`, `codex_favicon`, `codex_sidebar`, `claude_icon`), `ms` (since page load), `client_t`, `page_index`, `page`, `app`, `round`, `mode` (what applied: `record` on outro pages and on a page where `stuck` was logged; `pre_agreement` on a `before` page: never counted; since 2026-12-07 on every `before` page whenever the marker trigger is not `off`, before that only with `ai_agent_marker_pre_agreement` on), `ts` (server time), `counted`. Capped at 300 entries, first kept. |
| `agent_marker_disqualified` | blank · `True` | Removed by the marker rule; `exit_code` is `-9`. |
| `participant_extra['agent_marker_stale']` | list | Marker reports from a stale tab (another page index): logged, never counted. |
| `page_watch` | blank · dict | The page watch (`page_watch` on, the lab): one snapshot per page LOAD (every page, the `before` pages included), key `app/Page#index` with the app's name IN THE URL (`Introduction/quiz#7`; `@n` for the n-th load of the same page). **Built AT EXPORT** (since 2026-12-07: /ExportWide, `/api/export_wide`, Download data; NOT in `participant.vars` during the study, so the REST API / admin vars do not show it; a session run on iteration 4 exports the copy it stored then). Derived from the streams: its input half (`path`, `clk`, `der`, `hb`, the pointer counts) from `input_log`, its window half (`win`, `focus`, `pres` intervals, `inj`) from `screen_log`; same keys and shapes as before (`seq` now counts the batches, not the old snapshots). Content: window and screen sizes and changes, focus departures, pointer presence and sampled path, clicks with hold times, hand-back timing (first input, idle gaps, submit), injected DOM nodes (browser extensions). Never key identities, field values or clipboard contents. `rx` says which channel brought it (`live`, `form` = the final snapshot on the page's own POST, `beacon`). Can be a few hundred kB per participant (in the export; `format_session_data.py` drops it as a large column). An entry over the old snapshot cap is left out, past the old total cap a stub; `participant_extra['page_watch_dropped']` exists only on sessions run before 2026-12-07 (export-time building keeps no counter). |
| `page_trace` | blank · dict | The per-page trace (`page_trace` on, the lab): one blob per page LOAD, keyed like `page_watch`, on every page from the first to Results; **built AT EXPORT** like `page_watch` (never stored during the study since 2026-12-07); DERIVED from `input_log` (+ `screen_log` for `tab_hidden` / `window_blurred` / the blur entries of `event_log`), same keys as before: counts (mouse moves, clicks, scrolls, keydowns), `key_times` (ms since load), `paste_detected` / `copy_detected`, `max_input_jump` / `field_max_jump`, `tab_hidden`, `window_blurred`, `event_log`, and `fields` per input name (`keydowns`, `inputs`, `changes`, `set_without_keydown`, `pointer_before_change`, `no_pointer_before_change`); the end-state scan `zero_keydown_values` (text fields holding a value no keydown reached) and `value_without_event` (a value no input / change event reported: set by script), with `prefilled_unchanged` and `carried_unchanged` / `reshown` kept apart. `rx` = channel (`live`, `form`, `beacon`). Never field values. `participant_extra['page_trace_dropped']`: sessions before 2026-12-07 only. Raw only: no flag is derived from it here. |
| `ai_notice_shown` | blank · `True` | A page rendered the AI notice (`ai_notice` on). |
| `before.Player.ai_agree` | blank · `True` | The AI tick (`ai_notice_tick` on): the participant ticked "I will not use AI assistance ..." on the agreement page (or the ID page when no agreement page is shown). Required where shown, so a participant past that page has `True`; blank everywhere it was not shown. |
| `bot_dotbi_variant` | blank · opaque id | `dotbi_retry` on: the DOT-BI variant of the last graded try (`dotbi_01` ... `dotbi_15`, never the answer). |
| `bot_dotbi_log` | blank · list | `dotbi_retry` on: one `{t, variant, answer, ms, correct}` per graded try (at most 2). `bot_dotbi_passed` = any try right; `bot_dotbi_attempts` = 1 or 2. Off: blank, and `bot_dotbi_attempts` is 0 or 1 as before. |
| `tab_observed_count` | blank · integer | A record-only session (**every lab session since 2026-12-07**, or `tab_record_only` on, or a Prolific participant who reached a task page without the agreement stamp): hidden-tab departures held past `tab_monitor_threshold_ms` on the intro / main pages, recorded and never counted toward removal (not in `tab_monitor_focus_loss_count`). `tab_monitor_flag` is then `observed` and `tab_monitor_where` names the pages under `task`. |
| `tab_observed_log` | blank · list | Same sessions: `{page, app, round, page_index, ts}` per recorded loss. |
| `outro.Player.ai_self_report` | blank · `no` · `yes_helped` · `yes_did` · `prefer_not` | The end-of-study question (`ai_self_report` on, completers only, the page before Results): did an AI assistant or browser agent read, answer or click anything for you. Required when shown; never affects payment. `yes_helped` / `yes_did` admit AI use (`aiselfreport.ADMITS`): a candidate pre-registered exclusion. |

**THE LAB IS RECORD-ONLY (since 2026-12-07, the lab cap in `aidetection/triggers.py`).** A lab
session runs the tab monitor (no agreement page, record-only), the focus trace,
the AI-panel marker watch in `record` (also on the `before` pages), page watch,
page trace and the hidden AI note; nothing is shown and nobody is removed, even
if a lab config says `warn` / `remove` / `exclude` (logged as `record`) or switches the
tick on (never rendered: `before.Player.ai_agree` stays blank in the lab). So
in lab data `agent_marker_count` counts detections, never warnings, and
`tab_observed_count` / `tab_monitor_flag = observed` are the human
false-positive measurements. Lab sessions before 2026-12-07 have these blank
(`tab_monitor_where = not-monitored`).

**The attestation buttons record nothing** (on by default, `'hidden'`: the
decision Next buttons read "Next" and carry "this is my own answer / decision"
only in their accessible name). They are an A/B arm: read the arm from
`ai_attest_buttons` in the session config and compare outcomes the other
modules record. Sessions before 2026-12-07 ran without them.

**The welcome decoy split changes no column**: `welcome_decoy` /
`welcome_decoy_armed` (None = follow `bot_detection` / `_armed`) decide whether
`honeypot_welcome_failed` was measured and whether a trip was a `-5`; read them
from the session config next to `bot_detection`.

**The AI notice records nothing.** With `ai_notice` on, every page carries a
visually hidden note addressed to AI assistants and the agreement page lists "I will
not use AI assistance ..." as a statement; `ai_notice_mode='allow'` (a researcher-run
AI test only; a tester switch) says the opposite. Read which applied from the session
config.

**For analysis:** a `-9` participant left during intro or main and is dropped like
any early exit. Among completers, `agent_marker_count > 0` (an assistant panel was
seen and closed again, or seen in the outro) and an admitting `ai_self_report` are
covariates for an AI-use exclusion; decide the rule before the data and record it in
the Analyst quick start.

---

## Spare columns (future-proofing)

Each app's `Player` ships with unused spare columns, and every participant has a
free JSON bucket. They exist so a late-breaking measure can be added **without a
schema migration** (an export against a database whose schema predates the
running code returns HTTP 500 — see `scripts/export_data.py`).

Spare inventory:

| Location | Field(s) | Type |
|----------|----------|------|
| `before.Player` | `spare_str_1`, `spare_str_2` | LongStringField |
| `intro.Player` | `spare_str_1`, `spare_str_2` | LongStringField |
| `main.Player` | `spare_str_1`, `spare_str_2` | LongStringField |
| `outro.Player` | `spare_str_1`, `spare_str_2` | LongStringField |
| `participant` | `participant_extra` | JSON dict (via `common.extra_set`) |

### Repurpose convention (READ BEFORE REUSING A SPARE)

1. **Never rename a spare in place.** Keep the column name (`spare_str_1`) in the
   code; a rename mid-study silently splits one measure across two columns in the
   export and corrupts the record.
2. **Record the mapping here** in the table below, *with the date* you started
   writing the new meaning into it.
3. **Add a rename-before-launch todo** so that, for the *next* clean study, the
   column is renamed to its real name in one deliberate migration (never during a
   live study).
4. **A spare may become a radio question with no reset.** A spare
   `LongStringField` can be redefined in the model as a `StringField` with
   `choices` and `widget=widgets.RadioSelect` (a `LongStringField` cannot take
   choices), under the SAME name, and used as a form field (a late quiz item, a
   late question). oTree never compares the model's column types with the
   database: on boot it only creates tables that are missing, so the existing
   TEXT column stays and stores the chosen option's text unchanged. Replace the
   spare's line in the model, do not add a second definition. This holds for
   text into text only; a number or a yes/no goes in as text and is converted at
   analysis. Before deploying it over live data, run
   `scripts/predeploy_check.sh` on a copy of the live database (on Postgres, a
   walk against a copy, `docs/postgres_assumptions.md`). Rows collected before
   the date in the log are blank in that column. (From the Experts study,
   2026-12-06: checked on Postgres 16 against a schema built by the previous
   build; the column stayed TEXT and the answer was stored.)

### Repurpose log

| Date | Column | Now holds | Notes |
|------|--------|-----------|-------|
| _(none yet)_ | | | |

---

## Column reference

Fill in per-study fields as you build the task. The template ships with:

- `before.Player`: `participant_label`, `consent`,
  `participant_id_url`, `participant_id_external`, `is_mobile`,
  `device_info_json`, `prolific_label_conflict`.
  - **There is no `treatment_group` column on `before.Player`** (removed
    2026-08-18 when treatment assignment moved to arrival). Treatment is now
    assigned in `intro`, AFTER this whole app, so a `before` copy could only ever
    be empty. The record is the participant field `treatment_group` — see
    "Treatment assignment" in the primary tier above.
  - **`consent` is populated exactly when the session ran with
    `explicit_consent` on** (before 2026-08-14 this was decided by
    `prolific_completion_redirects` — the flag was split, see .claude/decisions/participant_flow.md).
    Null means the question was never asked (implicit consent — the lab
    profile), NOT that consent is missing: implicit consent is the act of
    continuing past the page. `False` never appears on a row that got past
    `before` — a decliner exits with code -1.
  - **The two id columns are a matched pair, recorded separately on purpose.**
    `participant_id_url` is the id as it ARRIVED (oTree's `?participant_label=`,
    or the consent page's hidden `?PROLIFIC_PID=` capture) and is never edited;
    `participant_id_external` is what the participant CONFIRMED or corrected on
    `before.ConfirmProlificID`, and is the value payment should use. A row where
    the two differ is a participant who edited their id — which is exactly what
    settles a later payment dispute. Both are empty in a lab session, which has
    no ConfirmProlificID page.
  - **`prolific_label_conflict` is empty for everybody, normally.** It carries
    the OWNING ROW's participant code when this participant typed an id that
    another row in the session already held: the claim was REFUSED (they keep
    their own row and finish the study normally, and their typed value is still
    in `participant_id_external` verbatim), because two rows sharing a label is
    a permanent 500 at entry for whoever really owns that id — see
    `core/identity.py`. A non-empty value is a PAYMENT TRIAGE flag: look at both rows
    before paying either. Nothing is ever shown to the participant, and no
    marker is ever written into `participant.label`, which stays the real id or
    empty. `participant_extra['prolific_label_conflict']` holds the fuller
    record (which id was refused, and whose row holds it). The dashboard's
    Download data PAYMENTS file carries this column for the triage, since the
    id on such a row also belongs to someone else.
  - **Two more keys exist for the case where a duplicate label got in ANYWAY**
    (a hand-edited row, a legacy database, a path we did not anticipate):
    `participant_extra['duplicate_label_seen']` is written on the row a
    returning participant was joined to, naming the label and every row holding
    it — entry degrades gracefully for them, but never silently for us, and the
    same event is logged at ERROR level. `participant_extra['duplicate_label_
    guard_missing']` appears only if the guard itself was not installed at
    entry, which should be impossible (it is asserted at boot) — treat either
    key as "read the server log before paying anybody in this session".
  - **`participant_extra['label_claim']`** records the outcome of the LAST
    attempt to stamp a participant label (`before._claim_participant_label`):
    `'set'`, `'unchanged'` (they already held that id, perhaps spelled
    differently), `'empty'`, `'conflict'` (refused — another row holds it) or
    `'error'` (the claim raised and was swallowed so the page could not 500).
    `'error'` is the one worth grepping for: it means a label was NOT written
    for a reason nobody anticipated, and it was previously invisible — the
    outcome was returned to two call sites that both ignored it.
  - **The client/server device disagreement, in `device_info_json`.** The server
    classifies the entry request's User-Agent (`participant_extra
    ['entry_device_type']`); the browser also classifies itself, and the two
    sitting side by side is the point. Read them in this order:
    `ua_rules` — `'server'` means the browser applied the SERVER's rules (there
    is only one pattern list, shipped to the page via `js_vars`);
    `'unavailable'` means they never arrived and the client classified nothing,
    so that row says nothing about agreement either way.
    `device_type_ua` — this browser's own User-Agent under those rules. It
    should equal `entry_device_type`; if it does not, the browser is reporting a
    different User-Agent than the request header carried (an extension, a proxy,
    client hints) — not a device disagreement.
    `device_type` — the client's final answer, `device_type_ua` refined by
    signals the server cannot see, with `device_type_signals` naming the ones
    that fired (today: `ipados_touch`, an iPad claiming to be a Macintosh).
    A difference between `device_type_ua` and `device_type` is the GENUINE
    disagreement this measurement exists for, and it is attributable to a named
    signal. Nothing here ever gates: the gate is the server's alone.
  - **CHANGED 2026-08-13 — what switches device capture on.** `is_mobile` and
    `device_info_json` are now filled if and only if **`telemetry_device_capture`** is on.
    Until this date the two fields were also switched on by
    `prolific_capture_participant_id` (then named `capture_participant_id`), so
    turning on Prolific ID capture silently turned on device capture as well.
    **A config with `prolific_capture_participant_id` ON and `telemetry_device_capture`
    OFF recorded device info before this change and records none after it.**
    Neither shipped recruitment profile is affected — `lab` has both off and
    `prolific` has both on — and the template had no live studies, so no data is
    lost; but an export compared ACROSS this date must be read with it in mind.
  - `is_mobile` is the client-side device measurement only — it blocks nobody;
    the screen-out is the server-side `prolific_allowed_devices` gate, whose User-Agent
    evidence is in `participant_extra['screenout_user_agent']`, whose detected
    device type is in `participant_extra['entry_device_type']` (recorded for
    everyone, not only the screened-out), and whose reason — the same detected
    type — is in `participant_extra['screenout_cause']`. Every verdict the gate
    reaches is appended to `participant_extra['screenout_history']`
    (`{ts, ua, device, screened_out, action}`, oldest first, deduped, first
    entry never dropped); the flat facts to filter on are the participant fields
    `screenout_active` and `screenout_cleared`.
  - **The device lock after consent** (`prolific_device_lock`, core/devicelock.py,
    added 2026-12-06). After consent, a request from a device the allow-list
    excludes gets a "Please continue on the device you started on" overlay
    instead of the page; NOTHING terminal is written, so it is never a reason
    to exclude and never touches `exit_code` or the `screenout_*` fields, UNLESS
    the participant takes the overlay's way out (Prolific with a real device
    code only): that writes exit code `-10` (`device_lock_left`), see the
    exit-code table.
    Participant fields: `device_lock_switched` (True once a usable User-Agent
    after consent differed from the first usable one: a second device, or a
    browser that changed its string) and `device_lock_block_count` (page
    requests answered with the overlay; 0 with the shipped allow-list, which
    excludes nothing). `participant_extra['device_lock_log']` holds the first
    User-Agent after consent and every change (`{ts, ua, device, page, action:
    'first'|'change'|'left', blocked}`, capped at 30, the first entry kept). A
    session created before the key runs without the lock (`common.flag`).
- `intro.Player`: the quiz fields from `intro/quiz_items.py`,
  `num_failed_attempts`, `quiz_attempt_log` (every graded submission — see
  the section above), and `redoinstructions` (`1` on the quiz submission that
  took the lab's one-time re-read offer, else `0`/empty; a quiz-page form
  field, so it is only ever written by the quiz POST).
  Two rounds: round 2 is the lab re-read pass, so for
  every participant who never takes the re-read offer (all Prolific and most
  lab participants) the round-2 row is empty — expected, not data loss.
  `participant.comprehension_reread_used` records whether the pass was taken;
  `comprehension_failed_attempts` is the experimenter's record of quiz trouble (no flag is
  recorded for the "raise your hand" notice, nor for its escalated form — both
  are implied by `comprehension_failed_attempts` against `quiz_comprehension_max_failures`; see the
  exit-code section above).
- `main.Player`: `slider_payoff_points` (the value picked on the slider
  elicitation, `0..100`; copied into `round_payoff` — see its own entry above),
  `round_payoff` (the game's per-round result — the value the
  payoff page shows and `payoff_vector` collects; NOT the payment record, see
  "The payment record" above), `client_ms` (passive time-on-page capture,
  `telemetry_passive_capture` flag), and the PASSIVE FOCUS TRACE pair
  `focus_trace_departures` / `focus_trace_unfocused_ms` (`telemetry_focus_trace`
  flag — see "Passive focus trace" in the secondary telemetry tier above), and
  the ROUND CLOCK trio `round_clock_timed_out` / `round_clock_reloads` /
  `round_clock_json` (see "The server-side round clock" in the secondary tier).
- `outro.Player`: demographics + payment fields (`age`, `gender`, `bank`,
  `bic`, `sepa`, `earned`, `payouts`, …), `feedback` (free text, collected
  only when the `pilot_feedback` flag is on), and `ai_self_report` (the AI
  self-report, only when `ai_self_report` is on; see "AI detection" above).
  - **`sepa` has three states (CHANGED 2026-08-13): `1` = IBAN checked, inside
    SEPA; `0` = IBAN checked, OUTSIDE SEPA; empty = the check never ran** — no
    bank details were collected (every Prolific participant, and any config with
    `collect_outro_bank_details` off). Until this date the field shipped `initial=1`,
    which collapsed "checked, fine" with "never asked": every Prolific row
    exported `sepa=1` as if a SEPA check had passed. A lab participant whose row
    holds `1` or `0` means exactly what it did before; only the never-asked rows
    change, from a false `1` to empty. The Results-page warning fires on
    `sepa == 0` and empty is not `0`, so participants who were never asked stop
    matching a warning that was never about them. The field is nullable: code
    reads it with `field_maybe_none`, never bare (CLAUDE.md).
- `participant`: see `PARTICIPANT_FIELDS` in `settings.py`.

**Removed columns (2026-08-12).** Six columns that no code path ever wrote or
read were deleted rather than documented (the same rule as unwired exit codes:
a column nothing records is a lie in the export): `intro.Player.
participant_label` (the *before* app's copy is the real one), `intro.Player.
skiptoquiz`, and `outro.Player.selected_round1` / `selected_round2` / `pay1` /
`pay2` (the payment path records its results in `payouts`,
`all_round_payoffs`, `selected_sum` and `earned`). This was a SCHEMA change,
applied while the template has no live data; an export from before that date
carries the six columns, blank.

**Added column (2026-08-13):** `main.Player.round_payoff` — the game's
per-round result, replacing the use of oTree's `player.payoff` (see "The
payment record" above).

**Added columns (2026-08-18):** `main.Player.focus_trace_departures` and
`main.Player.focus_trace_unfocused_ms` — the passive focus trace (see "Passive
focus trace" in the secondary telemetry tier above). A SCHEMA change: it appends two columns, so it needs the
same `otree resetdb` treatment as any other added column when deployed over a
database that predates them (see the deploy note at the end of this section).

**Added column (2026-08-18):** `main.Player.slider_payoff_points` — the value
the participant picks on the shipped slider elicitation (the placeholder task),
copied into `round_payoff`. A SCHEMA change (one appended column) that replaced
the old random-draw placeholder task; needs the same `otree resetdb` treatment
as any added column when deployed over a database that predates it. A study
swapping the game replaces this column.

**Removed column (2026-08-18):** `before.Player.treatment_group`. It was a copy
of the participant-level cell, written on the consent page — but treatment
assignment moved to `intro` (arrival), which is after the whole `before` app, so
the copy could only ever be empty. The record is the participant field
`treatment_group` (see "Treatment assignment" above). Dropping a column is
benign for an existing database — the leftover table column is simply unread — so
this needs no `resetdb`, unlike an ADDED column.

**Added columns (2026-12-03):** `main.Player.round_clock_json`,
`round_clock_reloads` and `round_clock_timed_out` — the server-side round clock
(see "The server-side round clock" in the secondary tier above). New columns
rather than the spares, because the template has no live data to protect. A
SCHEMA change: deploying it over a database that predates it needs the same
`otree resetdb` treatment as any added column. Two session config keys come with
it, `round_time_limit_s` (120) and `round_clock_note_s` (5): not a schema change,
and a session created before them reads the shipped defaults (common.cfg), so it
becomes timed.

**Added participant fields (2026-08-23):** `participant.build_sha` and
`participant.build_number` — build provenance (see "Build provenance" in the
design-and-flow tier above). **NOT a schema change**: participant fields live in
oTree's `_vars` blob, so they add no table column, need no migration and need no
`resetdb`. A participant created before they existed simply has no key, which
reads the same as "never arrived" — the one case where the two are genuinely
indistinguishable, and it applies only to rows that predate 2026-08-23.

**Added session config key (2026-11-05):** `lab_session`, exported as
`session.config.lab_session` (see "Lab session number" in the design-and-flow
tier above). **NOT a schema change**: session config lives in the session row's
stored config, so it adds no table column and needs no `resetdb`.

**Added session config key (2026-11-05):** `screen_lock`, exported as
`session.config.screen_lock`: `1` on (the default), `0` off. Empty for a session created
before the key existed, which ran unlocked, when it is exported next to newer sessions;
an export holding only such sessions has no column. Also **not a schema change**. See
`copy_detected` in the telemetry notes above: it changes what that flag means.

**Deploying this over a study that HAS data needs `otree resetdb`** — the
build ADDS `before.Player.prolific_label_conflict`, (since 2026-08-13)
`main.Player.round_payoff`, and (since 2026-08-18) `main.Player.
focus_trace_departures` / `focus_trace_unfocused_ms`, (since 2026-12-03) the
`main.Player.round_clock_*` trio, and oTree has no
migrations, so a database without those columns 500s on every page that loads
the model. Retiring the in-flight sessions is not sufficient. See the warning box
under "Before a deploy" in `.claude/reference/build_and_deploy.md` for the full procedure and the one
hand-migration alternative.
