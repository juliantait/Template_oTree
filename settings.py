import os

from core import buildinfo
from core import identity
from aidetection import config as aidetection_config  # THE AI-DETECTION SETTINGS BLOCK (aidetection/config.py)

# THE EARLY INSTALL of the duplicate-label guard (core/identity.py, defence 2). It is
# here as well as in before/__init__.py because the ROOM's entry views can be
# reached before any app module has been imported, and a single install point
# leaves that window open.
#
# IT IS EXPECTED TO FAIL HERE, and that must stay survivable: oTree imports this
# settings module long before `otree.views.participant` is importable, so the
# usual outcome is NOT_IMPORTABLE, which is recorded and returned rather than
# raised. Hardening this line into an assert would convert a benign ordering
# fact into a guaranteed boot crash — strictly worse than the rare gap it
# guards. The single place a missing guard IS a failure is
# `identity.assert_duplicate_label_guard()`, called from before/__init__.py.
# (A symbol that imports fine but has the WRONG SHAPE is version drift and does
# raise, here or anywhere else. The two are different things — see core/identity.py.)
identity.install_duplicate_label_guard()

# =============================================================================
# THE FOUR AXES  (read this first — between them they determine everything a
# participant experiences, and they are INDEPENDENT of each other)
# =============================================================================
# 1. STUDY TYPE (`recruitment`: 'prolific' | 'lab') — the recruitment plumbing,
#    decided once per study and rarely changed. Prolific: participant-ID
#    capture, completion-code redirects, the integrity modules. Lab: bank
#    details, demographics, the supervised quiz re-read. Resolved into explicit
#    flags at import (see RECRUITMENT_PROFILES below).
# 2. DEBUG (from the environment; never set per config) — dev-only affordances:
#    skip controls, quiz solutions in the browser, the loosened quiz validation
#    (quiz_verify=False is honoured ONLY under DEBUG), the prelaunch banner's
#    DEBUG warning. Driven by OTREE_PRODUCTION: unset -> DEBUG on; set ->
#    DEBUG off and every debug affordance is dead, so production cannot
#    accidentally ship them. Orthogonal to study type: a prolific-configured
#    study under DEBUG runs with ALL its integrity modules on.
# 3. PILOT FEEDBACK FORM (`pilot_feedback`) — whether the free-text feedback
#    page is shown at the end. On for a pilot or a friend test, off for the
#    real run, regardless of study type or debug.
# 4. BOT-DETECTION ARMED (`bot_detection_armed`) — the master off-switch for the
#    ACTIVE bot-detection ejectors (the welcome decoy honeypot and the DOT-BI
#    gate). It is DELIBERATELY its own axis, tied to NEITHER debug NOR study
#    type: final testing happens IN study mode (OTREE_PRODUCTION=1) while driving
#    the study with AI agents, so a switch tied to DEBUG or to prolific-vs-lab
#    would be unreachable exactly when it is needed. Defaults to ARMED, so a real
#    run always ships armed (the safe default SHIPS — the toggle is not made
#    unreachable). Disarming it (bot_detection_armed=False) lets those AI testers
#    through without being ejected, works in study mode, and is reversible; but a
#    disarmed launch FAILS the pre-launch check LOUDLY, overridable only by an
#    explicit acknowledgement (ALLOW_DISARMED_BOT_DETECTION=1). Disarming touches
#    the two EJECTORS only — the record-only bucket-B measures and the no-JS
#    neutral return keep working. See `common.bot_detection_armed` and the
#    _ai/ai_bot_detection_spec.md §7.

# STUDY TYPE default when a session config names none.
DEFAULT_RECRUITMENT = 'lab'

# DEBUG — mirror of oTree's own derivation (OTREE_PRODUCTION unset -> True).
# Do NOT hardcode a value: oTree computes its DEBUG from the env var before
# reading this file, and a hardcoded value here would silently override it
# even in production (see the credentials section note).
DEBUG = 'OTREE_PRODUCTION' not in os.environ

# PILOT FEEDBACK FORM default; a session config may override `pilot_feedback`.
PILOT_FEEDBACK = False

# BOT-DETECTION ARMED default (axis 4). SHIPS ARMED — the safe default is the
# one that ships, so a real production run always has the active ejectors on. It
# is turned OFF only to run our own AI bot testers through a study without
# ejecting them, and doing so must be a deliberate, acknowledged act (see the
# LOUD-FAIL-but-overridable prelaunch guard below). NOT in any recruitment
# profile: it is orthogonal to study type. Read at the point of use through the
# safe accessor, so a session frozen before the key existed falls back here — to
# ARMED, the safe direction.
BOT_DETECTION_ARMED = True

# =============================================================================
# PARAMETER SCHEME  (everything else hangs off the axes above)
# =============================================================================
# Every optional module in this template is controlled by ONE feature flag in
# SESSION_CONFIG_DEFAULTS, and every flag ships OFF by default. A new project
# therefore starts with a bare, correct baseline and opts in to each module
# deliberately.
#
# On top of the flags sits the STUDY TYPE: a single `recruitment` profile
# (prolific | lab). A profile is a NAMED BUNDLE of flag/threshold values. At import time
# `resolve_recruitment_profile()` copies the bundle's values into each session
# config as EXPLICIT keys, so the admin "session configuration" view shows
# exactly what the session actually ran with. A profile therefore never changes
# behaviour silently at runtime — resolving it is a one-time, visible rewrite of
# the config; runtime code only ever reads the resolved explicit flags. (Silent
# runtime re-derivation would damage the experimental record.)
#
# Precedence, highest first:
#   1. a flag set explicitly on the session config entry   (per-study override)
#   2. the recruitment profile's value for that flag        (the bundle)
#   3. the SESSION_CONFIG_DEFAULTS baseline                 (always OFF)
#
# NUM_ROUNDS is FIXED AT IMPORT. `main` reads `num_experimental_rounds` from
# SESSION_CONFIG_DEFAULTS to set C.NUM_ROUNDS once, at import, because oTree
# builds the round tables from the constant. A session config may request FEWER
# rounds (the extra pages are skipped) but NEVER MORE — `main.creating_session`
# raises if a config asks for more than were imported.
# =============================================================================

# --- exit codes --------------------------------------------------------------
# Numeric outcome recorded on every participant so no export row is ever blank.
# Initialised to 0 ("abandoned") at session creation, set to 1 on a clean
# finish, or to a negative reason code when a participant leaves early. Keep in
# sync with the docs/CODEBOOK.md exit-code table.
# EVERY code here must be set by some code path, and docs/CODEBOOK.md names the line
# that sets it. A reserved code that nothing records is a lie in the export:
# delete it rather than document it (one such code has already been removed).
EXIT_CODES = dict(
    finished=1,          # completed the study normally
    abandoned=0,         # default: created but never reached the end
    no_consent=-1,       # declined consent
    comprehension=-2,    # disqualified: failed the comprehension check
    tab_monitor=-3,      # disqualified: tab-switch monitor
    screened_out=-4,     # device screened out at entry (prolific_allowed_devices gate)
    # BOT DETECTION — NEUTRAL asked-to-return codes, NOT punitive DQs (see the
    # EJECTION MAP in _ai/ai_bot_detection_spec.md §4/§5). Both route to the ONE
    # shared neutral return ending (outro.NeutralReturn), a gentle "you cannot
    # continue, please return, no penalty" screen.
    bot_return=-5,       # a bot-detection ejector fired (welcome decoy OR DOT-BI
                         #   wrong answer). Split by participant.bot_detection_cause
                         #   in {'honeypot_welcome', 'dot_bi'} so the two
                         #   populations stay apart in the data (the
                         #   collapsed-distinction rule satisfied by the cause,
                         #   not by two codes).
    no_javascript=-6,    # JavaScript off at the DOT-BI gate — a JS-capability
                         #   fact, NOT a bot signal, so its OWN code; same gentle
                         #   treatment and the same shared return ending. NOT
                         #   touched by the bot_detection_armed off-switch.
    # -7 and -8 are NOT USED here: the Experts study numbers its bot return and
    # no-JavaScript endings -7 / -8; this template had them first as -5 / -6
    # (same meaning) and keeps those. Left unassigned so the two codebases
    # never give one number two meanings.
    agent_marker=-9,     # REMOVED by the AI-panel marker rule (aidetection/
                         #   agentmarker.py): an AI assistant's DOM marker on the
                         #   page at the ai_agent_marker_max_warnings-th distinct
                         #   showing ('warn'), or the first ('exclude'). Only
                         #   when a config switches ai_agent_marker on.
    device_lock_left=-10,  # LEFT from the device-lock overlay after consent: on
                         #   a device the allow-list excludes, they chose
                         #   "End the study and go back to Prolific" instead of
                         #   switching back (core/devicelock.py). Its own code,
                         #   not -4: -4 is "turned away at entry", clearable
                         #   before consent; this is after consent, final, and
                         #   chosen by the participant.
)

# --- exit-code PRESENTATION (the experimenter dashboard reads this) ----------
# WHAT THIS IS FOR. EXIT_CODES above says which codes EXIST; this says what each
# one MEANS to a human. They are two tables rather than one because EXIT_CODES is
# read as `EXIT_CODES['finished']` -> int in `before`, `intro`, `outro`,
# `common`, `core/identity.py` and the tests, and giving its values a richer shape
# would break every one of those call sites.
#
# THE POINT OF IT: the monitor's endings summary is GENERATED from EXIT_CODES, so
# a fork that adds a code gets a pill, a timeline marker and a count with NO
# dashboard edit. This table is how that fork also gets a decent LABEL and an
# emoji. Everything here is OPTIONAL — a code with no entry still renders, on the
# fallbacks described below.
#
# THE FIELDS
#   label  human text for the pill and the row. Missing -> the EXIT_CODES key
#          with underscores as spaces, plus the number: `data quality (-5)`.
#          Deliberately a bit ugly, so it reads as a prompt to come and name it.
#   emoji  one glyph for the timeline marker and the pill. Missing -> NO emoji at
#          all and a plain U+00D7 in the marker. Never a placeholder glyph: an
#          invented one would make an undeclared code look styled.
#   kind   'finished'      counts as a NORMAL completion. See the warning below.
#          'premature'     counts as ended early. THE DEFAULT for anything not
#                          declared here — see WHICH WAY AN UNKNOWN CODE FAILS.
#          'not_an_ending' neither; the participant is still going.
#   when   'entry'    stopped BEFORE the study began (they took no treatment cell)
#          'started'  ejected after starting (they hold a cell)
#          Missing -> the ending is counted as UNCLASSIFIED, its own sub-count.
#          It is never guessed into one of the other two.
#
# WHICH WAY AN UNKNOWN CODE FAILS, AND WHY THAT WAY. An undeclared code counts as
# PREMATURE. The two error directions are not symmetric: defaulting to a normal
# finish would silently inflate FINISHED *and* the earnings and time denominators
# (both are computed over finished participants), so every number would read
# better than reality with nothing on screen looking wrong. Defaulting to
# premature errs pessimistically and visibly — a red, emoji-less pill that points
# at exactly the code somebody forgot to declare. A loud failure beats a silent
# one (CLAUDE.md).
#
# DECLARING kind='finished' DOES MORE THAN CHANGE A COLOUR. It makes that code a
# completion everywhere: the green row tint, the header's arrival split, the
# per-treatment FINISHED figure, and — the one to think about — the population
# the EARNINGS and TIME averages are computed over. That is correct (an alternate
# completion route IS a completion) but it is a real consequence of a one-word
# edit.
EXIT_CODE_META = {
    'finished':      dict(label='Finished',          emoji='\u2713', kind='finished'),
    # 0 is the value everyone is INITIALISED to, so live it cannot tell somebody
    # working right now from somebody who closed the tab an hour ago. It is not
    # an ending; the monitor counts these people as IN PROGRESS and never as
    # "abandoned", which is a reading only available once a session is over.
    'abandoned':     dict(label='In progress',       emoji=None,      kind='not_an_ending'),
    'no_consent':    dict(label='Declined consent',  emoji='\u270b', kind='premature', when='entry'),
    'comprehension': dict(label='Comprehension DQ',  emoji='\u274c', kind='premature', when='started'),
    'tab_monitor':   dict(label='Tab monitor DQ',    emoji='\U0001f440', kind='premature', when='started'),
    'screened_out':  dict(label='Screened out',      emoji='\U0001f4f5', kind='premature', when='entry'),
    # NEUTRAL, not a DQ. These MUST NOT render as a red/accusatory disqualification
    # on the monitor: a bot-detection return is a gentle asked-to-return, and a
    # wrongly-failing human (a `prefers-reduced-motion` reader who genuinely
    # cannot solve DOT-BI, an autofill that ticked the decoy) is exactly who the
    # gentle framing protects. Both causes fire at entry (before a treatment
    # cell), so when='entry' is honest.
    'bot_return':    dict(label='Asked to return (bot check)', emoji='\U0001f501', kind='premature', when='entry'),
    'no_javascript': dict(label='No JavaScript (returned)',    emoji='\U0001f6ab', kind='premature', when='entry'),
    # After consent, so 'started': they passed entry and may hold a cell.
    'device_lock_left': dict(label='Left: wrong device', emoji='\U0001f4f2', kind='premature', when='started'),
    # After the agreement page, during the task: 'started'.
    'agent_marker':  dict(label='Removed: AI assistant', emoji='\U0001f916', kind='premature', when='started'),
}

# The two ENDED-EARLY groups, in display order, with the wording the monitor
# shows. Keyed on the `when` field above. Journey-based rather than
# assignment-based on purpose: "before assignment" would be true today and FALSE
# for a study still assigning at session creation, where every ending holds a
# cell.
ENDING_GROUPS = (
    ('entry', 'turned away at entry'),
    ('started', 'ejected after starting'),
    (None, 'unclassified'),
)


