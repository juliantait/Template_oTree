---
name: writing-task
description: Use when replacing the template's placeholder game with a study's own task in main/ (pages, models, templates). Covers the build order and every placeholder site that must change with it.
---

# Skill: writing the task (swapping the game)

Read this whole file before replacing the shipped placeholder game. The
deliverable is your study's game in `main/` — pages, models, templates — plus
an update at every site that still carries placeholder content, all of which
are listed below so nothing is left to grep-and-hope.

## Overriding principle

> **THE GAME BELONGS IN `main`. `intro` DESCRIBES it — and description comes
> AFTER the thing described exists.**

Do not be misled by the shipped template: there is visibly more Stag Hunt in
`intro` (a worked instructions example, payoff constants, a placeholder quiz)
than in `main`, whose only game-specific line is one random payoff draw. That
is an ARTEFACT OF THE PLACEHOLDER, not a pattern to copy: the template needed
something concrete for the instructions machinery to describe without wiring
up a complicated game in `main` that no real study would keep. A real study
builds the game in `main` first and then writes `intro` to match it. Writing
the description before the thing it describes is backwards.

## The order of work

1. **Decide the audience** — lab or Prolific — and set the recruitment
   settings that follow (`recruitment` profile, the module flags, completion
   codes). See `settings.py`'s three-axes header and
   `.claude/skills/writing-welcome-consent/SKILL.md` for the entry pages.
2. **Build the GAME in `main/`.** Pages subclass `TaskPage`; your last page
   calls `finish_task_block`. Details below.
3. **Fix `intro` to MATCH what you actually built**: the instructions
   (`.claude/skills/writing-instructions/SKILL.md`), the quiz items (`.claude/skills/writing-quiz/SKILL.md`), the
   worked example and its constants. One vocabulary across all of them.
4. **The `outro` work that is still required**: the payment rule
   (`outro/payment_rule.py`) and whatever your study needs at the end
   (the Results receipt renders what `compute_final_payoff` computes).

## ⚠️ THE SINGLE MOST IMPORTANT RULE ⚠️

> **SUBCLASS `TaskPage`; NEVER copy its attributes into a new page class, and
> NEVER rewrite the machinery you inherit.**

Most of `main/__init__.py` is not your problem — it is template machinery a
new game inherits by subclassing, and helpfully "simplifying" it is how a
study breaks silently. What you inherit:

- **The monitoring wiring** (`participant_tab_monitor.MonitoredPage`, which `TaskPage`
  subclasses): every page after the agreement screen is tab-monitored BY
  DEFAULT; a page opts out only explicitly (`monitored = False`). A page that
  dodges the rule refuses to BOOT (`assert_monitored_page_sequence`).
- **The round loop**: `C.NUM_ROUNDS` (fixed at import — a config may run
  FEWER rounds via `num_experimental_rounds`, never more), `rounds_for`,
  `is_active_round`, and `task_page_visible` (round capping + the
  removed-from-study belt). `TaskPage.is_displayed` is already this.
- **The progress strip**: `progress_vars` / `task_template_vars` feed the
  header include `_static/global/html/task_progress_strip.html`. A page that
  overrides `vars_for_template` SPREADS `task_template_vars(self)` in rather
  than retyping keys (see the shipped `GameStart`).
- **The round clock** (`core/page_clock.TimedPage`, 2026-12-03): the shipped
  decision page is `class GameStart(page_clock.TimedPage, TaskPage)`, so each
  round has a server-side time limit (`round_time_limit_s`, 0 = untimed) shown
  in the round top bar (`_static/global/html/round_topbar.html`). Your timed
  page keeps the three duties GameStart shows: `page_clock.form_fields` in
  get_form_fields (+ the hidden `round_clock_timed_out` input),
  `page_clock.template_vars` spread into vars_for_template (+ the top bar and
  `page_clock.js`), and `page_clock.finish` first in before_next_page,
  discarding answers when it returns `server_timeout` 1. Decide what a time-out
  means for YOUR answer there. Why: `.claude/decisions/task_and_treatments.md`.