# --- recruitment profiles (STUDY TYPE axis) ----------------------------------
# Each profile is a bundle of explicit values resolved into the config at import
# (see resolve_recruitment_profile). Add keys here to have a profile govern
# them; anything not listed falls through to the SESSION_CONFIG_DEFAULTS baseline
# and can still be overridden per config. Debug loosenings (e.g.
# quiz_verify=False) do NOT belong here — they live on the DEBUG axis.
RECRUITMENT_PROFILES = {
    # Physical lab (CREED): experimenter-run, paid by bank transfer. No Prolific
    # plumbing. EVERY MONITOR RECORDS ONLY AND IS INVISIBLE (Julian,
    # 2026-12-07: "in the lab everything is record only"): the tab monitor
    # and the AI-detection recorders run so we learn how often humans trip
    # them, but the participant sees exactly what they saw before (no
    # agreement page, no overlay, no warning, no tick). Enforced in code too
    # (the trigger engine's lab cap, aidetection/triggers.py), not only here.
    'lab': dict(
        prolific_capture_participant_id=False,
        prolific_completion_redirects=False,
        # Implicit consent by continuing — an ETHICS choice the lab modality
        # makes deliberately (experimenter in the room; see the flag's own
        # comment in SESSION_CONFIG_DEFAULTS). Resolving it OFF here preserves
        # the exact pre-split behaviour: the lab never showed the radio. The
        # prolific profile deliberately does NOT list this key — it falls
        # through to the baseline's ON, because explicit consent is the
        # default, not a Prolific feature.
        explicit_consent=False,
        # ON, RECORD-ONLY (2026-12-07; was False): no agreement page, no
        # overlay or warning, nobody removed; hidden-tab losses land in
        # tab_observed_count / _log (the tab trigger, unarmed, capped at
        # 'record': aidetection/triggers.py). NOT the tab_record_only tester switch: the lab never
        # needs its ALLOW_* waiver. prelaunch_check fails a lab config only if
        # the monitor could ENFORCE there.
        tab_monitor=True,
        quiz_comprehension_dq=False,
        telemetry_passive_capture=False,
        telemetry_device_capture=False,
        telemetry_focus_trace=True,        # measurement only (2026-12-07: on in the lab, was off)
        # BUCKET-B behaviour capture (welcome + quiz telemetry, §D of the bot
        # spec) is MEASUREMENT and fits the lab — unlike the active bot ejectors,
        # which the lab profile deliberately never turns on. So it is ON here as
        # well as online: recording a lab participant's page behaviour never
        # harms the room and is useful. It NEVER ejects; the derived AI flags are
        # computed downstream (scripts/format_session_data.py), not live.
        telemetry_behaviour_capture=True,
        # NB: `bot_detection` (the ACTIVE ejectors — bucket A) is deliberately
        # ABSENT here, so it falls through to the OFF baseline. Bucket A is
        # Prolific-only and completely inert & invisible in the lab: an
        # experimenter is in the room, and ejecting a seated, paid participant is
        # the exact incoherence that already makes quiz DQ and an ENFORCING
        # tab monitor unsupported in the lab (scripts/prelaunch_check.py forbids
        # them there; the tab monitor runs record-only, see tab_monitor above).
        collect_outro_bank_details=True,   # lab pays by bank transfer
        collect_outro_demographics=True,   # lab asks demographics itself (no platform export)
        quiz_reread=True,            # one supervised re-read pass instead of DQ
        # AI DETECTION, RECORD-ONLY AND INVISIBLE (aidetection/config.py
        # LAB_RECORD, 2026-12-07): marker watch 'record' (also before the
        # agreement point), page watch, page trace, the hidden AI note and
        # the hidden attestation; the tick, the self-report and the DOT-BI
        # retry stay OFF.
        **aidetection_config.LAB_RECORD,
        # THE SCREEN RECORDER (aidetection/screenrec.py, 2026-12-07): every
        # section on; in the lab nothing is armed and nothing is visible.
        screen_recorder=True,
    ),
    # Online via Prolific: self-serve entry, paid through the platform. Turns on
    # participant-ID capture, completion-code redirects and the integrity
    # modules.
    'prolific': dict(
        prolific_capture_participant_id=True,
        prolific_completion_redirects=True,
        tab_monitor=True,
        quiz_comprehension_dq=True,
        telemetry_passive_capture=True,
        telemetry_device_capture=True,
        telemetry_focus_trace=True,        # measurement only; on for online runs, like the sibling telemetry flags
        telemetry_behaviour_capture=True,  # welcome + quiz behaviour capture (bucket B, §D)
        # THE SCREEN RECORDER (aidetection/screenrec.py, 2026-12-07): every
        # section on; the tab trigger is armed by "I agree" on TabMonitorAgree.
        screen_recorder=True,
        # THE INPUT TRACER (aidetection/inputtrace.py; Julian 2026-12-07:
        # "input is tracked from start to finish"): every page, welcome to
        # the end, record-only, invisible. No live socket on the `before`
        # pages for it (POST + beacon carry the stream), so Enter keeps
        # submitting there. The lab gets it through LAB_RECORD.
        input_tracer=True,
        # THE ACTIVE BOT-DETECTION EJECTORS (bucket A): the welcome decoy honeypot
        # and the DOT-BI visual gate. On for online runs, where a self-serve
        # participant may be a bot with no experimenter to notice. This is the
        # MODULE on/off flag (read via raw common.flag — missing means OFF, so a
        # session predating the module gets no bucket A); whether a trip actually
        # EJECTS is the separate `bot_detection_armed` axis (default armed).
        bot_detection=True,
        collect_outro_bank_details=False,  # Prolific pays through the platform
        collect_outro_demographics=False,  # Prolific supplies demographics in its own export
        quiz_reread=False,           # no re-read pass online; quiz_comprehension_dq instead
        # NB: `prolific_allowed_devices` is deliberately NOT listed here. Its
        # `prolific_` prefix is a form-grouping label (it was moved into the
        # naming family 2026-08-18), NOT a claim that the gate is
        # Prolific-specific — selecting the prolific study type must never start
        # screening devices out on its own. It falls
        # through to the SESSION_CONFIG_DEFAULTS baseline (all four types = no
        # gate) and is narrowed explicitly on a config. See its note in
        # SESSION_CONFIG_DEFAULTS and .claude/decisions/settings_and_parameters.md.
    ),
    # There is deliberately NO 'testing' profile: clickthrough loosenings are
    # the DEBUG axis (env-driven), not a study type. For a clickthrough config,
    # pick a real study type and set the loosenings explicitly (see the 'test'
    # session config below).
}

# Placeholder Prolific completion codes. Real codes are created in the Prolific
# study UI and pasted per config; the prelaunch banner flags any REPLACE_*
# sentinel that survives to launch.
#
# THE SCREEN-OUT HAS ITS OWN CODE, and that REVERSES what this comment said
# until 2026-08-15 ("there is no screened-out completion code, and none must be
# added here") — a prohibition that was sitting directly above the
# `DEVICE-XXXXXX_REPLACE` placeholder it forbade. Corrected rather than
# deleted, because the superseded reasoning is worth knowing: a completion code
# CLOSES a Prolific submission and a returned submission can never be retaken,
# so the 2026-08-12 rule sent a screened-out participant back by a plain,
# codeless link to keep their submission open.
#
# What changed the answer (.claude/decisions/participant_flow.md, 2026-08-15): an open submission is not
# a kindness, it is LIMBO — it occupies a place, tells Prolific nothing, and
# expires on a timer. A REQUEST_RETURN code prompts the participant to return
# it, which frees the place. So the screen-out exit is now
# `prolific_device_code` rendered as a full completion URL by
# `common.prolific_screenout_return_url`, and the separate
# `prolific_screenout_return_url` SETTING is gone (one value in two places
# drifts). The old `error_code` / 'REPLACE_ERR' pair, removed 2026-08-12, is
# still not to be reintroduced — that was a SHARED error code across
# populations, which is a different thing and remains wrong.
PROLIFIC_CODE_PLACEHOLDERS = ('COMP-XXXXXX_REPLACE', 'NOCONS-XXXXXX_REPLACE',
                              'DQ-QUIZ-XXXXXX_REPLACE', 'DQ-TAB-XXXXXX_REPLACE',
                              'DEVICE-XXXXXX_REPLACE',
                              'RETURN-XXXXXX_REPLACE', 'NOJS-XXXXXX_REPLACE')

# THE FIVE ENDING POPULATIONS, AND WHY EACH HAS ITS OWN CODE (Julian,
# 2026-08-15). A shared code COLLAPSES TWO POPULATIONS IRREVERSIBLY, and the
# collapse happens on Prolific's side where we cannot undo it: once a
# comprehension failure and a tab-monitor ejection have both submitted under one
# `DQ-` code, the submission list cannot tell them apart and nothing downstream
# recovers it. This is the collapsed-distinction rule (CLAUDE.md) applied to a
# system we do not own — which is exactly the case where it has to be got right
# up front, because there is no later fix.
#
# EVERY CODE KEY IS LISTED HERE, and the prelaunch guard iterates THIS TUPLE
# rather than its own copy — see PROLIFIC_CODE_KEYS below.
PROLIFIC_CODE_KEYS = (
    'prolific_cc_code',          # completed        -> auto-approve
    'prolific_noconsent_code',   # declined consent -> request return
    'prolific_dq_quiz_code',     # comprehension DQ -> request return
    'prolific_dq_tab_code',      # tab-monitor DQ   -> request return
    'prolific_device_code',      # device screen-out-> request return (also the
                                 #   device-lock overlay's way out, exit -10)
    # The two NEUTRAL bot-detection returns (asked-to-return, no penalty). Clean
    # returns, not DQs, but they still send a Prolific participant back with a
    # code, so they are owed and guarded exactly like the rest.
    'prolific_bot_return_code',  # bot-detection ejector (-5) -> request return
    'prolific_nojs_code',        # no-JavaScript at DOT-BI (-6) -> request return
)


def is_placeholder(value) -> bool:
    """Is this config value still an unreplaced placeholder?

    MATCHED BY SHAPE, NEVER BY EXACT STRING, and that is the whole point of this
    function existing. The guard used to test `value in
    PROLIFIC_CODE_PLACEHOLDERS` — exact membership — so the day somebody
    improved the placeholders (2026-08-14: `REPLACE_CC` became
    `COMP-XXXXXX_REPLACE`, to teach the real code's shape) the guard would have
    kept passing while a study shipped codes that pay nobody. **A check that is
    silently disarmed by an unrelated edit is worse than no check**, because
    nothing goes red and everyone believes it is still watching. Placeholders
    and the guard that catches them are ONE change, and this predicate is what
    keeps them one.

    `REPLACE` anywhere in the value is the test, so it catches the old
    `REPLACE_*` shape, the new `*_REPLACE` shape, and any future one that keeps
    the word. A real completion code containing 'REPLACE' would be a false
    alarm; it would block a launch and be diagnosable in seconds from the
    printed line, which is the safe direction.
    """
    return 'REPLACE' in str(value)

# THE SCREEN-OUT RETURN URL IS A PLACEHOLDER TOO, AND IS GUARDED THE SAME WAY.
#
# THIS IS NOT THE SAME CALL AS THE SCREENED-OUT COMPLETION CODE, and the two
# must not be confused — they point in opposite directions:
#
#   * the screened-out COMPLETION CODE does not exist and must never be added
#     (see the note above). It is never sent, so guarding it would block a
#     launch over something the study does not use;
#   * this URL IS USED. It is the entire way off `before/screened_out.html` —
#     the one page a stranded participant needs — so it must be verified by a
#     human before a launch, exactly like a completion code.
#
# WHY IT IS A PLACEHOLDER RATHER THAN A WORKING DEFAULT (Julian, 2026-08-12).
# It previously shipped as `https://app.prolific.com/`, which works, and that
# is precisely the problem: A PLAUSIBLE DEFAULT NEVER GETS CHECKED. A URL that
# happens to resolve is worse than one that visibly does not, because nobody
# ever confirms it is the right destination for THIS study — and the person who
# discovers it was wrong is a participant who has already been turned away and
# now cannot get back to the platform. Shipping it broken makes the omission
# impossible to miss: the pre-launch guard fails, and the link on the page is
# visibly not a URL.
# (SCREENOUT_RETURN_URL_PLACEHOLDER retired 2026-08-15: the screened-out
#  exit is a completion code now, not a URL setting. See .claude/decisions/participant_flow.md.)

# --- experimenter dashboard ----------------------------------------------------
# The live operator view at /experimenter_dashboard (core/experimenter_dashboard.py,
# notes in _ai/dashboard_notes.md, local only: _ai/ is gitignored). These are
# read AT REQUEST TIME, so tuning
# them needs only a server restart; deleting either line falls back to the same
# defaults, defined in that module. NOT session config parameters, deliberately:
# they are operator-screen behaviour, not experimental design, so they must not
# show up in the admin's session-config view or the experimental record.
#
# THE STALL THRESHOLDS ARE PER PHASE, NOT ONE NUMBER (Julian, 2026-08-13,
# change_requests_round2 item 6). There used to be a single
# DASHBOARD_STALL_SECONDS covering the whole flow, which is the
# collapsed-distinction rule in CLAUDE.md applied to a threshold: "too long" on
# the consent page and "too long" reading the instructions are different
# durations by an order of magnitude, and one number cannot be both. Set it low
# enough to catch a stuck consent page and every reader trips it; set it high
# enough for the instructions and nobody stuck at entry is ever flagged.
#
# Each phase below is its own line, tuned independently. The amber row treatment
# is unchanged — only which number decides it. A PHASE IS AN APP: the line for
# app `x` is DASHBOARD_STALL_SECONDS_<X UPPERCASED>, so an app a study adds gets
# its own threshold by adding a line with its name (main's line keeps its legacy
# name, TASK). An app with no line here falls back to
# DASHBOARD_STALL_SECONDS_DEFAULT.
DASHBOARD_STALL_SECONDS_BEFORE = 60    # entry block (startpage, consent, ID, tab-monitor)
DASHBOARD_STALL_SECONDS_INTRO = 480    # instructions + quiz, whole intro app
# TASK: 180s per ROUND, and this one is a judgement call rather than Julian's
# number — recorded here because he asked to be told what I picked. Reasoning:
# the task page is a single decision in this template's Stag Hunt, which takes
# seconds, and a session runs num_experimental_rounds of them back to back; the
# operator's question during the task is "has someone stopped?", so the
# threshold wants to be short enough that one stalled round is visible while the
# room is still working. 3 minutes is roughly an order of magnitude above a
# considered decision and well below "the participant has gone to sleep". A
# STUDY WITH A LONGER TASK PAGE MUST RAISE THIS — it is per single round, not
# per task block.
DASHBOARD_STALL_SECONDS_TASK = 180
# OUTRO: 300s before being marked complete, also my pick. The outro can contain
# a demographics questionnaire and the lab's IBAN/BIC form — typing bank details
# from a card is genuinely slow, and flagging that as a stall would cry wolf at
# the exact moment the operator wants a quiet screen. 5 minutes is long enough
# for the longest legitimate outro this template ships and short enough to catch
# somebody who has walked away without finishing.
DASHBOARD_STALL_SECONDS_OUTRO = 300
# Fallback for any app not named above (an app a study added without its own
# line, or an unplaced one). Deliberately the old global value, so a study that
# never touches these lines behaves as before.
DASHBOARD_STALL_SECONDS_DEFAULT = 300
DASHBOARD_POLL_SECONDS = 2      # dashboard refresh; 2s is a floor, enforced server-side
# Grace before a finisher with no recorded "Back to Prolific" click is flagged
# ("no return click" pill). A completer reading their receipt has legitimately
# not clicked yet — a pill that fired the moment Results loads would fire for
# everybody briefly and train the operator to ignore it. Prolific-redirect
# sessions only; the pill never exists in the lab (nothing to click through).
DASHBOARD_RETURN_GRACE_SECONDS = 90

# --- static asset version ----------------------------------------------------
# Appended as ?v=... to every CSS/JS href so a redeploy is never served a stale
# cached asset. BUMP THIS ON EVERY CHANGE to a file under _static/ (add, edit,
# rename OR remove), AND re-record the manifest with
# `python scripts/prelaunch_check.py --stamp-assets`. The re-stamp is the step
# that gets forgotten (it did, 2026-08-15 → found 2026-08-17); it is now held by
# scripts/tests/asset_manifest_test.py, which goes red on a stale manifest, and
# by prelaunch_check itself at launch. Each app exposes this as C.STATIC_VERSION,
# which is what the templates read.
# 14 -> 15 on 2026-08-15: the logo files were renamed (see INSTITUTION_NAME
# below).
# 15 -> 16 on 2026-08-17: the notification tier ladder (base.css, tabmonitor.css,
# global.js, quiz.js, template.html) — see .claude/decisions/styling_and_ui.md.
# 16 -> 17 on 2026-08-18: the room entry gate's own `.room-gate` class in
# base.css (centre the welcome content instead of foot-anchoring its button).
# NOTE: `_templates/room_welcome.html` links base.css DIRECTLY and carries no
# `?v=`, so this bump does NOT refresh that one page — it is the css_bundle
# pages that pick it up. The gate relies on a fresh fetch of base.css instead.
# 17 -> 18 on 2026-08-18: the room gate regained its styled `Welcome` header
# (eyebrow + title), and `.room-gate` in base.css moved the upper centring margin
# onto that header so the header+copy+button stay centred as a group. base.css
# and _templates/room_welcome.html both changed; same NOTE as 17 applies — the
# gate's own <link> carries no `?v=`, so verify it by fetching the rendered page.
# 18 -> 19 on 2026-08-18: `_static/global/js/device_capture.js` comments renamed
# the session flags they name (`device_capture` -> `telemetry_device_capture`,
# `allowed_devices` -> `prolific_allowed_devices`) in the session-config key
# family rename — a comment-only edit to a file under `_static/`, but the asset
# manifest hashes file bytes, so the version is bumped and the manifest re-stamped
# like any other `_static/` change. See .claude/decisions/settings_and_parameters.md, 'Session-config keys are
# named family-first'.
# 19 -> 20 on 2026-08-18: NEW file `_static/global/js/focus_trace.js` (the passive
# per-page focus trace, ported net-new from exp_pilots alongside the untouched tab
# monitor), plus its conditional include in main/game.html. Adding a file under
# `_static/` bumps the version and re-stamps the manifest like any other change.
# See .claude/decisions/screening_and_integrity.md, 'Passive focus trace ported alongside the tab monitor'.
# 20 -> 21 on 2026-08-21: TWO participant-visible CSS changes in the same day.
# (a) the new `.closing-instruction` component in base.css, which centres the
# "click the button below" sentence on BOTH endings (it rendered flush left on
# the results page); (b) the button-row ORDER RULE in base.css, which puts the
# primary action in the rightmost slot — the online quiz rendered
# `[Next] [Re-read the instructions]` and read as an offer to leave the quiz.
# `_static/global/html/template.html` gained the specimen for (a). Both are
# pure-CSS fixes served from a `?v=`-stamped URL, so WITHOUT this bump a
# returning participant's cached base.css keeps the broken layout and nothing
# anywhere reports it. See .claude/decisions/participant_flow.md and
# .claude/decisions/styling_and_ui.md for the two entries.
# 21 -> 22 on 2026-09-08: the AI-bot-detection build adds files under _static/ —
# `_static/global/js/dot_bi.js` and `_static/global/js/telemetry_capture.js`,
# the 15 vendored DOT-BI variants + LICENSE + ATTRIBUTION under
# `_static/global/img/dot_bi/`, and new components in base.css (the `.hp-decoy`
# decoy concealment and the `.dotbi-*` progressive-enhancement / challenge
# styles). All are served from `?v=`-stamped URLs, so without this bump a
# returning participant's cached bundle would miss them. Re-stamped with
# `python scripts/prelaunch_check.py --stamp-assets`. See .claude/decisions/screening_and_integrity.md.
# 23 -> 24 on 2026-11-05: global.js's Enter handler leaves a control with its own
# Enter action alone (the results accordion no longer sends someone to Prolific). A
# returning participant's cached global.js would keep the old handler. See .claude/decisions/styling_and_ui.md,
# 'Enter belongs to the focused control'.
# 24 -> 25 on 2026-11-18: comment-only edits in base.css, tabmonitor.css,
# screen_lock.js and tab_monitor.js (the decision log moved to
# .claude/DECISIONS.md). The manifest hashes file bytes, so bumped and re-stamped
# as for 19.
# 25 -> 26 on 2026-11-18: comment-only edits in the same four files, repointing
# them at the topic files the decision log was split into (.claude/decisions/).
# Bumped and re-stamped as for 19.
# 26 -> 27 on 2026-12-02: the DOT-BI image box is reserved before the GIF loads
# (base.css `.dotbi-image` aspect-ratio + placeholder fill) so the page no longer
# jumps ~130-190px when it arrives; dot_bi.js comment updated for the inline
# reveal in before/dot_bi.html. See .claude/decisions/screening_and_integrity.md.
# 27 -> 28 on 2026-12-03: global.js blurs a focused number field on wheel so
# scrolling no longer changes its value. See .claude/decisions/styling_and_ui.md.
# 28 -> 29 on 2026-12-03: base.css gap above Continue on the DOT-BI page.
# 29 -> 30 on 2026-12-03: the server-side round clock (page_clock.js, the round
# top bar and the reload note in base.css). See
# .claude/decisions/task_and_treatments.md.
# 30 -> 31 on 2026-12-03: the instructions header is the shared top bar
# (.card-topbar: "Instructions" left, "Page N of M" right) and the tab-monitor
# agreement's statement list (base.css, instructions.css). See
# .claude/decisions/styling_and_ui.md.
# 31 -> 32 on 2026-12-06 (branch port-device-overlay): the shared blocking
# overlay (blockov.css, blockov.js, blockov.html), linked from css_bundle.html,
# and its specimen in template.html. See .claude/decisions/screening_and_integrity.md.
# 31 -> 32 on 2026-12-06 (main, in parallel): quiz.css .quiz-wrong, the line
# under a wrongly answered item (the quiz_show_wrong tester switch), and a
# comment in slider.css. See .claude/decisions/quiz_and_instructions.md.
# 32 -> 33 on 2026-12-06: the device-lock page (device_lock_page.html). See
# .claude/decisions/entry_and_identity.md.
# 33 -> 34 on 2026-12-06: tab_monitor.js sends the page index with every focus
# loss (a stale tab's report is not counted). See
# .claude/decisions/screening_and_integrity.md.
# 34 -> 35 on 2026-12-06: slider_elicit.js places the value by touch (tap,
# sideways drag; a vertical swipe scrolls). See
# .claude/decisions/task_and_treatments.md.
# 35 -> 36 on 2026-12-06: the two branches above merged. Both had used 32 for
# different files, so the merged tree takes a number above both and is
# re-stamped once.
# 36 -> 37 on 2026-12-06: the device-lock overlay's way out (blockov.html gains
# an optional one-button POST form; device_lock_page.html passes it). See
# .claude/decisions/entry_and_identity.md.
# 37 -> 38 on 2026-12-06: global.js openPopupModal/closePopupModal toggle
# `.is-visible` on a takeover, so a tier-3 popup opened through the ladder (the
# "Preview the takeover" specimen) actually shows. See
# .claude/decisions/styling_and_ui.md.
# 38 -> 39 on 2026-12-06: AI detection iteration 1 (new _static/aidetection/
# agentwatch.js + pagewatch.js; css_bundle.html gains the one include line).
# See aidetection/README.md.
# 39 -> 40 on 2026-12-07: results.css, the receipt's 1px row dividers removed
# (the 2px line above Total stays). See .claude/decisions/styling_and_ui.md.
# 40 -> 41 on 2026-12-07: AI detection iteration 2 (new _static/aidetection/
# pagetrace.js; pagewatch.js writes its final snapshot into the POST again;
# agentwatch.js header). See aidetection/README.md.
# 41 -> 42 on 2026-12-07: tab_monitor.js arms itself without the agreement
# when the server sends js_vars.TAB_MONITOR_ARMED (the lab: record-only,
# invisible, aidetection/labrecord.py). See aidetection/README.md.
# 42 -> 43 on 2026-12-07: the SCREEN RECORDER (AI detection iteration 3): new
# _static/aidetection/screenrec.js replaces tab_monitor.js, focus_trace.js and
# agentwatch.js (all three deleted); global.js turns a POST-result page's
# history entry into a GET (a reload never re-posts); tabmonitor.css
# comment. See aidetection/README.md, "The screen recorder".
# 43 -> 44 on 2026-12-07: the INPUT TRACER (AI detection iteration 4): new
# _static/aidetection/inputtrace.js replaces pagewatch.js, pagetrace.js and
# global/js/telemetry_capture.js (all three deleted); screenrec.js carries the
# shared transport (AIDStream) and the page watch's window details. See
# aidetection/README.md, "The input tracer".
STATIC_VERSION = '44'

# --- whose study this is ------------------------------------------------------
# THE ONE PLACE A COPIED STUDY NAMES ITS INSTITUTION IN PROSE (Julian,
# 2026-08-15). Rebranding a copied template is meant to be two image files plus
# this line, and nothing else — see "Rebranding a copied study" in .claude/reference/editing_a_study.md.
#
# WHAT READS IT: participant-facing COPY that names the institution, which today
# is the consent page's privacy sentence. Each app re-exports it as
# `C.INSTITUTION_NAME`, the same pattern STATIC_VERSION uses, so templates read
# it from page context.
#
# WHAT DELIBERATELY DOES NOT READ IT: the two logo partials
# (`_static/global/html/logo_section.html`, `welcome_header.html`). They are
# also included by `_templates/room_welcome.html`, which oTree renders with a
# context of ONLY `has_participant_label_file` — no session, no config, no `C`
# — so a constant referenced there would render on every participant page and
# break the lab's front door. Their alt text is generic and the institution is
# carried by the IMAGE. That asymmetry is the reason this comment exists.
#
# THE ARTICLE IS PART OF THE VALUE ("the University of Amsterdam", but "MIT"),
# because the sentence that uses it cannot know which one your name takes. Write
# whichever reads correctly after "researchers at ...".
INSTITUTION_NAME = 'the University of Amsterdam'

# --- treatment cells (PLACEHOLDER) -------------------------------------------
# THE TREATMENT CELLS A PARTICIPANT CAN BE ASSIGNED TO. Shipped as a two-cell
# PLACEHOLDER ('row' / 'column') for a study that has no real treatments yet —
# swap in your own here, in this one place. This is a CODE constant, not a
# session-config parameter, deliberately: the cells are part of the experimental
# design, fixed for a study, not something to vary per session (the same reason
# NUM_ROUNDS is fixed at import).
#
# WHAT IS REAL, AND WHAT IS PLACEHOLDER. The cells above are the placeholder; the
# MECHANISM that consumes them — balance-on-arrival, assigned at the first
# instructions page, permanent and race-safe per session — is real and lives in
# `before/treatment_assignment.py`. A copied study changes THIS list and keeps
# that mechanism. Assignment MOVED from session creation to arrival on
# 2026-08-18 (see .claude/decisions/task_and_treatments.md): a cell is now spent only by a participant who
# actually reached the study, not by anyone who abandoned at consent or was
# turned away by the device gate.
TREATMENT_CELLS = ['row', 'column']