- **The payoff plumbing**: per-round results go in `Player.round_payoff` —
  NEVER `player.payoff`, which **will not boot** here: `payoff_guard`
  (`before/__init__.py`) scans the app modules at start-up and refuses a build
  containing the write. Do not read that as "oTree's raise protects me" —
  `AUTO_TABULATE_PAYOFFS=False` makes the setter raise *inside a participant's
  request*, i.e. a dead page mid-round on a live upgrade, which is exactly the
  failure the boot guard exists to get in front of (core/payoff_guard.py).
  oTree auto-sums `player.payoff` across rounds, but only `payment_num_rewarded`
  rounds are paid, so that sum is a figure nobody is paid; kept apart, the
  earned figure in oTree's admin matches the `earned` computed at the end
  (one ledger, see the field's comment). `finish_task_block` collects the
  vector and stamps `task_done`; `outro.compute_final_payoff` pays from it
  using `outro/payment_rule.py` and `MISSING_PAYOFF_SENTINELS`.
- **The stage stamps** (`common.stamp_stage`) — the dashboard and export read
  them; `finish_task_block` writes the task's own.
- **The spare columns** (`spare_str_1/2`) — never rename in place; the
  repurpose convention is in `docs/CODEBOOK.md`.
- **The hidden-field rules**: JS-filled fields (the `client_ms` pattern in
  `main/game.html`) are `blank=True`, rendered as EXPLICIT hidden inputs, read
  with `field_maybe_none`, and must tolerate arriving empty (no-JS submit).

**The two duties every replacement keeps** (each fails SILENTLY if dropped —
wrong payments, no error anywhere):

1. every task page **subclasses `TaskPage`**;
2. the **last** task page's `before_next_page` **calls
   `finish_task_block(player)`** — one line; its docstring explains what
   breaks without it.

## The manifest: what to update once the game exists

Every site that carries placeholder content or names the placeholder pages.
Work through it top to bottom; the intro/outro entries are what step 3 and
step 4 update to match the game you built in step 2.

**`main/` — the game itself (step 2):**

- `main/__init__.py` — replace `GameStart` and `payoff` (the stub classes
  under `# INSERT YOUR GAME PAGES HERE`) and the one game-specific line,
  `player.round_payoff = random.randint(1, 100)`. Add your fields to
  `Player`. Keep everything listed under "what you inherit".
- `main/game.html`, `main/payoff.html` — stub templates ("Here's your game").
  Compose shared components (`conventions.md`, the styling rule in
  `CLAUDE.md`); keep the progress-strip include and the passive-capture
  hidden-field pattern.
- Group matching: the template ships NONE. Reference shape (not a block to
  uncomment): `docs/group_matching_reference.py`. The open design question:
  matching cannot be designed independently of WHEN treatment and role
  assignment happen, and a wait page needs dropout detection.

**`scripts/tests/main_contract.py` — in the SAME change as `main/`:**
the ONE module holding the task-page NAMES (`TASK_PAGES`) and per-page form
PAYLOADS (`task_page_submits`) for the whole suite. Update it when you rename
pages or change their forms — a missed test site then becomes an ImportError
or a loud red, not a test quietly walking pages that no longer exist.
(`scripts/predeploy_check.py`'s `RESUME_PREFERENCE` also names the pages;
update it with the contract — it tolerates unknown names by design.)

**`intro/` — description, AFTER the game exists (step 3):**

- `intro/instructions_text.html` — the worked Stag Hunt instructions, whole
  cloth. Method: `.claude/skills/writing-instructions/SKILL.md`.
- `intro/__init__.py` — `C.STAG_PAYOFF` / `C.HARE_PAYOFF` / `C.STAG_ALONE`
  and the keys `instructions_context` passes for them (`stag_payoff` …):
  replace with your study's own numbers/keys. The builder itself
  (one dict, two pages) stays.
- `intro/quiz_items.py` — the placeholder quiz ("Did you read and understand
  …") exists to exercise the machinery, not to be kept. Method:
  `.claude/skills/writing-quiz/SKILL.md`.
- Regenerate previews: `intro/generate_instructions_preview.py --config
  .preview_state.json`.

**`settings.py`:**

- `num_experimental_rounds` (this fixes `C.NUM_ROUNDS` at import),
  `payment_num_rewarded`, `payment_show_up`, `payment_quiz_bonus` — your study's real quantities.
- `DASHBOARD_STALL_SECONDS_TASK` — per single round; RAISE it if your task
  page runs longer than the placeholder's seconds (its comment reasons from
  the Stag Hunt).

**`before/treatment_assignment.py`** — if your design has treatments:
set your cells in `settings.TREATMENT_CELLS` (placeholder `['row', 'column']`);
assignment happens **on arrival** at `intro.instructing`
(`assign_on_arrival` — balance-on-arrival, least-filled with a random
tie-break, race-safe per session), NOT at session creation, so a participant
who never reaches the study takes no cell. `intro`'s `{% if treatment %}`
conditionals and `instructions_context['treatment']` read the result (the cell
is assigned before that page renders).

**`outro/` (step 4):**

- `outro/payment_rule.py` — `select_random_payouts` is the shipped rule
  (pay `payment_num_rewarded` random rounds). Change the rule here; the participant-
  facing description of it lives in the instructions (factual wording only —
  see `.claude/skills/writing-instructions/SKILL.md`'s Payment section).
- `outro/Results.html` renders the receipt from `compute_final_payoff`'s
  figures; if your payment structure adds lines, both move together.

**Tests with game knowledge beyond the contract:**

- `scripts/tests/example_quiz_content_test.py` — a MODEL, written against the
  placeholder quiz: copy it, keep the shape, rewrite the expectations
  (its own header says how).
- `scripts/tests/render_check.py` — after any task-template change, re-run; the card
  floor is DERIVED from the task screen (leg Q says re-derive if it fails)
  and layout moves need `--update-baseline` (see `.claude/skills/writing-tests/SKILL.md`).
- The suites that walk the flow by page name (`full_journey_test`,
  `frozen_config_test`, `xss_escaping_test`, `dashboard_test`,
  `payoff_ledger_test`, `bank_details_test`, `dashboard_render_check`,
  `render_check`) read the contract module — they follow your update to
  `main_contract.py`; run them rather than editing them.
  (`http_flow_test` and `gated_flow_test` walk generically and need nothing.)

## Elicitations — the shipped slider is the reference

The placeholder task in `main/` **is** a worked elicitation: one slider that
picks the participant's payoff. Copy it before building your own. The pieces:

- **The reusable control** — `.slider-elicit`
  (`_static/global/css/slider.css` + `_static/global/js/slider_elicit.js`),
  with a specimen in `_static/global/html/template.html`. It is a plain
  styled range; a page composes it, never patches it (the CLAUDE.md styling
  rule).
- **The container** — wrap EVERY elicitation in the shared `.elicitation` box
  (base.css). It frames the active response region and is visually distinct
  from `.panel` (the quiet grey box for secondary information). A slider, an
  allocation, a rating: all drop inside `.elicitation` and look right by
  convention, so the next author does not restyle the frame.
- **The help affordance** — the anchored popover (`.popover-anchor` /
  `.popover-panel`, base.css): a CSS-only "?" hint, no-JS-safe.

Rules a beginner cannot infer from the code alone:

- **No starting value, ever.** The range carries no `value` attribute and the
  thumb is HIDDEN until the participant moves it. A pre-positioned thumb biases
  the answer toward wherever it sits — an untouched control that already shows a
  number reads as an answer nobody gave. The JS reveals the thumb on the first
  move and, if the slider is never touched, STRIPS THE NAME so it posts empty.
- **Slider vs discrete choice.** Use a slider only for a genuinely CONTINUOUS
  or fine-grained quantity (a payoff, a probability, a confidence). For a small
  set of distinct options use the `.mc-option` cards or a radio group — a
  slider over 3–5 categories invents a spurious ordering and a spurious
  midpoint. If the extremes matter more than the middle, reconsider the slider.
- **Telemetry rides the page's OWN form.** Any client-captured measurement
  (time on page, interaction traces) is a hidden `<input>` on the same form,
  submitted in the same POST — never a side request. Every such field is
  `blank=True` and read with `field_maybe_none`, because JS may be blocked and
  the field then arrives empty; the shipped `client_ms` is the pattern.
- **Family-first field names.** The slider's answer is `slider_payoff_points`
  (`main/Player`): `slider_` groups the elicitation's columns in an export
  (docs/conventions.md). Name yours the same way — family first, unit last.
- **Where the two duties are wired.** The chosen value becomes the round's
  result in `main.GameStart.before_next_page`
  (`round_payoff = cu(slider_payoff_points)`), and the LAST task page
  (`main.payoff`) calls `finish_task_block`, which collects `payoff_vector` and
  stamps `task_done`. `scripts/tests/slider_payoff_test.py` proves both — a high
  slider is paid that, and an empty (no-JS) submit is safe.

## Checklist before you finish

- [ ] Audience decided first; game built in `main` second; `intro` rewritten
      to match it third; `outro` payment rule last.
- [ ] Every task page subclasses `TaskPage`; nothing copied out of it.
- [ ] The last task page's `before_next_page` calls `finish_task_block`.
- [ ] Per-round results in `round_payoff` (or your own field feeding the
      vector) — nothing writes `player.payoff`.
- [ ] `scripts/tests/main_contract.py` updated in the same change as any page rename
      or form change; `RESUME_PREFERENCE` updated with it.
- [ ] Intro constants, instructions and quiz describe the game you actually
      built, in one vocabulary; previews regenerated.
- [ ] `DASHBOARD_STALL_SECONDS_TASK` re-checked against your round length.
- [ ] JS-filled hidden fields: explicit inputs, `blank=True`,
      `field_maybe_none`, in the no-JS empty-post list (`.claude/skills/writing-tests/SKILL.md`).
- [ ] The suite run end to end (`full_journey_test` at the real round count),
      plus a render check with the baseline updated intentionally.