SESSION_CONFIG_DEFAULTS = dict(
    # THE ORDER OF THIS DICT IS THE ORDER OF THE ADMIN'S SESSION-CONFIG FORM.
    # oTree renders SESSION_CONFIG_DEFAULTS in INSERTION ORDER and gives that form
    # no section headings at all, so the ONLY grouping available to us is the
    # order of the keys plus a shared naming prefix per family. The keys are laid
    # out here in contiguous, prefix-named families — payment_*, quiz_*,
    # display_*, collect_outro_*, telemetry_*, build_*, tab_monitor*, prolific_* —
    # with the handful of genuinely top-level keys unprefixed at the top. Renamed
    # into these families 2026-08-18 while the template has NO live studies; the
    # same rename later would be a schema change across running sessions. Keep a
    # new key inside its family and give it the family prefix, or the form's only
    # structure silently rots.

    # oTree's built-in per-config description (shown on the demo page).
    doc="",

    # =========================================================================
    # RECRUITMENT
    # =========================================================================
    # Which recruitment profile this session runs under. The profile is a named
    # bundle of the module flags below (see RECRUITMENT_PROFILES); at import it
    # is resolved into explicit per-config keys, so every flag a profile
    # governs ends up visible on the session config itself.
    recruitment=DEFAULT_RECRUITMENT,

    # The lab session number typed in the oTree Lab Launcher (217, 217b, test),
    # empty when not used. Exported as session.config.lab_session; nothing in the
    # study reads it. Short text, never a number: see docs/CODEBOOK.md, "Lab session
    # number". Unprefixed and up here so a lab operator sees it near the top of
    # the create-session form without moving any other key.
    lab_session=os.environ.get('OTREE_LAB_SESSION', ''),

    # SCREEN LOCK: participant pages feel like a screen, not a website. No
    # selecting text outside fields, no text cursor, no dragging images, no
    # right-click menu; every control and field works as normal. ON BY DEFAULT;
    # set screen_lock=False on a config, or untick it when creating a session, to
    # turn it off. Then the script is not loaded and nothing is left changed. A
    # session created before this key existed reads as OFF. An exception to
    # "every flag ships OFF": it is no study module and gates nothing. See
    # .claude/decisions/styling_and_ui.md, "The screen lock". Text a participant must copy takes the
    # class `selectable` (base.css).
    screen_lock=True,

    # =========================================================================
    # PILOT FEEDBACK  (axis 3 — independent of study type and DEBUG)
    # =========================================================================
    # Show the free-text feedback page at the end of the study. On for a pilot
    # or a friend test, off for the real run.
    pilot_feedback=PILOT_FEEDBACK,

    # =========================================================================
    # BOT-DETECTION OFF-SWITCH  (axis 4 — independent of study type and DEBUG)
    # =========================================================================
    # ARMS the active bot-detection ejectors (the welcome decoy honeypot and the
    # DOT-BI gate). SHIPS ARMED, on purpose: the safe default is the one that
    # ships. Set it False ONLY to run our own AI bot testers through a study
    # (including in study mode) without ejecting them — the ejectors still RUN
    # and RECORD their verdict, they just do not screen anyone out. A disarmed
    # launch FAILS the prelaunch check LOUDLY, overridable only by the explicit
    # ALLOW_DISARMED_BOT_DETECTION=1 acknowledgement (see _prelaunch_problems).
    # NOT in any recruitment profile — it is its own axis. Read at the point of
    # use through common.cfg (missing => armed, the safe direction). Disarming
    # does NOT touch the no-JS neutral return (a JS-capability fact, not a bot
    # signal) or the record-only bucket-B measures.
    bot_detection_armed=BOT_DETECTION_ARMED,

    # =========================================================================
    # GAME AND DESIGN
    # =========================================================================
    # Structural quantities of the experiment itself: round counts and any
    # stimulus/treatment quantities a study adds.
    # NUM_ROUNDS is fixed at import from this value (the MAX). A config may set
    # it LOWER to run fewer rounds, never higher.
    num_experimental_rounds=5,
    # THE ROUND CLOCK (core/page_clock.py, 2026-12-03). Each game round's task
    # page has a time limit, held by the SERVER: it starts once the page is on
    # screen, and a reload or reopened link continues it ("You already opened
    # this round. The clock kept running."). At 0:00 the page submits itself;
    # a round whose time ran out while the page was closed is stored as a
    # time-out. 0 = untimed (no countdown, nothing recorded). Read through
    # common.cfg, so a session created before the key gets this default.
    round_time_limit_s=120,
    # Seconds the reload note stays on screen before it closes itself (it has
    # an OK button too). 0 = it stays until OK is pressed.
    round_clock_note_s=5,

    # =========================================================================
    # CONSENT
    # =========================================================================
    # Whether the consent page asks an EXPLICIT question — a required, unticked
    # "I consent / I do not consent" radio, with the no-consent answer routed
    # to its own ending (exit code -1) — or states that continuing to the next
    # page IS consent (implicit consent; nothing to decline, no -1 path).
    #
    # THIS IS AN ETHICS DECISION, NOT A PLATFORM ONE. It used to be decided by
    # `prolific_completion_redirects`, which conflated "we hold a completion
    # code to send them back with" and "consent must be an affirmative act" —
    # two things that have nothing to do with each other (.claude/decisions/participant_flow.md,
    # 2026-08-14). The default is ON: explicit consent is the safer footing,
    # and a study must OPT OUT of asking. The lab profile resolves it OFF —
    # implicit consent by continuing, because there is an experimenter in the
    # room, which preserves exactly the pre-split behaviour of both shipped
    # profiles.
    #
    # Mechanics live in `before.welcome.get_form_fields` (the radio exists only
    # under this flag) and `before._declined_consent` (the no-consent routing).
    # A frozen session created before this flag existed reads it as OFF
    # (common.flag's missing-module rule) — the predeploy frozen-config audit
    # names the missing key, and the fix is to recreate the session.
    explicit_consent=True,

    # Session length quoted on the consent page. Left unprefixed: it is a
    # top-level fact about the study, not a payment or display module — though it
    # only reaches the participant when display_before_show_duration_and_fee is
    # on (see the DISPLAY block).
    expected_duration_minutes=30,

    # =========================================================================
    # PAYMENT AND INCENTIVES  (payment_*)
    # =========================================================================
    # Everything money: base/show-up pay, bonuses and how many rounds are paid,
    # then the two oTree built-ins (currency conversion and participation fee) at
    # the BOTTOM of the block so they sit visually inside payment while keeping
    # their built-in names.
    payment_show_up=2.5,          # show-up fee quoted on consent and paid at the end
    payment_num_rewarded=2,       # how many rounds are randomly selected for payment
    payment_quiz_bonus=5,         # bonus for passing the quiz on the first attempt
    real_world_currency_per_point=1.00,  # oTree currency conversion rate
    # ZERO, AND HELD THERE BY A BOOT GUARD (core/fee_guard.py). oTree adds this ON
    # TOP of participant.payoff on the admin Payments page
    # (payoff_plus_participation_fee) — a second payment channel. It does NOT
    # reach the CSV export, so it is invisible in the data and visible only
    # where somebody reads off what to pay. This template keeps ONE ledger: the
    # base is `payment_show_up` above, which
    # outro.compute_final_payoff folds into participant.payoff with the bonus, so
    # the admin figure equals the amount actually owed. A non-zero value here
    # splits that across two numbers and REFUSES THE BOOT.
    participation_fee=0.00,      # oTree's built-in participation fee — keep 0

    # =========================================================================
    # QUIZ AND COMPREHENSION  (quiz_*)
    # =========================================================================
    # Quiz behaviour: how many wrong attempts count as "failed" (the threshold
    # the integrity and re-read machinery reacts to), the online disqualification
    # rule and the lab re-read pass that are the two consequences of crossing it,
    # and whether answers are validated at all (quiz_verify — a DEBUG loosening,
    # last in this block).
    #
    # THE SAME NUMBER MEANS TWO DIFFERENT THINGS, BY STUDY TYPE. It is one
    # counter (participant.comprehension_failed_attempts, incremented in intro.quiz.
    # error_message) and one threshold, deliberately the same value in both
    # study types — what differs is the CONSEQUENCE of crossing it:
    #   * ONLINE (prolific): the point of EJECTION. quiz_comprehension_dq is on, so
    #     crossing it flags the participant, records exit code -2 and sends them
    #     to the ending and back to Prolific with prolific_dq_code.
    #   * IN THE LAB: the point at which the study STARTS HELPING. Nobody is
    #     ejected and attempts are never capped — the participant is sitting in
    #     the room, has been promised the show-up fee, and there is an
    #     experimenter to ask. Crossing it opens the one-time re-read offer
    #     (quiz_reread) and, once that is spent or if the module is off, the
    #     dismissible "raise your hand" notice; at TWICE the threshold that
    #     notice also names how many attempts they have made. Nothing is
    #     recorded beyond the counter, which is the point: at analysis time
    #     `comprehension_failed_attempts >= quiz_comprehension_max_failures` is the SAME predicate
    #     the online rule ejects on, so "failed comprehension" means one thing
    #     across both study types. (Failing already costs payment_quiz_bonus, which is
    #     paid only when comprehension_failed_attempts == 0.)
    # See docs/CODEBOOK.md (and _ai/lab_comprehension_proposal.md, local only:
    # _ai/ is gitignored, so it is not in a copied study).
    quiz_comprehension_max_failures=3,   # wrong attempts that count as failing the quiz
    # The ONLINE consequence of crossing the threshold: disqualify, record exit
    # code -2 and route to the ending. Mutually exclusive in practice with
    # quiz_reread (the lab rule) — and NOT supported in a lab session at all,
    # for which see the TAB MONITOR / integrity note below; scripts/prelaunch_check.py
    # fails a lab config that turns it on.
    #
    # IT LIVES WITH THE THRESHOLD IT ACTS ON AND THE OTHER HALF OF THE SAME
    # DECISION (moved 2026-08-13, Julian). It used to sit in the integrity block
    # BETWEEN `tab_monitor` and tab_monitor's own thresholds, purely by accretion
    # — which read, in the admin's session-config form, as though it were one of
    # them. It is not: it is what quiz_comprehension_max_failures does online, and
    # the choice a study makes here is quiz_reread vs this.
    quiz_comprehension_dq=False,         # disqualify past quiz_comprehension_max_failures
    # Lab re-read pass: on first crossing the failure threshold, offer ONE
    # return through the instructions (intro round 2). After it is used, further
    # failures show a dismissible "raise your hand" notice — no disqualification.
    # Mutually exclusive in practice with quiz_comprehension_dq (the online rule).
    # Turning it OFF in a lab session is allowed and no longer leaves the
    # participant without help: the experimenter notice is keyed on the
    # threshold and the study type, not on this module.
    quiz_reread=False,              # offer a one-time instructions re-read on failure
    # quiz_verify=False lets you click straight through the quiz without
    # answering. It is a DEBUG loosening: honoured ONLY while DEBUG is on
    # (OTREE_PRODUCTION unset) — in production validation always runs, so a
    # leftover False cannot weaken a real launch (prelaunch flags it too).
    quiz_verify=True,
    # quiz_show_wrong=True: a TESTER SWITCH (TESTER_SWITCHES below). After a
    # failed attempt, each wrongly answered item carries "This answer is not
    # correct." on that attempt's re-render; the right answer is never shown and
    # nothing else about the quiz changes (questions, attempts, pass rule, re-read
    # pass). For a test phase, so testers can report which item tripped them; it
    # works in production on purpose, which is why it is a tester switch and not
    # a DEBUG loosening like quiz_verify. Off for the real study: the error then
    # names no question. Read at the point of use (intro.show_wrong_answers via
    # common.cfg), so a session frozen before the key reads False and turning it
    # off leaves nothing changed. The prelaunch check fails while a config has it
    # on, unless ALLOW_QUIZ_SHOW_WRONG=1. See .claude/decisions/quiz_and_instructions.md.
    quiz_show_wrong=False,

    # =========================================================================
    # DISPLAY  (display_*)
    # =========================================================================
    # Whether the consent page states the study's LENGTH and FEE ("This study
    # takes about 30 minutes. You will receive a payment of ... plus any
    # additional earnings"). Shipped OFF (Julian, 2026-08-11): the sentence is
    # not wanted by default and is the only place `expected_duration_minutes`
    # and `payment_show_up` reach the participant. It stays behind this flag
    # rather than being deleted because the next study's ethics text may REQUIRE
    # the fee to be stated, and that must not need a template edit.
    display_before_show_duration_and_fee=False,

    # =========================================================================
    # COLLECT — OUTRO FORMS  (collect_outro_*)
    # =========================================================================
    # Which end-of-study forms are shown to a completer: the demographics
    # questionnaire and the lab's IBAN/BIC bank-details page. Prefixed
    # collect_outro_ because both are outro pages, and grouping them keeps the
    # two payout/data-collection switches together.
    collect_outro_demographics=False,     # explicit demographics questionnaire (outro)
    collect_outro_bank_details=False,     # lab-style IBAN/BIC/SEPA payment collection

    # =========================================================================
    # TELEMETRY — MEASUREMENT  (telemetry_*)
    # =========================================================================
    # Data captured about the participant/session beyond the task responses:
    # passive time-on-page and device/screen capture. (No error capture module
    # exists yet; it would belong here.)
    telemetry_passive_capture=False,          # passive hidden-field measurement on the page form
    telemetry_device_capture=False,           # capture device / screen info at entry
    # PASSIVE FOCUS TRACE — per-page MEASUREMENT of how many times the page lost
    # focus / was hidden and the total ms it spent that way. NET-NEW capability
    # ported from exp_pilots (focus_trace_*). It is a SEPARATE OBSERVER from the
    # tab monitor above (tab_monitor*): the tab monitor ENFORCES (counts long
    # departures on monitored pages and disqualifies at a threshold); this only
    # MEASURES (counts EVERY departure on a page carrying its hidden inputs,
    # never disqualifies, never touches a tab-monitor variable). A participant
    # can carry a positive trace with zero tab-monitor violations. Since
    # 2026-12-07 derived on the server from the screen recorder's stream of the
    # task page (aidetection/screenrec.focus_trace; focus_trace.js is gone)
    # into the focus_trace_* fields on main.Player (main/__init__.py). See .claude/decisions/screening_and_integrity.md and
    # docs/CODEBOOK.md §2a.
    telemetry_focus_trace=False,              # passive per-page focus/unfocused-time trace
    # BEHAVIOUR CAPTURE on the WELCOME and QUIZ pages only (bucket B / measure B3
    # of the bot-detection spec, §D). Raw passive behaviour (keystrokes, paste,
    # mouse, scroll, tab-blur, timing) per page, the Mission Possible tracker
    # field family, into participant.telemetry_welcome /
    # participant.telemetry_quiz. Since AI detection iteration 4 (2026-12-07)
    # RECORDED BY THE INPUT TRACER (_static/aidetection/inputtrace.js; this key
    # is its compat alias for these two pages: aidetection/config.py,
    # 'input_tracer'; ALONE, i.e. in a session frozen before input_tracer, it
    # runs the tracer on these two pages only; both profiles now also set
    # input_tracer, every page) and the JSON blob DERIVED from its stream at the page's
    # POST, key for key what the deleted telemetry_capture.js wrote
    # (aidetection/inputtrace.telemetry_blob). It NEVER ejects and NEVER derives anything live
    # — the AI-likelihood flags are computed EX-POST in
    # scripts/format_session_data.py. Recorded EVERYWHERE (both profiles resolve
    # it ON, including the lab), and it keeps recording even when the
    # bot_detection off-switch is on. Only these two pages carry it; task pages
    # differ per study and are a study's own choice (cf. telemetry_focus_trace).
    telemetry_behaviour_capture=False,

    # =========================================================================
    # BUILD  (build_*)
    # =========================================================================
    # The asset version, MIRRORED here from the module-level STATIC_VERSION so
    # the admin's config view still shows what a session ran with. Templates do
    # NOT read this copy — they read C.STATIC_VERSION, which comes from the
    # deployed CODE. A session config is frozen at creation, so a template
    # reading `session.config.build_static_version` 500s for every in-flight
    # participant of a study that adds the parameter later (measured; see
    # scripts/tests/frozen_config_test.py), and a cache-busting token should follow the
    # build anyway, not the session.
    build_static_version=STATIC_VERSION,

    # WHICH BUILD THIS SESSION WAS CREATED ON — frozen at creation like every
    # config value, and NOT truth: it answers exactly one question, "what was
    # current when this session was made". Its name carries that; it is
    # deliberately not called `build`. What a PARTICIPANT actually ran is
    # stamped on the participant, on arrival (`participant.build_sha`), because
    # a session can outlive several deploys.
    #
    # A DICT, NOT A STRING, DELIBERATELY. oTree turns every bool/int/float/str
    # config value into an EDITABLE TEXT BOX on the create-session screen
    # (otree/session.py: custom_editable_fields), and provenance an operator can
    # retype is not provenance. Do not "simplify" this to the SHA string.
    #
    # READ IT WITH `common.build_at_creation`, NEVER `common.cfg` — the safe
    # accessor would fall back to the value on this line, i.e. the build running
    # right now, and so INVENT a creation build for a session created before the
    # key existed. That trap is the whole reason the raw reader exists; see its
    # docstring, and scripts/tests/frozen_config_test.py, which fails if anyone
    # routes this key through cfg.
    build_at_creation=buildinfo.config_stamp(),

    # =========================================================================
    # INTEGRITY — TAB MONITOR  (tab_monitor*)
    # =========================================================================
    # Enforcement: the tab-switch monitor and its thresholds (which only matter
    # when the module is on). The other integrity module, `quiz_comprehension_dq`,
    # is declared with the comprehension threshold it acts on, in the QUIZ block.
    #
    # NEITHER MAY ENFORCE IN A LAB SESSION (Julian, 2026-08-12; tab monitor
    # refined 2026-12-07). scripts/prelaunch_check.py FAILS on a lab config
    # with quiz_comprehension_dq on, and on one whose tab monitor could
    # ENFORCE. The tab monitor itself is ON in the lab profile since
    # 2026-12-07, RECORD-ONLY and invisible (no agreement page, no overlay,
    # nobody removed; aidetection/triggers.py's lab cap enforces it in code): the lab
    # is where we learn how often humans trip it. What follows is why it may
    # never enforce there.
    # The reason is conceptual, not technical: in the lab, a participant who
    # does not consent or does not pass the comprehension check simply cannot do
    # the study — and that essentially never happens, because people know what
    # they signed up for when they come to the lab. There is nothing for a
    # disqualification to accomplish that the experimenter in the room does not
    # already handle.
    # The mechanical consequence, which is why the pre-launch check exists
    # rather than a comment on its own: a disqualified participant is not a
    # completer (outro.is_completer), so they skip Demographics — the page that
    # collects the lab's IBAN/BIC — and the payment summary, and land on an
    # ending with no redirect (lab has prolific_completion_redirects off). That is a
    # participant stranded at a machine with no record of where to send their
    # fee. The lab's comprehension rule is the re-read pass plus the
    # experimenter notice; see quiz_comprehension_max_failures above.
    #
    # KNOWN ANNOYANCE (candidate future option — documented, deliberately not
    # solved): when TESTING a prolific-configured study these modules, plus
    # device capture, can get in the way — the tab monitor will disqualify YOU
    # for tabbing away to inspect the app, and comprehension disqualification
    # blocks a clickthrough after two wrong quiz submissions. If that bites
    # often, a later testing switch could relax tab_monitor, telemetry_device_capture
    # and quiz_comprehension_dq as well — as a DEBUG-gated read-time override like
    # quiz_verify, NEVER by editing the resolved study values (see the
    # guarantee on resolve_recruitment_profile).
    # COVERAGE AND THE PHASE ASYMMETRY (Julian, 2026-08-13): with the module
    # on, EVERY page after the agreement screen is monitored by default
    # (core/participant_tab_monitor.py) — but the consequence differs by phase,
    # deliberately: violations EJECT during the instructions, quiz and task (the
    # pages the agreement protects), and are RECORDED ONLY during the outro (the
    # task is over and the data collected; ejecting a completer over their
    # bank-details page would cost a real participant for no benefit). Outro
    # violations land in their own column, tab_monitor_focus_loss_count_outro. Full why:
    # the comment block above common.derive_tab_monitor_flag.
    # SINCE 2026-12-07 the monitor is the screen recorder's TAB TRIGGER
    # (aidetection/screenrec.py + triggers.py): ONLY A HIDDEN TAB past the
    # threshold is a violation (Julian: a focus loss with the tab visible, a
    # side panel, a second screen, feeds the record-only side-panel trigger);
    # armed by "I agree" (the server's stage stamp). Its LEVEL follows these
    # keys (on = 'remove': warn, remove at the max; tab_record_only = 'record')
    # unless `trigger_tab` names one ('off' / 'record' / 'warn' / 'remove';
    # 'warn' never removes). The threshold is the same in the lab, so lab and
    # Prolific counts are comparable.
    tab_monitor=False,              # tab-switch monitor (the tab trigger)
    tab_monitor_max_violations=2,   # disqualify on the Nth recorded tab-away (intro/main only)
    tab_monitor_threshold_ms=4000,  # continuous away-time (tab hidden) that counts as a violation
    tab_monitor_overlay_delay_ms=400,  # grace before the warning overlay appears

    # =========================================================================
    # INTEGRITY — BOT DETECTION  (bot_detection; the OFF-SWITCH is the axis above)
    # =========================================================================
    # The MODULE on/off flag for the ACTIVE bot-detection ejectors (bucket A of
    # _ai/ai_bot_detection_spec.md): the welcome decoy honeypot (A1) and the
    # DOT-BI visual gate (A2). Off by default like every module; the prolific
    # profile turns it on and the lab profile leaves it off (bucket A is
    # Prolific-only and inert & invisible in the lab). Read via raw common.flag,
    # so a session created before the module existed reads it as OFF.
    #
    # THREE FLAGS, THREE JOBS — do not collapse them:
    #   * bot_detection        — is the module present for this session (here);
    #   * bot_detection_armed   — does a trip EJECT (the 4th axis, at the top);
    #   * settings.DEBUG        — deliberately ABSENT from the arming predicate.
    # The verdict-recording bucket-B measures (results checkbox, welcome/quiz
    # telemetry) are separate and record regardless of this flag.
    bot_detection=False,

    # =========================================================================
    # PROLIFIC  —  LAST, AND EVERY KEY HERE IS PREFIXED `prolific_`
    # =========================================================================
    # Every Prolific-filed parameter, together at the end (Julian, 2026-08-13).
    # Two things make this block worth keeping contiguous:
    #
    #   * THE ORDER OF THIS DICT IS THE ORDER OF THE ADMIN'S SESSION-CONFIG
    #     FORM. oTree renders SESSION_CONFIG_DEFAULTS in INSERTION ORDER, and it
    #     gives that form no section headings at all — so a contiguous block plus
    #     the shared `prolific_` prefix is the ONLY grouping available to us.
    #     Anything filed here is out of the way of somebody configuring a lab
    #     session, and anything a lab session does need is above.
    #   * THE PREFIX IS THE OTHER HALF OF THAT. A key named `cc_code` reads as
    #     general machinery; `prolific_cc_code` says who it belongs to at the
    #     point of use, in a template, in an export header and in this form.
    #     Renamed 2026-08-13 while the template has NO live studies — the same
    #     rename later would be a schema change across running sessions.
    #
    # WHAT IS NOT HERE, deliberately: `recruitment` itself (the axis, not a
    # Prolific parameter). `prolific_allowed_devices` IS here now — but only for
    # the naming family, NOT because it is Prolific-specific; read its own note
    # below, which preserves the older "not a Prolific parameter" argument.
    #
    # The study's ENTRY URL is configured on Prolific's side (see
    # docs/running_on_prolific.md); the completion codes below are created in
    # the Prolific study UI and pasted per config — the prelaunch banner flags
    # any REPLACE_* placeholder that survives to launch.
    prolific_capture_participant_id=False,  # capture the Prolific ID at entry
    prolific_completion_redirects=False,    # send them back with a completion code

    # =========================================================================
    # THE DEVICE ALLOW-LIST  (prolific_allowed_devices)
    # =========================================================================
    # MOVED INTO THE `prolific_` NAMING FAMILY 2026-08-18 (Julian), for
    # form-navigation reasons ONLY: the admin session-config form has no section
    # headings, so a key's family is carried entirely by its prefix and its
    # position, and this key now sits with the other `prolific_` keys at the
    # bottom of the form. See .claude/decisions/settings_and_parameters.md, 'The device allow-list joins the
    # prolific_ naming family'.
    #
    # THE OLD RATIONALE, PRESERVED AS A SUPERSEDED NOTE (do not act on it — the
    # naming decision above overrode it, deliberately). The key was previously
    # filed OUTSIDE the Prolific block, in its own ENTRY section, on the argument
    # that it is "NOT a Prolific parameter": the gate is decided from the entry
    # request in EVERY study type, it is deliberately absent from both
    # recruitment profiles, and a lab study may narrow it too. THAT BEHAVIOUR IS
    # UNCHANGED — the move is a rename and a reposition, nothing else. In
    # particular the key is STILL not part of any recruitment profile: choosing
    # the prolific study type must never start screening devices out on its own,
    # and `prolific_allowed_devices` remains absent from RECRUITMENT_PROFILES so
    # it falls through to this baseline (all four types = no gate). The `prolific_`
    # prefix is a form-grouping label here, not a claim that the gate only
    # applies online.
    #
    # DEVICE ALLOW-LIST — which device types may take part. A study STATES the
    # devices it accepts ('phone', 'tablet', 'computer', 'unknown'); anything
    # else is screened out at entry and held on the consent page's index, where
    # it is served before/screened_out.html instead.
    #
    # READ "THE DEVICE CHECK" IN .claude/reference/entry_and_identity.md BEFORE NARROWING THIS. It is the
    # reference for what the check actually inspects (the entry request's
    # User-Agent, and nothing else — no screen size, no touch, nothing
    # client-side), what the four types mean, why there is no 'laptop' type and
    # cannot be one, the fifth NO-DECISION state and its asymmetry, the soft
    # wall, worked config examples, and the honest limits. It is deliberately
    # not repeated here: two copies of a rule this subtle would drift.
    #
    # THE DEFAULT IS ALL FOUR = THE GATE IS OFF, and that safety property is
    # deliberate: with everything permitted the check has NO participant-visible
    # effect whatsoever (telemetry_device_capture still RECORDS the type as measurement;
    # it never blocks anyone). A comma-separated string is accepted as well as a
    # list, e.g. prolific_allowed_devices='computer'.
    prolific_allowed_devices=['phone', 'tablet', 'computer', 'unknown'],

    # THE DEVICE LOCK AFTER CONSENT (core/devicelock.py, 2026-12-06). The entry
    # check above stops an excluded device at the door and, by design, never
    # touches a participant once consent is submitted. With this on, a device
    # the allow-list excludes that turns up AFTER consent (the study link
    # reopened on a phone, say) gets a "Please continue on the device you
    # started on" overlay page instead of the study page, GET and POST; nothing
    # is ended or screened out, and the allowed device continues at once.
    # SHIPPED ON because it only acts through the allow-list: with all four
    # types allowed (the default above) it never blocks anyone. Read with
    # common.flag, so a session created before this key runs without it.
    # See .claude/reference/entry_and_identity.md, "The device lock after consent".
    prolific_device_lock=True,

    # WHERE A SCREENED-OUT PARTICIPANT IS SENT: a Prolific completion URL
    # carrying `prolific_device_code`, built by
    # common.prolific_screenout_return_url from that ONE key. There is no
    # separate URL setting any more — a URL that embeds a code, plus a code key,
    # is one value in two places, and they drift.
    #
    # THIS REVERSES the codeless screen-out exit (.claude/decisions/participant_flow.md, and the old
    # rationale is preserved there rather than deleted). A Prolific
    # REQUEST_RETURN code PROMPTS the participant to return the submission and
    # frees the place; the bare researcher URL left it in limbo instead.
    # SHAPED LIKE A REAL CODE ON PURPOSE: `REASON-XXXXXX`, a semantic prefix
    # plus six random alphanumerics. The placeholder teaches the convention to
    # whoever replaces it — readable in a Prolific submission list, unguessable
    # by a participant. Replace the XXXXXX with six RANDOM characters, not a
    # short number: the completion code is the one that can AUTO-APPROVE a
    # payment on Prolific, so a guessable one is somebody else's money.
    prolific_cc_code='COMP-XXXXXX_REPLACE',            # completed
    prolific_noconsent_code='NOCONS-XXXXXX_REPLACE',   # declined consent
    prolific_dq_quiz_code='DQ-QUIZ-XXXXXX_REPLACE',    # comprehension DQ
    prolific_dq_tab_code='DQ-TAB-XXXXXX_REPLACE',      # tab-monitor DQ
    # THE DEVICE SCREEN-OUT NOW CARRIES A CODE TOO, and this REVERSES the
    # earlier codeless decision — see .claude/decisions/participant_flow.md, 'Every ending population
    # gets its own completion code'. A Prolific REQUEST_RETURN code actively
    # PROMPTS the participant to return the submission, which frees the place;
    # the bare researcher URL it replaces left the submission sitting in limbo.
    prolific_device_code='DEVICE-XXXXXX_REPLACE',      # device screen-out, and the device-lock way out (-10)
    # THE TWO NEUTRAL BOT-DETECTION RETURN CODES. Both are asked-to-return, no
    # penalty (NOT a DQ code): the welcome decoy and a wrong DOT-BI answer share
    # `prolific_bot_return_code` (-5, split by bot_detection_cause in the data),
    # and a no-JavaScript DOT-BI participant gets `prolific_nojs_code` (-6). Both
    # are REQUEST_RETURN codes — they prompt the participant to return the
    # submission, freeing the place — and both are owed to a Prolific participant
    # even without completion redirects (a bot-detected participant has no
    # experimenter), so _prelaunch_problems guards them in the prolific branch.
    prolific_bot_return_code='RETURN-XXXXXX_REPLACE',  # bot-detection return (-5)
    prolific_nojs_code='NOJS-XXXXXX_REPLACE',          # no-JavaScript return (-6)
    # NB: no screened-out code. See PROLIFIC_CODE_PLACEHOLDERS above.
    # AI DETECTION (aidetection/): every key of the one settings block, all OFF.
    # A config overrides only what it changes, e.g. **aidetection_config.AGENT_TEST.
    **aidetection_config.flat_defaults(),
)


def resolve_recruitment_profile(config):
    """Bake a config's recruitment profile into explicit flag values.

    Mutates and returns `config`. For every key the chosen profile governs, the
    profile's value is written into the config UNLESS the config already set that
    key explicitly (an explicit per-config value always wins). The result is a
    config dict that states, in full, exactly what the session will run with —
    which is what the admin session-configuration view displays.

    GUARANTEE — testing never mutates the real study parameters. This
    resolution writes STUDY-TYPE values only. Debug/testing loosenings are a
    SEPARATE OVERRIDE LAYER that sits on top: they are consulted at the point
    of use (settings.DEBUG from the environment, plus DEBUG-gated keys like
    quiz_verify) and never rewrite the resolved lab/prolific values here or
    anywhere else. Turning the testing switch off — setting OTREE_PRODUCTION=1,
    or quiz_verify back to True — therefore returns every gate to exactly the
    real study behaviour, with nothing left changed behind it. Keep it that
    way: a future testing switch must also override at read time, never edit
    the resolved config.
    """
    profile_name = config.get('recruitment', DEFAULT_RECRUITMENT)
    bundle = RECRUITMENT_PROFILES.get(profile_name)
    if bundle is None:
        hint = (
            " The 'testing' profile was removed: clickthrough loosenings are "
            "the DEBUG axis (OTREE_PRODUCTION unset + quiz_verify=False), not "
            "a study type." if profile_name == 'testing' else ""
        )
        raise ValueError(
            f"Unknown recruitment profile {profile_name!r}. "
            f"Choose one of: {', '.join(sorted(RECRUITMENT_PROFILES))}.{hint}"
        )
    config.setdefault('recruitment', profile_name)
    for key, value in bundle.items():
        # Only fill keys the config did not set explicitly (precedence rule 1).
        if key not in config:
            config[key] = value
    return config


# Example session configs. Each names its recruitment profile explicitly; the
# resolution pass below turns that into a full, visible set of flags.
SESSION_CONFIGS = [
    # Clickthrough config: a real study type (lab) with the loosenings set
    # EXPLICITLY per config — there is no 'testing' study type. quiz_verify
    # is honoured only under DEBUG, so this config cannot weaken production.
    dict(
        name='test',
        display_name="Test (clickthrough; loosenings live under DEBUG)",
        app_sequence=['before', 'intro', 'main', 'outro'],
        num_demo_participants=10,
        recruitment='lab',
        quiz_verify=False,           # DEBUG-only loosening: click through the quiz
        collect_outro_bank_details=False,  # skip payment/demographics forms when clicking through
        collect_outro_demographics=False,
        pilot_feedback=True,         # exercise the pilot feedback page too
        num_experimental_rounds=3,   # short for quick testing
    ),
    dict(
        name='lab',
        display_name="Lab session (CREED)",
        app_sequence=['before', 'intro', 'main', 'outro'],
        num_demo_participants=10,
        recruitment='lab',
    ),
    dict(
        name='prolific',
        display_name="Prolific (online)",
        app_sequence=['before', 'intro', 'main', 'outro'],
        num_demo_participants=100,
        recruitment='prolific',
        # prolific_cc_code / prolific_noconsent_code / prolific_dq_code default to REPLACE_* placeholders;
        # paste the real codes from your Prolific study before launch.
    ),
]

# Resolve every config's profile into explicit flags AT IMPORT (see the module
# header). After this, each entry in SESSION_CONFIGS carries the full set of
# module flags it will run with.
for _config in SESSION_CONFIGS:
    resolve_recruitment_profile(_config)

# AI DETECTION BOOT CHECK: every page named in an `ai_*_pages` subset is a real
# page of that config's apps, so a typo stops the server instead of silently
# watching no page (aidetection/config.py, check_page_subsets).
aidetection_config.check_page_subsets(SESSION_CONFIGS, os.path.dirname(os.path.abspath(__file__)))

# NAME THE RUNNING BUILD ON THE CREATE-SESSION SCREEN, also at import. oTree
# renders a config's `doc` read-only there (and rejects REST attempts to modify
# it — it is in oTree's NON_EDITABLE_FIELDS), so this is where an operator can
# see which build they are about to create a session ON, before clicking.
#
# APPENDS to whatever the config already said, so a study's own description
# survives. `doc` renders through `|safe`, i.e. UNESCAPED — every value
# interpolated into it is escaped at the construction site in
# `buildinfo.doc_html`, which is where the reasoning and the test pointer live.
# Set on each CONFIG rather than on SESSION_CONFIG_DEFAULTS so a forked study
# that gives one config its own `doc` keeps both halves.
for _config in SESSION_CONFIGS:
    _config['doc'] = buildinfo.doc_html(_config.get('doc', ''))


# --- participant fields ------------------------------------------------------
PARTICIPANT_FIELDS = [
    'temp_data',            # scratch storage for any participant-specific data
    'payoff_vector',        # all payoff-relevant values across rounds/apps
    'comprehension_failed_attempts',      # number of wrong quiz submissions (comprehension)
    'treatment_group',      # treatment cell, assigned ON ARRIVAL at intro ('' until then)
    'exit_code',            # numeric outcome (see EXIT_CODES); init 0 = abandoned
    'participant_id_external',  # external recruitment ID (e.g. Prolific), if captured
    'stage_timestamps',     # dict {stage_name: epoch_seconds} filled as the flow advances
    'participant_extra',    # free JSON bucket for future/ad-hoc fields (see codebook)
    'tab_monitor_disqualified',   # tab-monitor authoritative disqualification flag
    'tab_monitor_focus_loss_count',     # tab-monitor violations while ejection applied (intro+main)
    'tab_monitor_focus_loss_count_outro',  # tab-monitor violations in the outro: recorded, NEVER eject
    'tab_monitor_focus_event_ids',      # tab-monitor seen event ids (server-side dedup)
    'tab_monitor_focus_events',         # per-event detail: {page, region, ts} for each counted loss
    'tab_monitor_focus_losses_missed_at_least',  # AT-LEAST evidence of events that never reached us
    'tab_monitor_flag',     # READER-FACING verdict: ''|observed|warned|disqualified
    'tab_monitor_where',    # where those observations were: task|questionnaire|both|not-monitored
    'comprehension_disqualified',  # comprehension-DQ authoritative flag
    'comprehension_reread_used',    # lab: the one-time re-read pass was taken
    'device_info',          # dict of captured device/screen info, if enabled
    'screenout_active',     # entry device gate removed them before consent
    'screenout_cleared',    # a screen-out was LIFTED (they switched device)
    'consent_submitted',    # the consent page was submitted (the gate's boundary)
    'device_lock_switched',     # device lock: the browser changed after consent
    'device_lock_block_count',  # device lock: requests answered with the overlay
    'build_sha',            # build provenance: the commit this participant ARRIVED on ('' = never arrived)
    'build_number',         # build provenance: that build's number (None = never arrived)
    # --- BOT DETECTION (family `bot_`; honeypots keep the `honeypot_*_failed`
    #     grouping so they eyeball as a block in the export). All are PARTICIPANT
    #     fields (one row per person, next to exit_code), read with .vars.get /
    #     field_maybe_none, never bare. See _ai/ai_bot_detection_spec.md §4 and
    #     the CODEBOOK bot-detection tier. ---
    'honeypot_welcome_failed',   # welcome decoy honeypot: 0 clean/never-reached, 1 tripped (A1)
    'honeypot_results_failed',   # results checkbox honeypot: default 10 on reaching Results, 0 when the box is ticked; 0 also = never reached (B1)
    'bot_dotbi_passed',          # DOT-BI gate: None not shown/reached, True passed, False wrong answer (A2)
    'bot_dotbi_answer',          # DOT-BI: the number the participant submitted ('' default)
    'bot_dotbi_ms',              # DOT-BI: client ms to answer (None until answered)
    'bot_dotbi_attempts',        # DOT-BI: graded attempts (0 default; 0 or 1, up to 2 with aidetection's dotbi_retry)
    'bot_detection_cause',       # which ejector fired: 'honeypot_welcome' | 'dot_bi' | '' (splits the -5 population)
    'bot_flag',                  # READER-FACING derived verdict: '' | 'flag' | 'screened' (derive_bot_flag)
    'telemetry_welcome',         # raw behaviour-capture JSON blob from the welcome page (B3; '' if not measured)
    'telemetry_quiz',            # raw behaviour-capture JSON blob from the quiz page (B3; '' if not measured)
    *aidetection_config.PARTICIPANT_FIELDS,  # AI detection (aidetection/config.py); blank unless switched on
]
# Description of PARTICIPANT_FIELDS:
# - temp_data: Temporary storage for any participant-specific data during the session.
# - payoff_vector: A list storing all payoff-relevant values across all rounds and apps.
# - comprehension_failed_attempts: Counts the number of times a participant answers the quiz incorrectly.
# - treatment_group: The treatment cell (see TREATMENT_CELLS). Assigned ON
#   ARRIVAL at the intro instructions page (intro.instructing), NOT at session
#   creation — so a participant who abandons at consent or is screened out by the
#   device gate never takes a cell. Initialised to '' at creation
#   (before.creating_session -> treatment_assignment.init_unassigned) so the
#   column is never blank; '' means "created but never reached the study".
#   Balance-on-arrival, permanent, race-safe: see before/treatment_assignment.py.
# - exit_code: Numeric outcome; see EXIT_CODES. Initialised to 0 (abandoned) so
#   no export row is ever blank; set to 1 on a clean finish or a negative reason.
# - participant_id_external: External platform participant id (Prolific etc.).
# - stage_timestamps: {stage: epoch_seconds}; when the participant cleared a stage.
# - participant_extra: A JSON-able dict reserved for future use (repurpose
#   convention in docs/CODEBOOK.md — never rename in place).
# - tab_monitor_disqualified / tab_monitor_focus_loss_count / tab_monitor_focus_event_ids: tab monitor
#   state. tab_monitor_focus_loss_count counts ONLY the ejecting phases (intro + main) —
#   crossing tab_monitor_max_violations there disqualifies.
# - tab_monitor_focus_loss_count_outro: violations AFTER the task (outro pages), recorded
#   only — never a disqualification, whatever the count. Its own column so an
#   analyst can tell a completed-with-violations participant from a
#   nearly-ejected one (see common._apply_focus_loss and docs/CODEBOOK.md).
# - tab_monitor_focus_events: one {page, region, ts} record per COUNTED focus loss. `page`
#   is the SERVER's own participant._current_page_name, never the client's
#   reported pathname — the client half of the monitor is the half a participant
#   can edit, and a field an analyst trusts must not be attacker-controlled.
#   This is what lets tab_monitor_where name the pages instead of the region.
# - tab_monitor_focus_losses_missed_at_least: evidence that events were LOST before reaching
#   the server, from comparing the client's own running total against ours. It is
#   an AT-LEAST, not a count — 4 against 2 means at least two were lost, possibly
#   more — so it is a maximum, never a sum, and must never be totalled across
#   participants as if it were a number of events. 0 means no evidence of loss,
#   NOT proof that nothing was lost (see docs/CODEBOOK.md).
# - tab_monitor_flag / tab_monitor_where: the READER-FACING pair, derived from
#   the three raw columns above by common.derive_tab_monitor_flag — what to DO
#   ('' | observed | warned | disqualified, most severe wins) and WHERE to look
#   (task | questionnaire | task+questionnaire | not-monitored). They replace
#   nothing: the counts remain the datum, and these are a reading of them for
#   somebody who has not read the codebook. `where` carries 'not-monitored'
#   because the flag's empty value would otherwise mean both "watched and
#   clean" and "never watched" — every lab session being the latter.
# - comprehension_disqualified: set when a participant fails the quiz too often.
# - comprehension_reread_used: True once a lab participant enters the second
#   instructions pass (quiz_reread module). Consumed on entry, not on offer.
# - device_info: captured device/screen dict when telemetry_device_capture is on.
# - screenout_active: True while the entry device gate (prolific_allowed_devices) is holding
#   the participant on the consent page's index with exit_code -4, shown
#   before/screened_out.html instead of consent. Authoritative flag, and NOT
#   write-once: the wall is soft, so a pre-consent request from an accepted
#   device clears it again (see before._apply_device_gate).
# - screenout_cleared: True once a screen-out has EVER been lifted for this
#   participant, and it stays True even if they are later screened again. This
#   is the column that makes device switching findable in the export without
#   parsing the audit history in participant_extra['screenout_history'].
# - build_sha / build_number: BUILD PROVENANCE — which deployed code this
#   participant actually ran. Stamped ON ARRIVAL from the RUNTIME build, at the
#   same call that takes the treatment cell
#   (before/treatment_assignment.assign_on_arrival), NOT at session creation: a
#   session can outlive several deploys, so a creation-time stamp would claim
#   every participant ran the creation-time build. Initialised BLANK at creation
#   ('' / None) so the columns are never missing, and blank therefore means
#   "created but never arrived" — the same convention as treatment_group's ''.
#   'unstamped' (buildinfo.UNSTAMPED_SHA) means they DID arrive, on a build
#   carrying no BUILD_INFO.json: a real answer, not a failure, and the normal
#   one in local development. See core/buildinfo.py and docs/CODEBOOK.md.
# - consent_submitted: True once the consent page has been SUBMITTED (consenting
#   or not). The device gate's boundary: past it the check never applies again.
#   A durable fact rather than a page index, because indices move when the page
#   sequence does and the gate must answer on requests for any page.
# - device_lock_switched / device_lock_block_count: the DEVICE LOCK AFTER
#   CONSENT (core/devicelock.py). Seeded False / 0. device_lock_switched is True
#   once a usable User-Agent after consent differed from the first usable one
#   (the log is participant_extra['device_lock_log']); device_lock_block_count
#   counts page requests answered with the "continue on the device you started
#   on" overlay. Neither is a removal: exit_code and the screenout_* fields are
#   never touched by the lock.
# - honeypot_welcome_failed: welcome decoy verdict. Init 0; set to the
#   distinctive 1 ONLY when the decoy is engaged. 0 means "clean OR never
#   reached", NOT "confirmed human" — cross-check exit_code.
# - honeypot_results_failed: results-stage checkbox verdict, recorded over the
#   live socket (it is a LIVE field on the terminal Results page, not a form
#   field — see outro.results_live_method). THE DEFAULT IS THE TRIP: init 0
#   (never reached Results), set to the distinctive 10 when the participant
#   REACHES Results, and cleared to 0 only when they TICK "Completed" (a pushed
#   compliance signal). So 10 = a completer who did not tick / had no JS; 0 =
#   complied OR never reached (disambiguate with exit_code). Record-only, never
#   ejects. See CODEBOOK.
# - bot_dotbi_passed / bot_dotbi_answer / bot_dotbi_ms / bot_dotbi_attempts:
#   the DOT-BI visual gate's record. bot_dotbi_passed is NULLABLE on purpose —
#   None = not shown/never reached, True = solved, False = wrong answer (a
#   definite ejection when armed). Read with field_maybe_none. The answer/ms are
#   the submitted number and the client time; attempts counts graded submissions
#   (0 or 1 — a wrong answer is a hard stop, never a retry loop).
# - bot_detection_cause: which active ejector fired for this participant —
#   'honeypot_welcome' or 'dot_bi', '' otherwise. It is what keeps the two -5
#   (bot_return) populations apart in the export (the device-gate screenout_cause
#   shape). Set by common.set_bot_return.
# - bot_flag: the READER-FACING derived verdict, mirroring tab_monitor_flag —
#   '' (nothing), 'flag' (a record-only bot signal is present), 'screened' (a
#   bucket-A ejector actually removed them). Derived in ONE place
#   (common.derive_bot_flag) from the raw columns above; the raw columns stay the
#   datum, this is a reading of them.
# - telemetry_welcome / telemetry_quiz: the RAW behaviour-capture JSON blob from
#   the welcome and quiz pages (measure B3). Stored verbatim, never derived live;
#   the AI-likelihood flags are computed EX-POST by
#   scripts/format_session_data.py, which then blanks these in the analysis-ready
#   export (the raw JSON stays in the raw oTree export). Blank means "not
#   measured" (no JS, or the module off), never "clean".

SESSION_FIELDS = []

# ISO-639 code, e.g. de, fr, ja, ko, zh-hans
LANGUAGE_CODE = 'en'
# e.g. EUR, GBP, CNY, JPY
REAL_WORLD_CURRENCY_CODE = 'EUR'
USE_POINTS = False

# ONE PAYMENT LEDGER (J1, Julian 2026-08-13). oTree's per-round player.payoff
# is NOT used: the game records each round in its own field
# (main.Player.round_payoff), the template pays from participant.payoff_vector,
# and oTree's participant.payoff is written ONCE — from `earned`, when the
# results page computes payment (outro.compute_final_payoff) — so the admin
# Payments page shows exactly the figure the participant was shown. With this
# False, the per-round payoff column is omitted from the export entirely
# (deliberately ABSENT, not silently empty — see the payment-record note in
# docs/CODEBOOK.md; no data is lost, every round is in payoff_vector).
#
# WHAT THIS FLAG DOES NOT DO (exp_pilots review, 2026-08-14). It ALSO makes
# oTree's own player.payoff setter raise (otree/models/player.py:41-46) — but
# that is not enforcement, it is a participant-facing crash. The raise happens
# inside a request, so a build carrying such a write, deployed over live
# sessions (oTree has no migrations), is a DEAD PAGE for whoever is mid-round.
# The actual guard is `payoff_guard.assert_no_player_payoff_writes()`, called
# at boot from `before/__init__.py`: the build refuses to start instead.
#
# Flip this back to True only together with a decision about which ledger is
# the record, or the two-numbers disagreement this removed comes straight back
# — and note that flipping it does NOT retire the boot guard, whose job is the
# ledger, not the raise.
AUTO_TABULATE_PAYOFFS = False

DEMO_PAGE_INTRO_HTML = """ """

INSTALLED_APPS = ['otree']

# Do NOT set DEBUG here: oTree derives it from the OTREE_PRODUCTION env var
# (unset -> DEBUG on), and a hardcoded value here would override that even in
# production. Debug-only features (testing skip buttons, quiz solutions in the
# browser) are gated on settings.DEBUG.

# This room exists on the computers in the CREED large lab as a desktop shortcut
# 'Chrome to experiment Room' or 'Chrome to Large Lab experiment Server (Giorgia)'.
# start.sh reuses this room's already-bound session rather than creating a new
# one per boot (which would strand in-progress participants).
ROOMS = [
    dict(
        name='study',
        display_name='Study Session',
        # THE ROOM WELCOME GATE, STYLED. oTree 6 serves an interstitial on every
        # room entry (a GET without `welcome_page_ok=1`), and its stock template
        # is bare framework markup — the FIRST thing a participant sees looking
        # like different software from the study behind it. `welcome_page` takes
        # a template path (otree/room.py; rendered at
        # otree/views/participant.py:291), so we serve our own styled copy.
        # STYLING ONLY: the page's behaviour is oTree's, verbatim. The template's
        # own header explains what may and may not be changed there, including
        # why it links base.css directly and therefore carries no `?v=`
        # cache-buster — this render has no page context to read
        # C.STATIC_VERSION from, so bump-and-refresh does not reach this one file.
        welcome_page='_templates/room_welcome.html',
    ),
]

# --- credentials / database (runs out of the box) ----------------------------
# Admin credentials from environment, with dev fallbacks so the template runs
# locally with no setup. Set real values via env in production.
ADMIN_USERNAME = os.environ.get('OTREE_ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.environ.get('OTREE_ADMIN_PASSWORD', 'admin')

# Postgres only when DB_NAME is set; otherwise fall back to a local SQLite file
# so a fresh clone runs with `otree devserver` immediately. NB oTree 6 never reads
# DATABASES (it picks the database from DATABASE_URL alone). The Postgres dict is
# kept identical to the one the lab block at the end of this file builds, so the
# block changes no resolved value (scripts/tests/creed_lab_block_test.py).
if os.environ.get('DB_NAME'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ['DB_NAME'],
            'USER': os.environ.get('DB_USER', ''),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.path.join(os.path.dirname(os.path.abspath(__file__)), 'db.sqlite3'),
        }
    }

# Dev SECRET_KEY fallback; override via env in production.
SECRET_KEY = os.environ.get('OTREE_SECRET_KEY', 'dev-secret-key-change-me')


# =============================================================================
# PRE-LAUNCH GUARD
# =============================================================================
# Printed on every start. Compares the live config against what a real launch
# requires and prints a loud banner if anything is still a testing/placeholder
# value. It is advisory (it never blocks a dev session) but impossible to miss.
# (DEBUG itself is defined at the top of this file — it is one of the three
# axes; the env derivation must never be overridden with a hardcoded value.)


# TESTER SWITCHES: the ONE list of session-config keys that testers may turn on
# (or off) in a real, production-mode run, and that a real launch must not
# carry by accident. Each is a REMINDER, not a ban: the prelaunch check fails
# while any config holds the testing value, and the named ALLOW_* variable in
# the launch environment waives it, printing a waiver line instead, so a
# deliberate test-phase launch names the waiver in its record. Why one list and
# not one hand-written block per switch: .claude/decisions/settings_and_parameters.md
# ("Tester switches are one registry").
#
# A switch belongs here when it (1) works in production, so DEBUG cannot catch
# it the way it catches quiz_verify=False, and (2) changes what a participant
# sees or what can screen them out, so a forgotten one would quietly change the
# real study. A study-design choice (screen_lock, pilot_feedback for a pilot)
# does not belong here: a launch with it is not a mistake.
#
# Fields: key (the session-config key), launch_value (what a real launch must
# have; also what a config without the key reads), waiver_env (the ALLOW_*
# variable), must_be (the "MUST BE ..." text) and waiver (the printed line when
# waived; {configs} is replaced with the config names). A fork adds its own
# testing-phase switches here; nothing else needs to change.
TESTER_SWITCHES = (
    dict(
        key='bot_detection_armed',
        launch_value=True,
        waiver_env='ALLOW_DISARMED_BOT_DETECTION',
        must_be=('True — a disarmed launch ships the bot-detection ejectors OFF '
                 '(no welcome-decoy / DOT-BI screen-out). If this is a '
                 'deliberate bot-testing launch, acknowledge it explicitly by '
                 'setting ALLOW_DISARMED_BOT_DETECTION=1 in the launch '
                 'environment; otherwise arm it (the shipped default)'),
        waiver=('[prelaunch] WAIVER: bot-detection ejectors DISARMED for '
                'config(s) {configs} — acknowledged via '
                'ALLOW_DISARMED_BOT_DETECTION=1. The active ejectors will NOT '
                'screen anyone out (deliberate: this is a bot-testing launch).'),
    ),
    dict(
        key='quiz_show_wrong',
        launch_value=False,
        waiver_env='ALLOW_QUIZ_SHOW_WRONG',
        must_be=('False — quiz_show_wrong marks each wrongly answered quiz '
                 'item, which is test-phase feedback, not the real study. Turn '
                 'it off, or, for a deliberate test-phase launch, set '
                 'ALLOW_QUIZ_SHOW_WRONG=1 in the launch environment'),
        waiver=('[prelaunch] WAIVER: quiz wrong-answer marking ON for config(s) '
                '{configs} — acknowledged via ALLOW_QUIZ_SHOW_WRONG=1. Failed '
                'quiz attempts will show which items were wrong (deliberate: '
                'this is a test-phase launch).'),
    ),
    dict(
        # AI DETECTION (aidetection/config.py): 'allow' tells AI assistants
        # they MAY complete the study (the hidden note and the agreement
        # line). Only for a researcher-run AI test; the Experts study made it
        # a boot hard stop, here it joins the template's one registry.
        key='ai_notice_mode',
        launch_value='forbid',
        waiver_env='ALLOW_AI_NOTICE_ALLOW',
        must_be=("'forbid' — ai_notice_mode='allow' tells AI assistants they "
                 'may complete the study, which only a researcher-run AI test '
                 "may do. Set it back to 'forbid', or, for a deliberate AI-test "
                 'launch, set ALLOW_AI_NOTICE_ALLOW=1 in the launch environment'),
        waiver=('[prelaunch] WAIVER: AI notice in ALLOW mode for config(s) '
                '{configs} — acknowledged via ALLOW_AI_NOTICE_ALLOW=1. AI '
                'assistants are told they may complete the study (deliberate: '
                'this is an AI-test launch).'),
    ),
    dict(
        # AI DETECTION (iteration 2; the tab trigger at level 'record',
        # aidetection/triggers.py): True turns every enforcing tab-monitor
        # page record-only (no overlay, nobody removed), for runs of our own
        # AI agents. A real launch with it on
        # silently ships the tab monitor's removal OFF.
        key='tab_record_only',
        launch_value=False,
        waiver_env='ALLOW_TAB_RECORD_ONLY',
        must_be=('False — tab_record_only turns the tab monitor record-only '
                 '(no warning, nobody removed), which is for runs of our own AI '
                 'agents. Turn it off, or, for a deliberate AI-test launch, set '
                 'ALLOW_TAB_RECORD_ONLY=1 in the launch environment'),
        waiver=('[prelaunch] WAIVER: tab monitor RECORD-ONLY for config(s) '
                '{configs} — acknowledged via ALLOW_TAB_RECORD_ONLY=1. Leaving '
                'the tab will not warn or remove anyone (deliberate: this is an '
                'AI-test launch).'),
    ),
)


def _tester_switch(key):
    """The TESTER_SWITCHES entry for `key` (KeyError for an unknown key)."""
    for switch in TESTER_SWITCHES:
        if switch['key'] == key:
            return switch
    raise KeyError(key)


def _tester_switch_waived(switch) -> bool:
    """Is this switch's ALLOW_* waiver set in the environment?

    Deliberately an env var and not a config key: it must read as a decision in
    the launch record ("we ran this on purpose"), never as a silent config
    value somebody could leave set. Read from the environment for the same
    reason OTREE_AUTH_LEVEL is: run the checks in the environment you will
    launch in. Only the exact value '1' waives.
    """
    return os.environ.get(switch['waiver_env']) == '1'


def _tester_switch_configs(switch):
    """Names of configs whose EFFECTIVE value differs from the launch value.

    Effective = SESSION_CONFIG_DEFAULTS merged under the entry, as oTree merges
    them; a key missing from both reads as the launch value. Every config is
    checked, whatever DEBUG and recruitment say, because a testing value in a
    REAL run is the danger whichever study type it is.
    """
    names = []
    for cfg in SESSION_CONFIGS:
        eff = {**SESSION_CONFIG_DEFAULTS, **cfg}
        if eff.get(switch['key'], switch['launch_value']) != switch['launch_value']:
            names.append(cfg['name'])
    return names


def _tester_switch_problems():
    """(label, current, must_be) per config holding a tester switch's testing
    value, for every switch whose waiver is NOT set."""
    problems = []
    for switch in TESTER_SWITCHES:
        if _tester_switch_waived(switch):
            continue
        for cfg in SESSION_CONFIGS:
            if cfg['name'] in _tester_switch_configs(switch):
                eff = {**SESSION_CONFIG_DEFAULTS, **cfg}
                problems.append((f"config {cfg['name']!r} {switch['key']}",
                                 eff.get(switch['key']), switch['must_be']))
    return problems


def _tester_waiver_lines():
    """The acknowledged-waiver lines to print, one per waived switch that some
    config actually uses. Shared by the boot banner and
    scripts/prelaunch_check.py, so each waiver is worded once and named in every
    launch record."""
    lines = []
    for switch in TESTER_SWITCHES:
        configs = _tester_switch_configs(switch)
        if configs and _tester_switch_waived(switch):
            lines.append(switch['waiver'].format(configs=', '.join(configs)))
    return lines


# The bot-detection names, kept as thin views of the registry entry above
# (bot_detection_test.py §7 and the screening decision log name them).
def _allow_disarmed_bot_detection() -> bool:
    """Is ALLOW_DISARMED_BOT_DETECTION=1 set? (TESTER_SWITCHES entry.)"""
    return _tester_switch_waived(_tester_switch('bot_detection_armed'))


def _disarmed_bot_configs():
    """Names of configs shipping the bot-detection ejectors DISARMED."""
    return _tester_switch_configs(_tester_switch('bot_detection_armed'))


def _disarmed_waiver_line():
    """The disarmed-bot waiver line when it applies, else None."""
    switch = _tester_switch('bot_detection_armed')
    configs = _tester_switch_configs(switch)
    if configs and _tester_switch_waived(switch):
        return switch['waiver'].format(configs=', '.join(configs))
    return None


def _prelaunch_problems():
    """Return a list of (label, current, must_be) tuples for anything unsafe."""
    problems = []
    if DEBUG:
        problems.append(('DEBUG (set OTREE_PRODUCTION=1)', True, False))

    # DISARMED BOT DETECTION — a LOUD, OVERRIDABLE hard-stop (§7 of the bot spec).
    # bot_detection_armed ships True; disarming it ships the active ejectors OFF,
    # which is right for a bot-testing run and dangerous for a real one, and the
    # switch is reachable in PRODUCTION (that is the whole point of it), so a
    # disarmed launch must FAIL LOUDLY here — NOT the soft advisory line
    # quiz_verify gets. It is DELIBERATELY OVERRIDABLE: the explicit
    # ALLOW_DISARMED_BOT_DETECTION=1 acknowledgement turns the failure into the
    # printed waiver line (_tester_waiver_lines) and lets the run proceed. This
    # loud-and-overridable behaviour is the INTENDED design — do not soften it to
    # an advisory (a forgotten disarm would then ship a wide-open study) and do
    # not harden it into an unskippable gate (a disarmed study-mode session with
    # AI agents is a thing we must be able to run on purpose). Fires regardless of
    # DEBUG and of recruitment. EVERY TESTER SWITCH FOLLOWS THE SAME RULE: they
    # are one registry (TESTER_SWITCHES above), the disarm its first entry.
    problems.extend(_tester_switch_problems())

    # EXIT_CODE_META parity, and the ASYMMETRY is the point (see the table).
    # A CODE WITH NO META IS FINE — it renders on the documented fallbacks, and
    # that is exactly the promise made to a fork that adds a code without
    # touching the dashboard. Failing here would break that promise.
    # A META ENTRY WITH NO CODE IS A TYPO, and can only be one: it means the code
    # somebody meant to describe is still running on fallbacks while a dead entry
    # sits next to it, looking like it did the job.
    for _name in sorted(set(EXIT_CODE_META) - set(EXIT_CODES)):
        problems.append(
            (f"EXIT_CODE_META[{_name!r}] describes no code in EXIT_CODES",
             'present', 'removed, or the matching EXIT_CODES entry added'))
    # A `kind` outside the three the dashboard knows would be silently treated as
    # premature, which is the right default for an UNKNOWN code but the wrong
    # thing to do with a declared-but-misspelt one.
    for _name, _meta in sorted(EXIT_CODE_META.items()):
        _kind = _meta.get('kind')
        if _kind is not None and _kind not in ('finished', 'premature',
                                               'not_an_ending'):
            problems.append(
                (f"EXIT_CODE_META[{_name!r}]['kind']", _kind,
                 "one of 'finished', 'premature', 'not_an_ending'"))
        _when = _meta.get('when')
        if _when is not None and _when not in ('entry', 'started'):
            problems.append(
                (f"EXIT_CODE_META[{_name!r}]['when']", _when,
                 "'entry', 'started', or absent (absent = unclassified)"))

    for cfg in SESSION_CONFIGS:
        # Check the EFFECTIVE config (defaults + entry), since keys like prolific_cc_code
        # live in SESSION_CONFIG_DEFAULTS and are merged by oTree at runtime.
        eff = {**SESSION_CONFIG_DEFAULTS, **cfg}
        # quiz_verify=False is a DEBUG loosening; it is IGNORED in production,
        # but a config still carrying it at launch is a testing config that
        # should not ship — flag it.
        if not DEBUG and not eff.get('quiz_verify', True):
            problems.append(
                (f"config {cfg['name']!r} quiz_verify", False,
                 'True (False is a DEBUG-only loosening and is ignored in production)'))
        # Placeholder completion codes only matter when the config actually
        # redirects to Prolific.
        # NB three codes, not four: there is deliberately NO screened-out code
        # (see PROLIFIC_CODE_PLACEHOLDERS). Do not add one back here.
        # WHICH CODES ARE OWED, AND BY WHAT. The four ENDING codes are owed by
        # the redirect flag: a study that does not send participants back to
        # Prolific needs none of them. The DEVICE code is owed by the STUDY TYPE
        # itself — a Prolific participant screened out at entry has no
        # experimenter to ask, so the way out is owed whether or not the study
        # uses completion redirects. That asymmetry predates this key (it was
        # the old `prolific_screenout_return_url` rule, and its reasoning is in
        # .claude/decisions/participant_flow.md); it is preserved here rather than quietly lost when the
        # URL setting became a code.
        if eff.get('prolific_completion_redirects'):
            code_keys = PROLIFIC_CODE_KEYS
        elif eff.get('recruitment') == 'prolific':
            # Owed by the STUDY TYPE, not the redirect flag: a Prolific
            # participant screened out or bot-detected at entry has no
            # experimenter to ask, so their way out is owed whether or not the
            # study uses completion redirects. The device screen-out and the two
            # neutral bot-detection returns are all entry-time exits of this kind.
            code_keys = ('prolific_device_code', 'prolific_bot_return_code',
                         'prolific_nojs_code')
        else:
            code_keys = ()
        if code_keys:
            # ITERATES THE ONE LIST. An enumeration copied here would be the
            # trap this template keeps hitting: add a sixth ending, forget this
            # line, and its code ships unguarded while the check reports clean.
            for code_key in code_keys:
                value = eff.get(code_key)
                if is_placeholder(value):
                    problems.append(
                        (f"config {cfg['name']!r} {code_key}", value,
                         'a real Prolific completion code, shaped '
                         'REASON-XXXXXX with six RANDOM characters (this is '
                         'still an unreplaced placeholder)'))
        # NB THE SCREEN-OUT IS NOT A SEPARATE CHECK ANY MORE. It used to have
        # its own branch here, guarding a `prolific_screenout_return_url` that
        # had to be a real URL. That key is gone: the screened-out exit is now
        # `prolific_device_code`, which the loop above already covers along with
        # the other four. One enumeration, five populations — see
        # PROLIFIC_CODE_KEYS.

    return problems


def _check_prelaunch():
    def _axes(c):
        eff = {**SESSION_CONFIG_DEFAULTS, **c}
        return f"{c['name']}={c.get('recruitment')}{'+feedback' if eff.get('pilot_feedback') else ''}"
    profile_line = ', '.join(_axes(c) for c in SESSION_CONFIGS)
    print(f"[prelaunch] DEBUG={DEBUG}  study type/feedback: {profile_line}")
    # THE RUNNING BUILD, AS INFORMATION AND NOTHING ELSE. It is printed next to
    # DEBUG because that is where somebody looks when they ask "what is this
    # server?", and it is deliberately NOT part of `_prelaunch_problems`:
    # provenance is documentation, never a gate (.claude/decisions/build_and_deploy.md, 2026-08-23), so
    # an unstamped build is not a problem here and must never become one. That
    # is also how provenance is turned "off" — a build with no BUILD_INFO.json
    # simply reports unstamped, and nothing anywhere behaves differently.
    print(f"[prelaunch] build: {buildinfo.label()}")
    # The acknowledged tester-switch waivers (a disarm among them), if any —
    # printed whether or not there are other problems, so a deliberate testing
    # value is always named in the record.
    for _waiver in _tester_waiver_lines():
        print(_waiver)
    problems = _prelaunch_problems()
    if not problems:
        print("[prelaunch] CLEAN — no testing/placeholder values detected.")
        return
    bar = "#" * 72
    print(bar)
    print("##  PRE-LAUNCH: the following MUST be fixed before a real launch:")
    for label, current, must_be in problems:
        print(f"##    {label}: currently {current!r}, MUST BE {must_be}")
    print(bar)


_check_prelaunch()

# The block below is the oTree Lab Launcher's own text, pasted verbatim: the launcher
# finds it by its marker line and calls it OUTDATED if one character between the two
# markers differs from its current copy, so do not edit, reflow or annotate inside it.
# Why it is here and how it is tested: .claude/decisions/settings_and_parameters.md,
# "The lab block is the oTree Lab Launcher's current block".
# === oTree lab support (paste at the END of settings.py) ===
# ---------------------------------------------------------------------------
# OTREE LAB SUPPORT: appended by the oTree lab launcher.
# TO REMOVE: delete everything from this banner line to the END of the file.
# Safe to leave in permanently: it does NOTHING unless the launcher sets
# its environment variables at launch. With no lab environment set, every
# override below is skipped and your settings.py behaves exactly as before.
#
# Because Python binds names last, these assignments live at the END of the
# file, so they win over anything the project hardcoded higher up, but only
# while the launcher's variables are present. Each override is guarded by the
# variable it needs, and its comment says in plain language what it redirects
# and why. Everything here only redirects WHERE your program runs (the lab
# machines, the lab database, the lab room and login); it never changes your
# experiment's logic. Unrelated settings such as SECRET_KEY are left untouched.
# ---------------------------------------------------------------------------
import os as _os

# (a) ROOMS + participant_label_file: a lab launch always names the room it
#     opens, so make sure that room exists here. If the launcher also wrote a
#     seat list, point the room at it so the admin gets the per-seat presence
#     board; with no seat list the room is left OPEN (anyone joins). Adds
#     nothing off the lab, where OTREE_LAB_ROOM_NAME is unset.
if _os.environ.get("OTREE_LAB_ROOM_NAME"):
    # The launcher picked the room it will open for this run.
    _lab_room = _os.environ["OTREE_LAB_ROOM_NAME"]

    # ROOMS may not exist yet in this project.
    try:
        ROOMS
    except NameError:
        ROOMS = []

    # Add the room only if the project does not already define it, so a project
    # that has its own room keeps its own settings.
    if not any(r.get("name") == _lab_room for r in ROOMS):
        ROOMS = list(ROOMS) + [dict(name=_lab_room, display_name="oTree lab session")]

    # Point that room at the seat list ONLY when the launcher wrote one (seats).
    # Mutating in place means any other keys the project set on the room survive.
    # With no seat file the room stays open (no participant_label_file).
    if _os.environ.get("OTREE_LAB_LABEL_FILE"):
        for _room in ROOMS:
            if _room.get("name") == _lab_room:
                _room["participant_label_file"] = _os.environ["OTREE_LAB_LABEL_FILE"]

# (b) DATABASES: redirect the project at the lab's PostgreSQL database, rebuilt
#     from the DB_* variables the launcher set. Because it is assigned here at
#     the end of the file it wins even over a DATABASES block the project
#     hardcoded higher up, so a session cannot run against the wrong database.
#     (oTree 6+ actually chooses its database from the DATABASE_URL environment
#     variable, which the launcher also sets, so on that version the lab
#     database is already in force through the environment; this settings-level
#     DATABASES is the same redirect for Django-based oTree versions that read
#     it, and is simply ignored where it is not.)
if _os.environ.get("DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _os.environ["DB_NAME"],
            "USER": _os.environ.get("DB_USER", ""),
            "PASSWORD": _os.environ.get("DB_PASSWORD", ""),
            "HOST": _os.environ.get("DB_HOST", "localhost"),
            "PORT": _os.environ.get("DB_PORT", "5432"),
        }
    }

# (c) ADMIN_USERNAME: oTree reads the admin password from the environment but
#     hardcodes the admin username, so without this line the launcher's admin
#     username box would do nothing. Only fires when the launcher set
#     OTREE_ADMIN_USERNAME; off the lab the project's own username (or oTree's
#     default) is left exactly as it was.
if "OTREE_ADMIN_USERNAME" in _os.environ:
    ADMIN_USERNAME = _os.environ["OTREE_ADMIN_USERNAME"]

# (d) ADMIN_PASSWORD: take the admin password from the launcher, so a password
#     hardcoded in the project cannot lock the experimenter out of the lab
#     dashboard. Only fires when the launcher set OTREE_ADMIN_PASSWORD.
if "OTREE_ADMIN_PASSWORD" in _os.environ:
    ADMIN_PASSWORD = _os.environ["OTREE_ADMIN_PASSWORD"]

# (e) AUTH_LEVEL: the launcher's access level (STUDY puts the whole site behind
#     the admin login for a real session). Overrides any level the project
#     hardcoded. Only fires when the launcher set OTREE_AUTH_LEVEL.
if "OTREE_AUTH_LEVEL" in _os.environ:
    AUTH_LEVEL = _os.environ["OTREE_AUTH_LEVEL"]

# (f) DEBUG / production: re-derive oTree's own production rule from
#     OTREE_PRODUCTION, so a project that hardcoded DEBUG = True cannot ship
#     debug pages and tracebacks in the lab. Only fires when the launcher set
#     OTREE_PRODUCTION (production mode); off the lab, DEBUG is left as it was.
if "OTREE_PRODUCTION" in _os.environ:
    DEBUG = _os.environ.get("OTREE_PRODUCTION") in (None, "", "0")
# === end oTree lab support ===
