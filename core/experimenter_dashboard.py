"""EXPERIMENTER DASHBOARD — a live, read-only, at-a-glance view of a running
session, served IN-PROCESS as extra routes on oTree's own Starlette app.

Import as ``from core import experimenter_dashboard``. Like the other shared
modules in ``core/``, it is importable from the install hook because oTree puts
the project root on ``sys.path`` (see core/__init__.py).

Open it at ``/experimenter_dashboard`` (session list) or
``/experimenter_dashboard/<session_code>`` (the dashboard itself), behind
oTree's OWN admin login.

THE TWO RULES EVERYTHING HERE SERVES
------------------------------------
1. **STRICTLY READ-ONLY.** No handler ever assigns to a model attribute,
   writes a participant var, creates a row, or migrates anything. oTree's
   CommitTransactionMiddleware wraps every request in this app with a
   ``db.commit()`` — which is exactly why nothing here may dirty the session:
   the commit must always have nothing to do.
2. **A BUG HERE BREAKS THE DASHBOARD, NEVER A PARTICIPANT PAGE.** The same
   rule as "instrumentation must never break a page" (CLAUDE.md). Every
   handler is wrapped: an exception renders an error panel (HTTP 200, so the
   middleware has nothing to roll back) instead of propagating; each
   participant ROW is additionally wrapped, so one poisoned row renders as an
   error row instead of killing the whole table. The ONE deliberate exception
   is the auth check: if deciding "is this an operator?" itself fails, the
   answer is DENY (403), never the error panel — fail soft after the login
   gate, fail CLOSED at it.

WHY IN-PROCESS IS ACCEPTABLE, AND ITS ONE REAL COST
---------------------------------------------------
``otree/asgi.py`` builds the Starlette app from ``otree.urls.routes``, a plain
module-level list built by ``get_urlpatterns()`` at import — so a route
appended to that list before ``otree.asgi`` is imported is served exactly like
oTree's own (the same monkeypatch shape as identity.py's duplicate-label
guard, and the same install discipline; see INSTALLING below). The cost:
oTree's CommitTransactionMiddleware serialises requests under a GLOBAL lock,
so a slow dashboard request delays participant pages behind it. Every query
here is therefore a walk of one session's few-hundred rows, nothing more, and
the poll floor (2s, client-side, skip-if-in-flight) keeps the request rate
bounded. Do not add anything per-request that scales past the session.

THE ONE PART OF THIS PAGE THAT WRITES ANYTHING: "DOWNLOAD DATA"
---------------------------------------------------------------
The button at the top right lives in ``data_download.py``, with its own two
routes and its own install. It is a POST that writes files, never database rows,
so rule 1 still holds, and it needs the admin login whatever AUTH_LEVEL says.
This module only puts its button, stylesheet and script on the page, or none of
them with the switch off (``data_columns.DOWNLOAD_DATA_BUTTON``).

AUTH — REUSED, NOT INVENTED
---------------------------
The endpoints subclass ``otree.views.cbv.AdminView`` and reuse its login
cookie check (``_is_logged_in``), the very same mechanism
``url_patterns_from_builtin_module`` arms for oTree's own admin pages.
``_requires_login`` is True under AUTH_LEVEL 'STUDY' **and 'DEMO'** —
deliberately stricter than oTree's SessionMonitor, which demo mode leaves
open. This page shows earnings and per-participant conduct, and the brief is
"never reachable by a participant"; demo mode's convenience is not worth the
hole. With AUTH_LEVEL unset (local dev) there is no login, like the rest of
the admin.

INSTALLING — the identity.py discipline, with ONE deliberate difference
-----------------------------------------------------------------------
The ROUTE-TABLE half of the install lives in ``otree_routes.py``, which is the
one implementation this module and ``health.py`` both call; only the AdminView
auth shape check is this module's own. ``install_dashboard_route()`` is quiet
when ``otree.urls`` is legitimately not importable yet (or is mid-import), and
LOUD — a raise — when the module loaded but ``routes`` / ``AdminView`` are not
the shapes this file was written against, which is version drift. THE
DIFFERENCE FROM IDENTITY: the
call site (end of ``outro/__init__.py``) catches even the drift raise and
logs it instead of failing the boot. identity's guard protects participants
from a 500, so a boot-time failure is the right trade there; this module is
an OPERATOR CONVENIENCE, and no dashboard defect — drift included — may cost
participants their session. A missing dashboard is also self-evident to its
only user (the operator staring at a 404), which a missing identity guard
never was.

ADDING A COLUMN — the extension point, in one place
---------------------------------------------------
Row data is assembled in ``_participant_row``; every key it returns is
shipped verbatim in the /data JSON. To add a column:

  1. compute the value in ``_participant_row`` (marked ADD A COLUMN HERE),
     defensively — a failure must degrade to a blank cell, not a dead row;
  2. add a matching <th> to ``_COLGROUP_HTML`` and a cell renderer branch in
     the page's ``renderRow`` JS (marked ADD A COLUMN HERE (render));
  3. nothing else. The poll loop repaints whatever the row dict carries.

CONFIG — tuneable without touching this file
--------------------------------------------
Read from ``settings.py`` AT REQUEST TIME if present, else these defaults:

  DASHBOARD_STALL_SECONDS_<APP>    — amber after this long, PER APP: <APP> is
                                     the app name uppercased (BEFORE 60, INTRO
                                     480, OUTRO 300; `main` also answers to its
                                     legacy name TASK, 180, per ROUND).
  DASHBOARD_STALL_SECONDS_DEFAULT  (300) — any app without its own line.
                                     See stall_seconds_for_app, and the
                                     timeline section below for why one number
                                     for the whole flow could not be right.
  DASHBOARD_POLL_SECONDS    (default 2)   — poll interval; 2s is also the
                            FLOOR, enforced server-side, whatever settings
                            says. The client skips a tick while the previous
                            request is in flight.
"""

import json
import logging
import re
import time
from html import escape

from core import data_download

logger = logging.getLogger(__name__)

# --- config defaults (see the module docstring; settings.py overrides) -------
DEFAULT_STALL_SECONDS = 300
DEFAULT_POLL_SECONDS = 2
POLL_FLOOR_SECONDS = 2

URL_BASE = '/experimenter_dashboard'

# =============================================================================
# THE TIMELINE IS BUILT PER SESSION, FROM ITS OWN app_sequence (2026-10-02)
# =============================================================================
# One step per app in THIS session's `app_sequence`, in that order, then Done.
# Nothing here lists the template's apps: a study that adds, renames, reorders
# or drops an app gets a correct timeline without editing this file. Until
# 2026-10-02 the steps were a fixed STEP_LABELS dict plus an APP_STEPS map, and
# a fork that added an app and forgot the map got that app's participants
# rendered as "not on the timeline" (or, before that, silently at Entry).
#
# WHAT A STEP IS: an id (the APP NAME, or a split sub-step's id — below), a
# label, and the app it belongs to. The ids are what the row's `step` carries
# and what the page's JS STEPS array holds. Everything that used to derive from
# STEP_LABELS at import now derives from ONE per-session list
# (`session_timeline`) at request time — the header cells, the grid's track
# count, the connector inset and the JS STEPS — so the one-source-of-truth
# discipline is unchanged, just per session (dashboard_test §D6 and
# dashboard_timeline_test assert they agree).
#
# WHAT AN APP MAY DECLARE, all OPTIONAL class constants on its `C`:
#
#   MONITOR_LABEL         the step's header label. Absent -> the raw app name,
#                         deliberately unprettified: a slightly ugly header is a
#                         standing prompt to declare a real one.
#   MONITOR_ROUNDS        how the marker shows the round inside this app:
#                           'fraction' -> "2 of 10"   'number' -> "2"
#                           'hidden'   -> the plain dot
#                         Absent -> 'fraction' when C.NUM_ROUNDS > 1, else
#                         'hidden' (see ROUNDS_DEFAULT below for why).
#   MONITOR_ROUNDS_CONFIG the name of a SESSION-CONFIG key that caps this app's
#                         round count, for an app that runs FEWER rounds than
#                         it imported (main: 'num_experimental_rounds'). The
#                         fraction's total is then min(config value,
#                         C.NUM_ROUNDS) — the same number the participant's own
#                         progress strip shows. Absent -> C.NUM_ROUNDS.
#
# THE AMBER THRESHOLD is per app too, from settings.py:
# DASHBOARD_STALL_SECONDS_<APP NAME UPPERCASED>, else
# DASHBOARD_STALL_SECONDS_DEFAULT (see stall_seconds_for_app).
DONE_STEP = 'done'
DONE_LABEL = 'Done'

# THE ONE HARDCODED SHAPE: SPLITTING AN APP INTO SEVERAL STEPS BY PAGE NAME.
#
# app name -> ordered sub-steps, each (step id, label, page class names).
# The app then occupies one step PER ENTRY instead of one step, and a
# participant is placed by `_current_page_name`. `intro` is the template's one
# split: its instructions and its quiz are two phases an operator watches
# separately, which no app-level fact could tell apart.
#
# TO SPLIT ANOTHER APP: add one entry here, nothing else. E.g. a `main` with a
# practice block before the paid rounds:
#     'main': (('practice', 'Practice', ('PracticeIntro', 'PracticeRound')),
#              ('task', 'Task', ('Decision', 'RoundResults'))),
# Rules, each enforced or warned about:
#   * a page not listed in ANY entry sits on the FIRST sub-step. An unlisted
#     page IS known to be inside this app, so degrading to its first step is a
#     placement, not a guess — but a page added AFTER a later sub-step and not
#     listed here will make the marker appear to move BACKWARDS. List it.
#   * sub-step ids must not collide with an app name or with 'done' /
#     'unmapped' (the launch check warns — note_timeline_problems).
#   * the app's own MONITOR_LABEL is NOT a header (each sub-step has its own);
#     it names the PHASE in the timing pill and the threshold legend, because
#     the threshold is per app, not per sub-step.
# The ids 'instructions' and 'quiz' are also read by the name-bound semantics
# below (the quiz cell, the intro timer, the comprehension-DQ marker), so
# renaming them is a semantic change, not a cosmetic one.
PAGE_SPLIT_STEPS = {
    'intro': (
        ('instructions', 'Instructions', ('instructing',)),
        ('quiz', 'Quiz', ('quiz',)),
    ),
}


def steps_of_app(app) -> tuple:
    """The step ids one app occupies: its split sub-steps, else its own name."""
    split = PAGE_SPLIT_STEPS.get(app)
    return tuple(s[0] for s in split) if split else (app,)


# THE UNRECOGNISED-APP SENTINEL — deliberately NOT one of any timeline's steps.
#
# Until 2026-08-12 an app this module had never heard of fell through the same
# `return 'entry'` as the `before` app, and the two were indistinguishable. They
# are not the same situation: the first app IS the entry block, while an
# unknown app is not known to be anywhere — so reporting the first step is a
# claim, and a wrong one. Kept apart, such a row shows no marker at all and
# says loudly which app it could not place. Since the timeline is now built from
# the session's own app_sequence this should be RARE (a participant whose
# current app is not in their own session's sequence means the stored config
# and the participant disagree), which is exactly why it must stay loud rather
# than be placed somewhere plausible. DO NOT "simplify" this back into a step.
UNMAPPED_STEP = 'unmapped'

# Section name for the timing pill on an unplaced row.
UNMAPPED_SECTION_LABEL = 'Unplaced app'

# ROUND DISPLAY. The default for an app that declares nothing is 'fraction' for
# a multi-round app and 'hidden' for a single-round one: an operator watching a
# multi-round block wants "how far through", and C.NUM_ROUNDS is the only total
# the dashboard can know without being told; "1 of 1" on a single-round app is
# noise. An app whose real count differs from C.NUM_ROUNDS declares
# MONITOR_ROUNDS_CONFIG (or 'number') rather than this file guessing.
ROUNDS_MODES = ('fraction', 'number', 'hidden')

# THE AMBER THRESHOLD IS PER PHASE (Julian, 2026-08-13, round-2 item 6), and a
# phase is an APP (2026-10-02).
#
# One number for the whole flow was a collapsed distinction (CLAUDE.md): "too
# long on the consent page" and "too long reading the instructions" differ by an
# order of magnitude, so a single threshold is necessarily wrong for one of them
# — low enough to catch a stuck entry page and every reader is amber; high
# enough for the instructions and nobody stuck at entry is ever flagged. Both
# failures are silent: the operator just learns to ignore the colour.
#
# The setting for app X is DASHBOARD_STALL_SECONDS_<X.upper()>, else
# DASHBOARD_STALL_SECONDS_DEFAULT. A split app has ONE threshold for all its
# sub-steps (Julian asked for one on INTRO, not on each half).
#
# LEGACY NAME, KEPT WORKING: `main`'s threshold was always called
# DASHBOARD_STALL_SECONDS_TASK, and a study's settings.py may still set it, so
# it is consulted when DASHBOARD_STALL_SECONDS_MAIN is absent. Not a pattern to
# extend: a new app just uses its own name.
LEGACY_STALL_SETTINGS = {'main': 'DASHBOARD_STALL_SECONDS_TASK'}
# Used only when settings.py defines neither the app's own name nor the
# fallback — i.e. deleting every DASHBOARD_STALL_* line still leaves the
# template's apps with the numbers they always had.
FALLBACK_STALL_SECONDS = {
    'before': 60,
    'intro': 480,
    'main': 180,
    'outro': 300,
}

# WHAT THE STALL CLOCK MEASURES, per app — the NAME-BOUND part of the threshold.
# The default for any app is TIME ON THE CURRENT PAGE. Two template apps have a
# phase clock instead, because their thresholds are written for the whole phase
# (see _stall_elapsed): `intro` uses the intro timer (from leaving `before`),
# `outro` counts since the `task_done` stamp `main` writes. Both clocks start
# at a stamp written by the PREVIOUS app, so each is used only when that app
# really is the one immediately before it in this session — otherwise an app
# inserted in between would be billed to this phase and turn rows amber the
# moment they arrive. The value is the app that must precede it.
PHASE_CLOCK_APPS = {
    'intro': 'before',
    'outro': 'main',
}


def _app_constants(app):
    """The app's `C` class, or None. Never raises.

    Plain import (a dict lookup for an app oTree already imported at boot), with
    the old-style `<app>.models` as a fallback — the same two shapes oTree's
    get_models_module accepts, without its per-call disk read.
    """
    import importlib
    for name in (app, f'{app}.models'):
        try:
            c = getattr(importlib.import_module(name), 'C', None)
        except Exception:
            continue
        if c is not None:
            return c
    return None


def _app_rounds(app, c, config):
    """(mode, total, num_rounds) for one app. total is None unless 'fraction'."""
    from core import common
    try:
        num_rounds = int(getattr(c, 'NUM_ROUNDS', 1) or 1)
    except Exception:
        num_rounds = 1
    mode = getattr(c, 'MONITOR_ROUNDS', None)
    if mode is None:
        mode = 'fraction' if num_rounds > 1 else 'hidden'
    elif mode not in ROUNDS_MODES:
        logger.warning('[dashboard] %s.C.MONITOR_ROUNDS=%r is not one of %s; '
                       'showing the round number only', app, mode, ROUNDS_MODES)
        mode = 'number'
    total = None
    if mode == 'fraction':
        total = num_rounds
        key = getattr(c, 'MONITOR_ROUNDS_CONFIG', None)
        if key and config is not None:
            try:
                total = min(int(common.cfg(config, key)), num_rounds)
            except Exception:
                total = num_rounds
    return mode, total, num_rounds


def timeline_for_apps(app_sequence, config=None) -> dict:
    """THE TIMELINE for one app sequence — the single source every derivation
    reads (header, grid, connector, JS STEPS, placement, thresholds, legend).

    Returns dict(steps=[dict(id, label, app)...], apps={app: info}) where
    `steps` ends with Done and `info` carries the app's label, round display,
    stall threshold, stall clock and the names its pill and legend use.
    Never raises: an app whose constants cannot be read still gets its step,
    labelled with its raw name.
    """
    apps_in_order = []
    for app in list(app_sequence or []):
        app = str(app)
        if app and app not in apps_in_order:
            apps_in_order.append(app)
    steps, apps = [], {}
    for i, app in enumerate(apps_in_order):
        c = _app_constants(app)
        label = str(getattr(c, 'MONITOR_LABEL', '') or app)
        mode, total, num_rounds = _app_rounds(app, c, config)
        split = PAGE_SPLIT_STEPS.get(app)
        if split:
            for sid, slabel, _pages in split:
                steps.append(dict(id=sid, label=str(slabel), app=app))
        else:
            steps.append(dict(id=app, label=label, app=app))
        previous = apps_in_order[i - 1] if i else None
        clock = ('phase' if PHASE_CLOCK_APPS.get(app) == previous
                 and previous is not None else 'page')
        # The pill/legend names. "<label> round" for a multi-round app judged on
        # page time: its threshold is effectively PER ROUND, and the old
        # "Task round" wording said so. A split app's legend names its halves.
        per_round = clock == 'page' and num_rounds > 1 and mode != 'hidden'
        section = f'{label} round' if per_round else label
        if split:
            legend = f"{label} ({' + '.join(s[1].lower() for s in split)})"
        elif per_round:
            legend = f'{label} (one round)'
        else:
            legend = label
        apps[app] = dict(
            label=label, rounds_mode=mode, rounds_total=total,
            num_rounds=num_rounds, clock=clock, section=section,
            legend=legend, stall_seconds=stall_seconds_for_app(app),
            steps=steps_of_app(app),
        )
    steps.append(dict(id=DONE_STEP, label=DONE_LABEL, app=None))
    return dict(steps=steps, apps=apps)


def session_timeline(session) -> dict:
    """THIS session's timeline, from its own frozen config's app_sequence.
    `.get`, never `[...]` — the frozen-config rule (CLAUDE.md)."""
    config = session.config
    return timeline_for_apps(config.get('app_sequence') or [], config)


def step_ids(timeline) -> list:
    return [s['id'] for s in timeline['steps']]


def app_of_step(timeline, step):
    for s in timeline['steps']:
        if s['id'] == step:
            return s['app']
    return None

# =============================================================================
# ENDINGS ARE GENERATED FROM THE EXIT-CODE TABLE — there is no list to forget
# =============================================================================
# THE WHOLE POINT: a study forked from this template will add its own exit codes
# and its own screening reasons, and the monitor must handle that WITHOUT anyone
# editing this file. So nothing below enumerates the endings; everything is
# derived from `settings.EXIT_CODES` (which codes exist) and
# `settings.EXIT_CODE_META` (what each one means to a human). Adding a case to an
# if/elif chain is a thing a fork can omit; adding a key to the dict it is
# already editing is not.
#
# WHAT THIS REPLACED, and why it had to go: a hard-coded TERMINAL_STATES map of
# four reasons with their emoji and labels, plus a four-branch if/elif in
# _participant_row. A fork adding `data_quality = -5` got NOTHING from it — no
# pill, no marker, no count — and, because the row had run past the last page
# index, was silently counted as FINISHED. That inflated the finished total AND
# both averages' denominators, which is the worst possible failure direction:
# invisible, and flattering. See .claude/decisions/dashboard.md.
#
# EVERY FALLBACK IS PER FIELD, never all-or-nothing: a code that declares a label
# but no emoji gets its label and an honest blank.

# Exit codes as shipped, used only if settings cannot be read (identity.py's
# `_finished` uses the same fallback idiom).
_FALLBACK_EXIT_CODES = dict(
    finished=1, abandoned=0, no_consent=-1, comprehension=-2,
    tab_monitor=-3, screened_out=-4,
)

# Presentation for those codes, same fallback discipline. Kept in step with
# settings.EXIT_CODE_META, which is the real source; this exists so the module
# stays importable and renderable with settings absent.
_FALLBACK_EXIT_CODE_META = {
    'finished': dict(label='Finished', emoji='\u2713', kind='finished'),
    'abandoned': dict(label='In progress', emoji=None, kind='not_an_ending'),
    'no_consent': dict(label='Declined consent', emoji='\u270b',
                       kind='premature', when='entry'),
    'comprehension': dict(label='Comprehension DQ', emoji='\u274c',
                          kind='premature', when='started'),
    'tab_monitor': dict(label='Tab monitor DQ', emoji='\U0001f440',
                        kind='premature', when='started'),
    'screened_out': dict(label='Screened out', emoji='\U0001f4f5',
                         kind='premature', when='entry'),
}

_FALLBACK_ENDING_GROUPS = (
    ('entry', 'turned away at entry'),
    ('started', 'ejected after starting'),
    (None, 'unclassified'),
)

# THE DEFAULT KIND FOR AN UNDECLARED CODE, and the direction it fails in.
# PREMATURE, deliberately: defaulting an unknown code to a normal finish would
# silently inflate FINISHED and the earnings/time denominators, so every figure
# would read better than reality with nothing on screen looking wrong.
# Premature errs pessimistically and VISIBLY. A loud failure beats a silent one.
UNDECLARED_KIND = 'premature'

# The timeline marker for an ending with no emoji declared. U+00D7 MULTIPLICATION
# SIGN — NOT U+2717 BALLOT X, which is tofu in several Linux system fonts
# (measured in the render check's Chromium; the quiz cell learnt this the hard
# way and this inherits it rather than rediscovering it), and NOT U+274C, which
# is already the comprehension DQ's emoji and would collide.
UNDECLARED_MARKER = '\u00d7'


def _exit_code_meta() -> dict:
    try:
        from settings import EXIT_CODE_META
        return dict(_FALLBACK_EXIT_CODE_META, **EXIT_CODE_META)
    except Exception:
        return dict(_FALLBACK_EXIT_CODE_META)


def _ending_groups() -> tuple:
    try:
        from settings import ENDING_GROUPS
        return tuple((w, str(lab)) for w, lab in ENDING_GROUPS)
    except Exception:
        return _FALLBACK_ENDING_GROUPS


def ending_label(name, code, meta=None) -> str:
    """The human name for an ending.

    Declared label if there is one. Otherwise the EXIT_CODES KEY with underscores
    as spaces, plus the number — `data quality (-5)`. Deliberately a bit ugly:
    a slightly awkward label on the monitor is a standing prompt to go and
    declare a real one, where a prettified guess would remove the prompt without
    removing the problem. The NUMBER rides along because the number, not the key,
    is what an analyst sees in the export.
    """
    declared = (meta if meta is not None else _exit_code_meta()).get(name) or {}
    label = declared.get('label')
    if label:
        return str(label)
    # A code that is in NO table at all gets the synthetic name `code_<n>`
    # (see _participant_row). "code -97 (-97)" says the number twice, so that
    # one case reads as what it is.
    if str(name).startswith('code_'):
        return f'unknown exit code ({code})'
    pretty = str(name).replace('_', ' ')
    return f'{pretty} ({code})' if code is not None else pretty


def ending_emoji(name, meta=None):
    """The declared emoji, or None. NEVER a placeholder glyph: inventing one
    would make an undeclared code look styled, and the gap IS the signal."""
    declared = (meta if meta is not None else _exit_code_meta()).get(name) or {}
    return declared.get('emoji') or None


def ending_kind(name, meta=None) -> str:
    """'finished' | 'premature' | 'not_an_ending'. Undeclared -> premature."""
    declared = (meta if meta is not None else _exit_code_meta()).get(name) or {}
    kind = declared.get('kind')
    if kind in ('finished', 'premature', 'not_an_ending'):
        return kind
    return UNDECLARED_KIND


def ending_when(name, meta=None):
    """'entry' | 'started' | None. None means UNCLASSIFIED — its own sub-count,
    never guessed into one of the other two, because nothing has said whether
    this ending happens before the study begins or after it."""
    declared = (meta if meta is not None else _exit_code_meta()).get(name) or {}
    when = declared.get('when')
    return when if when in ('entry', 'started') else None


def codes_of_kind(kind, codes=None, meta=None) -> set:
    """Every exit-code VALUE whose kind is `kind`.

    This is what makes `kind='finished'` mean something beyond a colour: a
    study's alternate completion route flows through to the finished tint, the
    arrival split, the per-treatment FINISHED figure and the earnings/time
    populations, because they all read this instead of comparing against one
    hard-coded code.
    """
    codes = codes if codes is not None else _exit_codes()
    meta = meta if meta is not None else _exit_code_meta()
    return {v for k, v in codes.items() if ending_kind(k, meta) == kind}


def _setting(name, default):
    """A value from settings.py if it defines one, else `default`. Read at
    request time, so Julian can tune DASHBOARD_* between sessions with only a
    server restart, and a missing setting is never an error."""
    try:
        import settings
        return getattr(settings, name, default)
    except Exception:
        return default


def stall_seconds_for_app(app) -> int:
    """The amber threshold for ONE app, in seconds.

    Precedence: DASHBOARD_STALL_SECONDS_<APP UPPERCASED>, then the app's legacy
    name if it has one (main -> ..._TASK), then DASHBOARD_STALL_SECONDS_DEFAULT,
    then this module's own fallback for that app. `app=None` (an unplaced row)
    gets the default. Never raises and never returns less than 1 — a zero or
    negative threshold would paint every row amber the instant it loaded, which
    is the same as having no signal at all.
    """
    fallback = FALLBACK_STALL_SECONDS.get(app, DEFAULT_STALL_SECONDS)
    try:
        value = _setting('DASHBOARD_STALL_SECONDS_DEFAULT', fallback)
        if app:
            legacy = LEGACY_STALL_SETTINGS.get(app)
            if legacy:
                value = _setting(legacy, value)
            value = _setting(f'DASHBOARD_STALL_SECONDS_{str(app).upper()}',
                             value)
        return max(1, int(value))
    except Exception:
        return fallback


def stall_seconds_map(timeline) -> dict:
    """Every step's threshold (a split app's sub-steps share the app's), plus
    Done and the unplaced sentinel at the default. Resolved once per snapshot
    and shipped in the JSON so the screen and the tests see what is in force."""
    out = {}
    for s in timeline['steps']:
        info = timeline['apps'].get(s['app'])
        out[s['id']] = (info['stall_seconds'] if info
                        else stall_seconds_for_app(None))
    out[UNMAPPED_STEP] = stall_seconds_for_app(None)
    return out


def stall_legend(timeline) -> list:
    """One (label, seconds, scope) per app in this session, in timeline order,
    for the STATE column's header affordance — "so we can see what the
    thresholds are" (Julian, 2026-08-13, round-2 item 17) WITHOUT opening
    settings.py. Done has none (a finished row cannot stall). `scope` says what
    the clock counts: 'page' (the current page, i.e. a round on a one-page
    round) or 'phase' (the whole app so far)."""
    return [dict(label=info['legend'], seconds=info['stall_seconds'],
                 scope=info['clock'])
            for info in timeline['apps'].values()]


def poll_seconds() -> float:
    """Poll interval with the 2s FLOOR enforced here, server-side, so no
    settings value can make the clients hammer the global lock."""
    try:
        return max(POLL_FLOOR_SECONDS,
                   float(_setting('DASHBOARD_POLL_SECONDS',
                                  DEFAULT_POLL_SECONDS)))
    except Exception:
        return float(DEFAULT_POLL_SECONDS)


def _exit_codes() -> dict:
    try:
        from settings import EXIT_CODES
        return dict(_FALLBACK_EXIT_CODES, **EXIT_CODES)
    except Exception:
        return dict(_FALLBACK_EXIT_CODES)


# =============================================================================
# DATA LAYER — pure reads, one dict per participant
# =============================================================================

# =============================================================================
# ROW ORDER — BY THE DISPLAYED NAME, NATURALLY SORTED, UNLABELLED LAST
# =============================================================================
# (Julian, 2026-08-13.) Rows used to come out in participant-row id order, which
# in a lab is roughly ARRIVAL order — so the screen and the room disagreed, and
# an operator looking for Seat 07 had to read every row. Sorted by label, the
# table reads down the room.
#
# NOT A PLAIN STRING SORT, and the difference bites in exactly the setting this
# feature exists for: a study labelling seats `a2` … `a10` would get a10 before
# a2 alphabetically. `Seat 01` happens to sort correctly because it is
# zero-padded, but the study does the padding and this module cannot assume it.
# So each label is split into digit and non-digit runs and the digit runs are
# compared AS NUMBERS.
#
# NB THE TIMELINE'S STEP ORDER IS A DIFFERENT LIST and is untouched by this:
# it is the session's app_sequence order (Entry → … → Done, see
# timeline_for_apps), and sorting it would scramble the timeline. This sort is
# about participant rows only.
_NATURAL_RUN_RE = re.compile(r'\d+|\D+')


def natural_label_key(label):
    """Sort key for a participant label: digits compare as NUMBERS.

    Each run is a 3-tuple whose FIRST element is a type tag, so a numeric run
    and a text run never compare an int against a str (which would raise, on an
    operator screen, for a mixed label set). Text compares case-insensitively —
    `seat 2` and `Seat 2` are the same seat to the person holding the list.
    """
    key = []
    for run in _NATURAL_RUN_RE.findall(str(label or '')):
        if run.isdigit():
            key.append((0, int(run), ''))
        else:
            key.append((1, 0, run.casefold()))
    return key


def displayed_name(row) -> str:
    """THE STRING THE PARTICIPANT COLUMN ACTUALLY RENDERS, which is what the
    table is sorted by (Julian, 2026-08-13).

    It is the seat label in the lab and the platform id online; when neither
    exists — a bare-link entry before any id page — the column falls back to the
    participant CODE, and so does this. Sorting by anything else (the row id,
    the participant id) would order the screen by a value the operator cannot
    see, which is how it read as arrival-ordered before. `renderRow` must keep
    making the same choice: if the fallback there changes, change it here.
    """
    return str(row.get('label') or row.get('code') or '')


# THE ONE LINE TO FLIP — where rows with NO LABEL AT ALL go.
#
#   True  (chosen): they sort LAST, after every labelled row. An operator wants
#         the people in the room at the top; an unlabelled row is usually one
#         nobody has arrived at yet, and its displayed CODE is a random string
#         that would scatter such rows through the seat numbers.
#   False: strictly interleaved by displayed name, so the table is in exactly
#         the order the Participant column reads, with no special case.
#
# THIS IS A DEVIATION FROM "SORT BY THE DISPLAYED STRING", flagged as such: it
# is the one place the order is not purely what the column shows. Setting this
# to False is the whole change — the sort below needs no other edit.
UNLABELLED_LAST = True


def sort_rows_by_displayed_name(rows) -> None:
    """Order the table by the name the Participant column shows.

    Sorted IN PLACE and STABLY, on a list already in participant-id order, so
    id order survives as the tiebreak among rows whose displayed names tie.
    """
    rows.sort(key=lambda r: (
        1 if (UNLABELLED_LAST and not r.get('label')) else 0,
        natural_label_key(displayed_name(r)),
    ))


def session_snapshot(session) -> dict:
    """Everything the dashboard shows for one session, as JSON-able data.

    Each row is built inside its own try/except: one participant whose vars
    blob is poisoned renders as an error row while every other row stays live
    (the instrumentation rule, applied at row granularity).
    """
    now = time.time()
    ctx = _session_context(session)
    rows = []
    for pp in session.pp_set.order_by('id'):
        try:
            rows.append(_participant_row(pp, ctx, now))
        except Exception:
            logger.exception(
                '[dashboard] row build failed for participant '
                f'{getattr(pp, "code", "?")}')
            rows.append(dict(
                error=True,
                code=str(getattr(pp, 'code', '?')),
                label=str(getattr(pp, 'label', '') or ''),
            ))
    # The query above is ordered by id, which is arrival order; the table is
    # ordered by LABEL, so it reads down the room. Sorted here rather than in
    # SQL because a natural sort is not something the database can be asked for
    # portably — and because ordering by a value the DATABASE's collation
    # decides is the trap CLAUDE.md's inverted rule warns about (it behaved one
    # way on sqlite and another on postgres for the label lookup, once already).
    # One implementation, in Python, for every deployment.
    sort_rows_by_displayed_name(rows)
    return dict(
        ok=True,
        session=dict(
            code=session.code,
            config_name=str(session.config.get('name', '')),
            display_name=str(session.config.get('display_name', '')
                             or session.config.get('name', '')),
            num_participants=len(rows),
        ),
        rows=rows,
        # THIS SESSION'S TIMELINE, as the page's header and JS STEPS were
        # rendered from it — shipped so a test (or a curious operator) can see
        # what the dashboard placed rows against.
        timeline=[dict(id=s['id'], label=s['label'])
                  for s in ctx['timeline']['steps']],
        quiz_max_failures=ctx['quiz_max_failures'],
        # PER-PHASE now (round-2 item 6). Shipped as the whole map rather than
        # one number so the screen can say which threshold a row tripped.
        stall_seconds=ctx['stall_seconds'],
        # The same thresholds as a labelled list, one per app, for the header
        # affordance (item 17). Derived from the timeline, never typed.
        stall_legend=stall_legend(ctx['timeline']),
        poll_seconds=poll_seconds(),
        currency=str(_setting('REAL_WORLD_CURRENCY_CODE', '')),
        # TOTAL PAYMENTS for the EARNINGS pill in the overview: summed
        # server-side from the SAME earnings map the row cells use, so the strip
        # total can never disagree with the per-row figures. Its POPULATION
        # (finished participants — those with a computed `earned`) and count
        # ride along in the dict; see _earnings_total.
        earnings_total=_earnings_total(ctx['earnings']),
        # THE OVERVIEW BLOCK's two generated groups. Both are tallies over the
        # rows just built, so they cannot disagree with the table: the same
        # `finished` boolean, the same `terminal` name, the same `stalled` flag.
        # Each is wrapped, so a failure blanks its pill and leaves the rest of
        # the screen alone (the instrumentation rule, at group granularity).
        treatments=_safe(_treatment_counts, session, rows),
        endings=_safe(_ending_counts, rows),
        # TIME for the overview's TIME pill: mean INTRO time and mean
        # EXPERIMENT time, EACH over its own population (Julian, 2026-08-19),
        # computed server-side from stage_timestamps like the earnings total —
        # see _time_summary. A zero count means that figure is not shown.
        time_summary=_safe(_time_summary, session, ctx),
        now=int(now),
    )


def _safe(fn, *args):
    """Run one overview tally, or return None so its pill simply does not render.

    THE DASHBOARD BREAKS INSTEAD OF THE STUDY, applied one notch finer: a
    failure in any single group of the overview must not take the table down
    with it, exactly as a poisoned vars blob renders one error ROW rather than
    an error PAGE.
    """
    try:
        return fn(*args)
    except Exception:
        logger.exception('[dashboard] overview group %s failed',
                         getattr(fn, '__name__', fn))
        return None


def _session_context(session) -> dict:
    """Session-constant values, computed once per snapshot, defensively."""
    from core import common
    # THE TIMELINE, once per snapshot. The ROUND TOTALS live in it now (per
    # app, see _app_rounds): `main`'s is min(num_experimental_rounds,
    # C.NUM_ROUNDS) via its C.MONITOR_ROUNDS_CONFIG, the same number the
    # participant-facing progress strip shows (main.rounds_for).
    timeline = session_timeline(session)
    try:
        quiz_max = int(common.cfg(session.config, 'quiz_comprehension_max_failures'))
    except Exception:
        quiz_max = None
    # Module flags read raw (.get — common.flag's rule); thresholds through
    # the safe accessor, defensively.
    try:
        tab_monitor_max = int(common.cfg(session.config,
                                         'tab_monitor_max_violations'))
    except Exception:
        tab_monitor_max = None
    # THE TAB TRIGGER'S LEVEL, from the trigger engine (aidetection/triggers.py,
    # 2026-12-07), not the raw `tab_monitor` flag: `trigger_tab` can arm it at
    # 'warn' with the old flag off, and the lab cap holds it at 'record'. The
    # climbing count exists only at 'warn' / 'remove' (record-only losses go
    # to tab_observed_*), and the limit is shown only at 'remove' — at 'warn'
    # nobody is ever removed, so "2 of 2" would announce a removal that
    # cannot happen.
    try:
        from aidetection import triggers as _trig
        _levels = _trig.levels(session.config)
        tab_level = _levels.get('tab', 'off')
        marker_level = _levels.get('ai_marker', 'off')
        marker_max = _trig.marker_max(session.config)
    except Exception:
        tab_level, marker_level, marker_max = 'off', 'off', None
    # THE ONLINE OBSERVATIONS (the AI-panel marker, the side panel) are shown
    # for an ONLINE session only — never in the lab (Julian's to-do: "not in
    # lab"; .claude/decisions/dashboard.md, 2026-12-07). The lab records them
    # just the same; the operator is in the room and the lab rule keeps every
    # monitor invisible.
    try:
        online_obs = not common.is_lab(session.config)
    except Exception:
        online_obs = False
    _codes = _exit_codes()
    _meta = _exit_code_meta()
    return dict(
        timeline=timeline,
        # Every step up to and including the quiz, for the quiz cell's "past
        # the quiz" test (a step outside this set is past it).
        through_quiz=_steps_through(timeline, 'quiz'),
        quiz_max_failures=quiz_max,
        stall_seconds=stall_seconds_map(timeline),
        exit_codes=_codes,
        # THE ENDING TABLE, resolved once per snapshot rather than per row.
        exit_meta=_meta,
        # value -> name, so a row can ask "what ending is this code?" without a
        # linear scan. Built from EXIT_CODES itself, so a fork's new code is in
        # it by existing.
        code_names={v: k for k, v in _codes.items()},
        # Every code that counts as a normal completion (usually just 1).
        finished_codes=codes_of_kind('finished', _codes, _meta),
        # participant id -> the string the Participant column renders for them.
        # THE WAITING-FOR PILL RESOLVES THROUGH THIS (see _waiting_for): it must
        # name a person the way the rest of the screen names them.
        names=_participant_names(session),
        earnings=_earnings_map(session),
        quiz_outcomes=_quiz_outcome_map(session),
        non_sepa=_non_sepa_ids(session),
        completion_redirects=bool(
            session.config.get('prolific_completion_redirects')),
        tab_monitor_on=tab_level in ('warn', 'remove'),
        tab_monitor_max=tab_monitor_max if tab_level == 'remove' else None,
        online_obs=online_obs,
        marker_level=marker_level,
        marker_max=marker_max,
        return_grace=max(0, int(_setting('DASHBOARD_RETURN_GRACE_SECONDS',
                                         90))),
    )


def _participant_names(session) -> dict:
    """participant id -> the string the Participant column shows for them, and
    whether that string is UNIQUE in this session.

    Returns ``{id: {'name': str, 'unique': bool}}``.

    ONE PASS over rows this snapshot is loading anyway, so it costs nothing
    measurable — the same shape `quiz_mistakes_snapshot` already builds.

    IT GOES THROUGH `displayed_name`, NOT A FRESH label-or-code EXPRESSION.
    That rule ("the seat label, else the platform id, else the participant
    code") already has three implementations in this codebase and its own
    docstring warns they must not drift; a fourth spelling here is how the
    waiting-for pill would one day name somebody differently from the row above
    it.

    UNIQUENESS IS NOT PARANOIA. Two participants can carry the same label, and
    "waiting for S07" is ambiguous the moment two rows say S07 — so a
    non-unique name is rendered with its code appended. Compared on the
    whitespace-collapsed, case-folded form via identity.py, because deciding
    "same label?" a second way in Python is exactly the drift CLAUDE.md's
    inverted rule records (it already shipped once, as a Python-vs-SQL split).
    """
    try:
        from core.identity import normalise_label
    except Exception:                       # identity not importable yet
        def normalise_label(x):             # pragma: no cover - fallback only
            return ' '.join(str(x or '').split()).casefold()
    out = {}
    seen = {}
    for pp in session.pp_set:
        name = displayed_name(dict(label=str(pp.label or ''),
                                   code=str(pp.code)))
        key = normalise_label(name)
        seen[key] = seen.get(key, 0) + 1
        out[pp.id] = dict(name=name, code=str(pp.code), _key=key)
    for entry in out.values():
        entry['unique'] = seen.get(entry.pop('_key'), 0) <= 1
    return out


def _waiting_for(v, names) -> list:
    """WHO THIS PARTICIPANT IS WAITING ON, as display names.

    THIS PATH IS INERT ON THE TEMPLATE AND THAT IS DELIBERATE — see .claude/decisions/dashboard.md
    ("The waiting-for pill ships inert"). This template has no wait pages, so
    nothing writes ``participant.vars['waiting_for']`` and the pill never renders
    for anybody. It is implemented, and TESTED against the shape a real wait page
    would produce, so that a fork adding group matching gets the operator view
    for free instead of discovering it has to build one. Do not delete it as
    dead code, and do not read the empty cells as a bug.

    THE CONTRACT a fork writes: a LIST OF PARTICIPANT IDS (``participant.id`` —
    the same key ``ctx['names']`` and the earnings map are keyed on). Anything
    else is ignored rather than guessed at.

    AN ID WE CANNOT RESOLVE RENDERS AS '?', never disappears: a wait that names
    three people and shows two is worse than one that says it lost one.
    """
    raw = v.get('waiting_for')
    if not isinstance(raw, (list, tuple)) or not raw:
        return []
    out = []
    for pid in raw:
        entry = names.get(pid)
        if entry is None:
            out.append('?')
            continue
        # A duplicated label is ambiguous, so it is disambiguated rather than
        # left to mean either of two people.
        out.append(entry['name'] if entry.get('unique')
                   else f"{entry['name']} ({entry['code']})")
    return out


def _earnings_map(session) -> dict:
    """participant_id -> final earnings (the outro's `earned`, which is the
    real total: show-up fee + selected rounds + quiz bonus), for everyone
    whose Results page has computed it. Defensive: no earnings, no cell —
    never a dead dashboard because a study renamed the outro."""
    out = {}
    try:
        from otree.common import get_models_module
        from otree.database import db
        Player = get_models_module('outro').Player
        for row in db.query(Player).filter(Player.session_id == session.id):
            earned = row.field_maybe_none('earned')
            if earned is not None:
                out[row.participant_id] = float(earned)
    except Exception:
        logger.exception('[dashboard] earnings read failed')
    return out


def _treatment_counts(session, rows) -> dict:
    """THE TREATMENT PILL's data: per cell, how many hold it and how many of
    those have FINISHED, plus the two buckets that make the numbers reconcile.

    ONE TALLY, TWO CALLERS. The assigned counts come from
    `before.treatment_assignment.cell_tally` — the SAME function the assigner
    balances on — so the monitor and the algorithm can never disagree about how
    the cells are distributed. If this counted its own way, an operator would
    read a perfectly balanced randomiser as broken.

    THE FINISHED FIGURES come from the row dicts already built, so they are the
    same `finished` boolean the row tint, the header split and the earnings
    population use. Summing them per cell must equal the ENDINGS pill's FINISHED
    — that identity is what makes this one section rather than two.

    CELL ORDER is settings.TREATMENT_CELLS, including cells NOBODY holds yet: a
    cell that vanishes because it is empty is the one an operator most needs to
    see, and a fixed order stops the strip reshuffling itself between polls.
    """
    from before import treatment_assignment
    tally = treatment_assignment.cell_tally(session)
    fin_by_cell = {}
    for r in rows:
        if r.get('finished') and r.get('treatment'):
            fin_by_cell[r['treatment']] = fin_by_cell.get(r['treatment'], 0) + 1
    cells = [dict(cell=str(c), assigned=int(n),
                  finished=int(fin_by_cell.get(c, 0)))
             for c, n in tally['cells'].items()]
    return dict(
        cells=cells,
        unassigned=int(tally['unassigned']),
        # Held values that are not current cells. Shown, never dropped: the
        # assigner ignores them (correctly), and a panel that did the same would
        # print numbers that fail to add up with nothing saying why.
        off_scheme=[dict(value=str(k), n=int(n))
                    for k, n in sorted(tally['off_scheme'].items())],
    )


def _ending_counts(rows) -> dict:
    """THE PARTICIPANTS PILL's data: the three buckets that partition everyone
    who has ARRIVED, plus the ended-early breakdown.

    GENERATED, not enumerated: the reasons come from each row's `terminal` name,
    which is itself derived from the exit-code table, so a fork's new code
    appears here by existing (see the ENDINGS header at the top of this file).

    STALLED IS NESTED INSIDE IN_PROGRESS, not beside it. It is a CONDITION on a
    subset of the people still going, not a fourth outcome, and rendering it as
    a sibling is precisely the ambiguity this arrangement exists to remove.

    NO `abandoned` COUNT, and there must not be one. Exit code 0 means "never
    reached an ending" and is the value everyone is INITIALISED to, so live it
    cannot tell somebody working right now from somebody who closed the tab an
    hour ago. Those people are inside IN PROGRESS; "abandoned" is a reading only
    available once a session is over.
    """
    in_progress = finished = 0
    stalled = 0
    reasons = {}
    for r in rows:
        if r.get('error'):
            continue
        if r.get('terminal'):
            name = r['terminal']
            slot = reasons.setdefault(name, dict(
                name=name, label=r.get('terminal_label') or name,
                emoji=r.get('terminal_emoji'), when=r.get('terminal_when'),
                undeclared=bool(r.get('ending_undeclared')), n=0))
            slot['n'] += 1
        elif r.get('finished'):
            finished += 1
        elif r.get('arrived'):
            in_progress += 1
            if r.get('stalled'):
                stalled += 1
    # The ended-early groups, in the declared order, each carrying its reasons.
    # A group with no members is still listed with its zero, so "nobody declined
    # consent" is distinguishable from "we do not track that".
    groups = []
    for when, label in _ending_groups():
        members = [r for r in reasons.values() if r['when'] == when]
        groups.append(dict(when=when, label=label,
                           n=sum(m['n'] for m in members),
                           reasons=sorted(members, key=lambda m: m['name'])))
    return dict(
        in_progress=in_progress, stalled=stalled, finished=finished,
        ended_early=sum(r['n'] for r in reasons.values()),
        groups=groups,
        # Endings whose code declared no `kind` at all — the loud channel. Its
        # own alarm row on the page, because a configuration defect must not have
        # to compete for width with routine counts.
        undeclared=sorted(
            (dict(label=r['label'], n=r['n']) for r in reasons.values()
             if r['undeclared']),
            key=lambda r: r['label']),
    )


def _earnings_total(earnings_map) -> dict:
    """TOTAL PAYMENTS for the overview's EARNINGS pill: the SUM of the very same `earned`
    figures the rows show, over the participants who HAVE one.

    Summed here, server-side, from the SAME dict the row cells are filled from
    (`ctx['earnings']` = _earnings_map), NOT re-added in the client from the
    rendered cells — so the strip total and the per-row earnings cannot
    disagree, the one-value-for-display-and-detection discipline the timing
    pill is built on (see _stall_elapsed / stall_elapsed). The mean falls out
    of the same two numbers, but is deliberately NOT returned: the adjacent
    `avg earnings` pill already shows exactly that mean over exactly this
    population, and a second copy would be one concept with two implementations
    — the inverted collapsed-distinction defect (CLAUDE.md). Total is the new
    fact here; the mean is already on screen.

    THE POPULATION is stated to the operator in words next to the pill: an
    `earned` value exists only once the Results page has computed it, i.e. for
    FINISHED participants — the same denominator the `avg earnings` pill names,
    and `n` carries it so "total 148.00" over two of twenty is never read as
    over twenty.

    Defensive like _earnings_map, which it draws on: any failure degrades to
    total=None (no pill), never a raise and never a dead dashboard.
    """
    try:
        values = list(earnings_map.values())
        if not values:
            return dict(total=None, n=0)
        return dict(total=float(sum(values)), n=len(values))
    except Exception:
        logger.exception('[dashboard] earnings total failed')
        return dict(total=None, n=0)


def _time_summary(session, ctx=None) -> dict:
    """TIME for the overview: the mean INTRO time and the mean EXPERIMENT time,
    EACH OVER ITS OWN POPULATION — the people who have completed THAT stage.

    Returns ``dict(intro_avg=…, intro_n=…, experiment_avg=…, experiment_n=…)``,
    with a missing figure absent rather than zero.

    WHY TWO DENOMINATORS (Julian, 2026-08-19 — this REVERSES the single shared
    population of 2026-08-17, deliberately and by the person who set it).

      INTRO       mean time inside the `intro` app, over everyone whose intro
                  time is SETTLED. Used to be computed over WHOLE-STUDY
                  FINISHERS, which is a much smaller set arriving much later: in
                  a typical session it is a third of the people who actually
                  have an intro time, and it shows NOTHING until somebody
                  finishes the entire study. Anyone who cleared the quiz has an
                  intro time, and that is the population.
      EXPERIMENT  mean time for the whole run, first stamp to STAGE_FINISHED,
                  over everyone who FINISHED. This denominator is FORCED, not
                  chosen: a first-stamp-to-finished duration cannot exist for
                  anybody else. Same shape as the earnings pill, whose
                  population is forced by `earned` not existing until Results
                  computes it.

    "SETTLED" IS NOT A NEW DEFINITION — `_intro_seconds` already computes it:
    it returns `live=True` while the participant is still in the intro block,
    `seconds=None` when there is no usable `quiz_done` stamp, and a settled
    number otherwise. So the intro population is exactly "that function returned
    a number and it is not live". No second stopwatch, no second definition.

    WHO THAT INCLUDES, and it is the point: everyone now in the task, on a wait
    page, in the questionnaire, finished — AND anyone ejected AFTER the intro,
    because they did complete it. WHO IT EXCLUDES: anyone still inside the
    intro; anyone whose comprehension DQ happened ON the quiz page, so no
    `quiz_done` exists and the time is blank rather than zero; screen-outs;
    consent decliners; and rows that never arrived.

    Computed HERE, server-side, from each participant's frozen
    ``stage_timestamps``, never re-derived in the client — so the pill and the
    rows cannot disagree. Defensive: any failure degrades to no figures at all,
    never a raise.
    """
    from core import common   # local, like every common import in this module — the
    # dashboard must stay importable with oTree absent (the _FALLBACK_EXIT_CODES
    # reasoning); the stage-name constants are only needed at request time.
    finished_codes = (ctx or {}).get('finished_codes') or codes_of_kind('finished')
    intro_total = intro_n = 0
    comp_total = comp_n = 0
    try:
        for pp in session.pp_set:
            v = pp._vars or {}     # _vars, not .vars — the dirty-flag rule
            stamps = dict(v.get('stage_timestamps') or {})
            fin = stamps.get(common.STAGE_FINISHED)
            is_finished = (isinstance(fin, (int, float))
                           or v.get('exit_code') in finished_codes)

            # --- INTRO: everyone whose intro time is settled ----------------
            # `now` is only consulted for a LIVE measurement, and a settled one
            # by definition is not live, so the finished stamp (or 0) is a safe
            # clock here: it can never be read.
            intro = _intro_seconds(stamps, 'done', None, True,
                                   fin if isinstance(fin, (int, float)) else 0)
            if intro['seconds'] is not None and not intro['live']:
                intro_total += intro['seconds']
                intro_n += 1

            # --- EXPERIMENT: whole-study finishers only ---------------------
            if not isinstance(fin, (int, float)) or not is_finished:
                continue
            values = [t for t in stamps.values()
                      if isinstance(t, (int, float))]
            start_all = min(values) if values else None
            if start_all is None or fin < start_all:
                continue                          # no first stamp / incoherent
            comp_total += int(fin - start_all)
            comp_n += 1
    except Exception:
        logger.exception('[dashboard] time summary failed')
        return dict(intro_n=0, experiment_n=0)
    out = dict(intro_n=intro_n, experiment_n=comp_n)
    if intro_n:
        out['intro_avg'] = intro_total / intro_n
    if comp_n:
        out['experiment_avg'] = comp_total / comp_n
    return out


def _quiz_outcome_map(session) -> dict:
    """participant_id -> how their LAST graded quiz submission went.

    Values: True (the last graded attempt had nothing wrong — a real pass),
    False (the last graded attempt was wrong — they left the quiz WITHOUT
    passing), or absent (nothing graded at all).

    WHY THIS EXISTS — the collapsed distinction found answering Julian's
    question B (2026-08-13; see _ai/change_requests_round2.md — local only,
    _ai/ is gitignored — for the measured
    trace). `quiz_done` is stamped on ANY exit from the quiz page, so these two
    reached the same predicate and became indistinguishable:

      * a participant who answered correctly and moved on;
      * a participant an EXPERIMENTER pushed through with the admin panel's
        "advance slowest participants", who never answered at all.

    The second is not hypothetical: oTree's advance path
    (otree/models/participant.py `_submit_current_page`) posts an EMPTY form
    flagged as a timeout with the admin secret, oTree calls `error_message`
    anyway (otree/views/abstract.py, the `_process_auto_submitted_form`
    branch), our grading marks every item wrong and increments
    `comprehension_failed_attempts` — and then the page ADVANCES regardless, because a
    timeout submission discards the error. Result: `quiz_done` stamped,
    `comprehension_failed_attempts` 1, answers stored as empty strings. The dashboard used to
    paint that a green "passed on attempt 2", for every participant in the
    session at once, which is exactly what Julian saw.

    `quiz_attempt_log` already records what is needed and is the only thing that
    does: every graded submission with the items that were wrong at the time
    (intro.log_quiz_attempt). The LAST entry across rounds decides — round 2 is
    the lab re-read pass, so a participant who failed round 1 and passed round 2
    must read as a pass.

    Defensive throughout, like _earnings_map: an intro app that has been
    renamed, a log that will not parse, or a study that dropped the column all
    degrade to "no opinion" (absent), which renders exactly as the cell did
    before this existed.
    """
    out = {}
    try:
        from otree.common import get_models_module
        from otree.database import db
        Player = get_models_module('intro').Player
        rows = db.query(Player).filter(Player.session_id == session.id)
        # participant_id -> (round_number, passed) for the highest round that
        # actually recorded an attempt.
        best = {}
        for row in rows:
            try:
                raw = row.field_maybe_none('quiz_attempt_log') or ''
                entries = json.loads(raw) if raw else []
                if not isinstance(entries, list) or not entries:
                    continue
                last = entries[-1]
                passed = not (last.get('wrong') or [])
                rnd = int(row.round_number or 0)
                if rnd >= best.get(row.participant_id, (-1, None))[0]:
                    best[row.participant_id] = (rnd, bool(passed))
            except Exception:
                continue  # one unreadable log must not blank the whole column
        out = {pid: passed for pid, (_rnd, passed) in best.items()}
    except Exception:
        logger.exception('[dashboard] quiz outcome read failed')
    return out


# =============================================================================
# QUIZ-MISTAKES PANEL — on-demand aggregate of what people got wrong (§ the
# spec, _ai/quiz_mistakes_spec.md, local only). READ-ONLY like everything here,
# and DEGRADES rather than breaking: any failure costs THIS panel, never the
# main table, which is a SEPARATE route and a SEPARATE fetch (see the endpoint).
#
# NOT on the 2-second poll. The main /data poll is deliberately a cheap walk of
# one session's few-hundred rows under oTree's global commit lock; this parses a
# JSON log per participant and aggregates across attempts — a cost that grows
# with ATTEMPTS, not rows — so it rides its own endpoint, fetched once when the
# operator opens the panel (spec §3b). Everything below is one session's data:
# nothing here scales past the session (the module docstring's standing rule).
#
# THE HEADLINE IS THE FIRST ATTEMPT ONLY (n == 1), decided by Julian: later
# attempts are contaminated by guessing, kept underneath but never fed into the
# headline rates. Correctness comes from the stored `wrong` list, NEVER
# recomputed against today's quiz_items — `intro/quiz_items.py` changes between
# studies and even sessions, so re-grading an old `answers` blob would be
# silently wrong (docs/CODEBOOK.md's "wrong is stored, never recomputed"). `answers`
# is used only to recover the chosen option TEXT.
# =============================================================================

# Round -> pass name. The attempt log is a PER-ROUND intro.Player column, so the
# round IS the pass: round 1 is the first pass, round 2 the lab re-read pass
# (Prolific never reaches it). The two are separated for free, and this feature
# must not re-pool them (spec §1a / §2).
_QM_PASS_ROUNDS = {1: 'first', 2: 'reread'}


def _load_quiz_items():
    """`QUIZ_ITEMS` as a list, or None if the item module cannot be read.

    Returning None (never raising) is the FEATURE-MISSING degradation (spec §4):
    a renamed/dropped intro app or an unreadable quiz_items.py collapses the
    whole panel to a single "no data" message, exactly as _quiz_outcome_map
    degrades to "no opinion" — the main table never notices."""
    try:
        import importlib
        mod = importlib.import_module('intro.quiz_items')
        return list(getattr(mod, 'QUIZ_ITEMS', None) or []) or None
    except Exception:
        logger.exception('[dashboard] quiz item load failed')
        return None


def _qm_blank_submission(answers) -> bool:
    """Admin-advance junk: a submission whose EVERY answer is blank after strip.

    This is what oTree posts for "advance slowest participants" — an empty form
    graded all-wrong (the mechanism _quiz_outcome_map documents at length). It
    is a property of the SUBMISSION, not the participant: a participant with real
    attempts who is later force-advanced loses only the blank submission, their
    real attempts stay (spec §2a)."""
    try:
        values = list((answers or {}).values())
    except Exception:
        return False
    return bool(values) and all(str(v).strip() == '' for v in values)


def _qm_normalise_entries(entries, drifted, item_meta):
    """One round's raw log -> a clean list of dicts, recording any field seen
    that is no longer in the quiz (`drifted`). Raises nothing here — the caller
    has already confirmed `entries` is a list."""
    norm = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        answers = e.get('answers')
        answers = ({str(k): str(v) for k, v in answers.items()}
                   if isinstance(answers, dict) else {})
        wrong_raw = e.get('wrong')
        wrong = (set(str(w) for w in wrong_raw)
                 if isinstance(wrong_raw, (list, tuple, set)) else set())
        try:
            n = int(e.get('n'))
        except Exception:
            n = len(norm) + 1
        for f in list(answers) + list(wrong):
            if f not in item_meta:
                drifted.add(f)
        norm.append(dict(n=n, answers=answers, wrong=wrong))
    return norm


def quiz_mistakes_snapshot(session) -> dict:
    """The on-demand quiz-mistakes aggregate for ONE session, computed ENTIRELY
    server-side so the panel and the table cannot disagree (spec §2/§3).

    Returns a JSON-able dict. On the feature-missing conditions it returns
    ``dict(available=False, reason=...)`` — never a raise — so the panel shows a
    single "no data" message; every other failure is caught by the endpoint
    wrapper and turned into ``ok:false`` (the main table, on its own poll, is
    untouched either way). Text is carried raw and escaped at RENDER by the
    page's ``esc()`` — the same discipline the main table uses for every
    participant-supplied value (CLAUDE.md: the templates do not auto-escape)."""
    items = _load_quiz_items()
    if not items:
        return dict(available=False,
                    reason='no quiz items available for this session')

    # Item metadata, keyed by field. `order`/`qno` come from QUIZ_ITEMS order;
    # `answer_text` is the correct option's text (to mark it green). answer may
    # be None — read via .get, never a bare index, so a malformed item degrades.
    item_meta = {}
    item_order = []
    for i, it in enumerate(items):
        try:
            field = str(it['field'])
        except Exception:
            continue
        ans = it.get('answer')
        item_meta[field] = dict(
            prompt=str(it.get('prompt', field)),
            answer_text=(None if ans is None else str(ans)),
            qno=i + 1, order=i)
        item_order.append(field)
    if not item_order:
        return dict(available=False, reason='quiz items have no fields')

    try:
        from otree.common import get_models_module
        from otree.database import db
        Player = get_models_module('intro').Player
    except Exception:
        logger.exception('[dashboard] quiz-mistakes: intro app not found')
        return dict(available=False, reason='intro app not found')

    pinfo = {pp.id: dict(label=str(pp.label or ''), code=str(pp.code))
             for pp in session.pp_set}

    # per participant: parsed entries per pass, plus an unreadable flag. ONE
    # corrupt or non-list log renders that participant "unreadable" and drops
    # them from the aggregate, while every other participant still aggregates
    # (the row-granularity discipline of session_snapshot; spec §4).
    by_pp = {}
    drifted = set()
    for row in db.query(Player).filter(Player.session_id == session.id):
        pid = row.participant_id
        rec = by_pp.setdefault(pid, dict(first=None, reread=None,
                                         unreadable=False))
        pass_key = _QM_PASS_ROUNDS.get(int(row.round_number or 0))
        if pass_key is None:
            continue
        raw = row.field_maybe_none('quiz_attempt_log') or ''
        if not raw:
            continue
        try:
            entries = json.loads(raw)
            if not isinstance(entries, list):
                raise ValueError('quiz_attempt_log is not a JSON list')
        except Exception:
            rec['unreadable'] = True
            continue
        rec[pass_key] = _qm_normalise_entries(entries, drifted, item_meta)

    all_fields = list(item_order) + sorted(drifted)

    def aggregate(pass_key):
        """One pass, aggregated over VALID (non-junk) FIRST attempts only."""
        valid = []
        n_excluded = 0
        excluded_labels = []
        for pid, rec in by_pp.items():
            if rec['unreadable']:
                continue
            entries = rec.get(pass_key)
            if not entries:
                continue
            first = entries[0]           # the n == 1 submission (spec §2b)
            if _qm_blank_submission(first['answers']):
                # First attempt is junk: no headline datum, counted as excluded.
                n_excluded += 1
                info = pinfo.get(pid) or {}
                excluded_labels.append(info.get('label') or info.get('code')
                                       or '?')
                continue
            valid.append(first)
        per_item = {}
        for field in all_fields:
            subset = [a for a in valid if field in a['answers']]
            if not subset:
                per_item[field] = None
                continue
            n_correct = sum(1 for a in subset if field not in a['wrong'])
            groups = {}
            for a in subset:
                text = a['answers'][field]
                g = groups.setdefault(text, dict(count=0, any_wrong=False))
                g['count'] += 1
                if field in a['wrong']:
                    g['any_wrong'] = True
            # Correctness is authoritative from `wrong`, NOT recomputed against
            # answer_text: an option is "correct" only if the attempts that
            # chose it were not marked wrong at the time.
            options = [dict(text=text, count=g['count'],
                            correct=not g['any_wrong'])
                       for text, g in groups.items()]
            # Wrong options first, each by descending count (the crowd's
            # converged misreading at the top); the correct option alongside.
            options.sort(key=lambda o: (o['correct'], -o['count'], o['text']))
            per_item[field] = dict(n=len(subset), n_correct=n_correct,
                                   options=options)
        return dict(n_valid=len(valid), n_excluded=n_excluded,
                    excluded_labels=excluded_labels, per_item=per_item)

    first_agg = aggregate('first')
    reread_agg = aggregate('reread')

    def rate_of(agg, field):
        d = agg['per_item'].get(field)
        return (d['n_correct'] / d['n']) if d and d['n'] else None

    # WORST FIRST by first-pass correct rate; items with no first-pass data sort
    # last; ties fall back to QUIZ_ITEMS order (spec §2b).
    ordered = sorted(all_fields, key=lambda f: (
        rate_of(first_agg, f) if rate_of(first_agg, f) is not None else 2.0,
        item_meta.get(f, dict(order=10 ** 6))['order'],
        f))
    # "Most missed" badge: the worst up to two items that actually have a
    # first-pass mistake.
    missed = set()
    for f in ordered:
        r = rate_of(first_agg, f)
        if r is not None and r < 1.0:
            missed.add(f)
        if len(missed) >= 2:
            break

    items_out = []
    for f in ordered:
        meta = item_meta.get(f)
        drift = meta is None
        items_out.append(dict(
            field=f,
            qno=(None if drift else meta['qno']),
            prompt=(f if drift else meta['prompt']),
            answer_text=(None if drift else meta['answer_text']),
            drifted=drift,
            missed=(f in missed),
            first=first_agg['per_item'].get(f),
            reread=reread_agg['per_item'].get(f),
        ))

    def marks_for(entry):
        """field -> {chosen_text, correct} for one attempt's answers."""
        return {f: dict(chosen_text=text, correct=(f not in entry['wrong']))
                for f, text in entry['answers'].items()}

    participants = []
    for pid, rec in by_pp.items():
        info = pinfo.get(pid) or dict(label='', code=str(pid))
        has_any = bool(rec.get('first') or rec.get('reread'))
        if not has_any and not rec['unreadable']:
            continue                     # never reached the quiz — not shown
        p = dict(label=info['label'], code=info['code'],
                 unreadable=bool(rec['unreadable']),
                 first=None, first_excluded=False, reread=None, later=[])
        if rec['unreadable']:
            participants.append(p)
            continue
        fe = rec.get('first') or []
        if fe:
            if _qm_blank_submission(fe[0]['answers']):
                p['first_excluded'] = True     # force-advanced, no answer
            else:
                p['first'] = marks_for(fe[0])
            for e in fe[1:]:
                if not _qm_blank_submission(e['answers']):
                    p['later'].append(dict(**{'pass': 'first', 'n': e['n'],
                                              'items': marks_for(e)}))
        re = rec.get('reread') or []
        if re:
            if not _qm_blank_submission(re[0]['answers']):
                p['reread'] = marks_for(re[0])
            for e in re[1:]:
                if not _qm_blank_submission(e['answers']):
                    p['later'].append(dict(**{'pass': 'reread', 'n': e['n'],
                                              'items': marks_for(e)}))
        participants.append(p)

    # Ordered by the DISPLAYED name, naturally, unlabelled last — the same rule
    # the main table reads down (sort_rows_by_displayed_name).
    participants.sort(key=lambda p: (
        1 if not p['label'] else 0,
        natural_label_key(p['label'] or p['code'])))

    title = str(session.config.get('display_name', '')
                or session.config.get('name', ''))
    return dict(
        available=True,
        session=dict(code=str(session.code), title=title),
        passes=dict(
            first=dict(n_valid=first_agg['n_valid'],
                       n_excluded=first_agg['n_excluded'],
                       excluded_labels=first_agg['excluded_labels']),
            reread=dict(n_valid=reread_agg['n_valid'],
                        n_excluded=reread_agg['n_excluded'],
                        excluded_labels=reread_agg['excluded_labels'],
                        # "no re-read attempts yet" is shown as its own state,
                        # never as 0/0 (spec §2d).
                        empty=(reread_agg['n_valid'] == 0
                               and reread_agg['n_excluded'] == 0)),
        ),
        items=items_out,
        participants=participants,
        generated=int(time.time()),
    )


def _non_sepa_ids(session) -> set:
    """participant_ids whose SEPA check came back NEGATIVE — the Non-SEPA
    CONDITION pill's data. **LAB SESSIONS ONLY** (Julian, 2026-08-13).

    The pill exists because a non-SEPA transfer may not work at all, which the
    operator wants to know BEFORE the participant leaves the room — including
    on a finished row, which is why it is a condition, not an outcome.

    Three deliberate narrowings, each Julian's call, none to be widened:
      * `sepa == 0` ONLY. `sepa` is nullable and NULL means the check NEVER
        RAN (every Prolific participant, and any config with
        collect_outro_bank_details off — see docs/CODEBOOK.md's three-state note). Null
        must read as NO PILL: absence of a check is not a payment problem.
      * NO pill for a non-Dutch but in-SEPA account (`sepa == 1`). There is no
        yellow payment state — the bank form's BIC rule already handled the
        non-Dutch case (outro.Demographics.error_message), and that rule is a
        DIFFERENT question from this one; do not collapse the two predicates.
      * Lab sessions only. Prolific participants are never asked for bank
        details, so even a hand-edited `sepa=0` row in a Prolific session gets
        no pill — payment there goes through the platform, and the pill would
        send an operator chasing a form that does not exist.

    Defensive like _earnings_map: any failure degrades to "no pills", never a
    dead dashboard."""
    out = set()
    try:
        from core import common
        if not common.is_lab(session.config):
            return out
        from otree.common import get_models_module
        from otree.database import db
        Player = get_models_module('outro').Player
        for row in db.query(Player).filter(Player.session_id == session.id):
            if row.field_maybe_none('sepa') == 0:
                out.add(row.participant_id)
    except Exception:
        logger.exception('[dashboard] sepa read failed')
    return out


def _count_or_none(value):
    """A stored count as an int >= 1, else None (no pill). Blank, zero,
    garbage and a negative all read as nothing to show."""
    try:
        n = int(value or 0)
    except Exception:
        return None
    return n if n >= 1 else None


def _no_observations() -> dict:
    """The all-empty observation keys: no pill of any kind."""
    return dict(ai_marker_count=None, ai_marker_max=None, ai_marker_level=None,
                ai_marker_showing=False, ai_marker_before=None,
                side_panel_count=None, side_panel_suspect=False)


def _pre_agreement_showings(v):
    """How many marker showings the `before` pages logged (phase 'shown',
    mode agentmarker.PRE_MODE), as an int >= 1, else None. Each entry is one
    deduped (event_id, 'shown') — agentmarker.apply logs a resend once — so
    this is a count of entries, not of re-reports. Never raises."""
    try:
        from aidetection import agentmarker
        log = v.get(agentmarker.LOG_FIELD) or []
        n = sum(1 for e in log if isinstance(e, dict)
                and e.get('phase') == 'shown'
                and e.get('mode') == agentmarker.PRE_MODE)
    except Exception:
        return None
    return n if n >= 1 else None


def _online_observations(v, pp, ctx, terminal, finished) -> dict:
    """THE SCREEN RECORDER'S LIVE ONLINE OBSERVATIONS for one row, next to the
    tab count (.claude/decisions/dashboard.md, 2026-12-07). Keys:

      ai_marker_count     agent_marker_count (aidetection/agentmarker.py):
                          distinct COUNTED showings of an AI-panel marker, the
                          number the marker rule itself counts and removes on.
                          Pre-agreement sightings are logged but never
                          counted, so they are not here either: one
                          definition of "a showing", the rule's.
      ai_marker_max       the removal limit, ONLY while the row can still be
                          removed by it: level 'remove' (the 'exclude' alias
                          = max 1) on an active row. At 'warn' (never
                          removes) and 'record', and once finished or ended,
                          a bare count: "1 of 2" must mean "one more and they
                          are out", like the tab count's "of".
      ai_marker_level     the session's marker level after the lab cap
                          ('record' | 'warn' | 'remove'), for the tooltip.
      ai_marker_showing   a counted showing is OPEN on the page the
                          participant is on now (agentmarker._open_index, the
                          rule's own reading of "still showing"); active rows
                          only, so a showing left open by a closed tab cannot
                          shout forever.
      ai_marker_before    showings seen on the `before` pages, BEFORE the
                          agreement (agent_marker_log entries phase 'shown',
                          mode 'pre_agreement': logged, never counted, nobody
                          warned). Shown because Julian asked for them
                          (2026-12-07), but kept APART from the counted number:
                          informational only, never part of the "of N".
      side_panel_count    screen_side_panel_count (screenrec.reader_columns):
                          departures past the threshold with the tab VISIBLE.
                          The side-panel trigger is record-only, always.
      side_panel_suspect  screen_side_panel == 'suspect' (a viewport shrink
                          with a visible-tab focus loss or a right-edge exit
                          on one page load). A reading, never a verdict.

    THE STORED FIELDS ONLY, read from the raw vars blob `v` (the dirty-flag
    rule at the top of _participant_row; agentmarker._read / screenrec._read
    exist for the same reason). Both are refreshed by the recorder on every
    batch it ingests, so the 2-second poll shows them live.

    ONLINE ONLY: a lab session ships nothing here (ctx['online_obs']), whatever
    is stored. CONDITIONS, NOT OUTCOMES: they stay on a finished row and on a
    row that ended for another reason; only the marker's own removal (exit -9,
    or the flag) drops the marker count, because the terminal 🤖 pill says it.
    Never raises: a failure is no pill."""
    out = _no_observations()
    try:
        if not ctx.get('online_obs'):
            return out
        active = terminal is None and not finished
        level = ctx.get('marker_level') or 'off'
        marker_dq = (terminal == 'agent_marker'
                     or bool(v.get('agent_marker_disqualified')))
        count = _count_or_none(v.get('agent_marker_count'))
        if count is not None and level != 'off' and not marker_dq:
            out['ai_marker_count'] = count
            out['ai_marker_level'] = level
            if active and level == 'remove':
                out['ai_marker_max'] = ctx.get('marker_max')
        if level != 'off' and not marker_dq:
            out['ai_marker_before'] = _pre_agreement_showings(v)
            if out['ai_marker_before'] is not None:
                out['ai_marker_level'] = level
        if active and level != 'off' and not marker_dq:
            try:
                from aidetection import agentmarker
                open_idx = agentmarker._open_index(
                    v.get(agentmarker.LOG_FIELD) or [])
                if open_idx is not None and open_idx == int(pp._index_in_pages):
                    out['ai_marker_showing'] = True
                    out['ai_marker_level'] = level
            except Exception:
                pass
        out['side_panel_count'] = _count_or_none(v.get('screen_side_panel_count'))
        out['side_panel_suspect'] = (v.get('screen_side_panel') == 'suspect')
    except Exception:
        logger.exception('[dashboard] online observations failed')
        return _no_observations()
    return out


def _participant_row(pp, ctx, now) -> dict:
    """ONE ROW of the dashboard, as a plain dict. THE extension point:
    everything returned here reaches the /data JSON verbatim.

    Reads participant vars via ``pp._vars``, NOT the ``pp.vars`` property —
    and that is rule 1, not style. The property is a WRITE in disguise:
    ``MixinVars.vars`` calls ``self._vars.changed()`` on every READ (verified
    against oTree 6.0.15, otree/database.py), flagging the pickled column
    dirty so the commit middleware would rewrite every participant row on
    every poll. Same bytes back, but thousands of pointless UPDATEs per
    session — and "writes nothing, ever" means nothing. The app-code rule
    ("always participant.vars.get()", CLAUDE.md) is about the KeyError
    descriptor trap and does not apply here: ``_vars`` is the same dict,
    minus the dirty flag. Field access like ``pp.vars.get(...)`` is still
    what everything OUTSIDE this module must use.
    """
    from core import common   # local, like every common/settings import in this
    # module — the dashboard must stay importable with oTree absent
    # (the _FALLBACK_EXIT_CODES reasoning); the stage-name constants
    # (common.STAGE_*) are only needed at request time.
    v = pp._vars or {}
    stamps = dict(v.get('stage_timestamps') or {})
    codes = ctx['exit_codes']
    exit_code = v.get('exit_code')

    # --- terminal state: checked FIRST, it overrides everything -------------
    # (A disqualified participant walks on to the Ended page, so their page
    # position alone would read as "questionnaire" — one situation, two
    # meanings. The flags are the authoritative record; position is not.)
    # TWO SIGNALS, DELIBERATELY BOTH, and neither is redundant.
    #
    #   THE FLAGS are authoritative for the four endings this template ships and
    #   are what has always been read here: they are written by the code path
    #   that ends the participant, and they are true even in the moment before
    #   the exit code lands.
    #   THE EXIT CODE is the ENUMERABLE one. It is the only signal a fork's new
    #   ending has, because a fork cannot add a branch to a chain in this file —
    #   that is the whole point of generating endings from the table.
    #
    # So the flags run first (unchanged behaviour, nothing regresses), and the
    # code answers for everything they do not name. Where both speak and
    # DISAGREE that is real drift, and it is surfaced rather than quietly
    # resolved — see `ending_mismatch` below.
    terminal = None
    if v.get('screenout_active'):
        terminal = 'screened_out'
    elif v.get('tab_monitor_disqualified'):
        terminal = 'tab_monitor'
    elif v.get('comprehension_disqualified'):
        terminal = 'comprehension'

    # The code's own verdict: the NAME of any code whose kind is 'premature'.
    # `_by_code` covers every shipped ending AND every code a fork adds, so
    # nothing can fall through and be counted as a finisher (which is exactly
    # what used to happen — see the ENDINGS header at the top of this file).
    code_terminal = None
    if exit_code is not None:
        name = ctx['code_names'].get(exit_code)
        if name is not None:
            if ending_kind(name, ctx['exit_meta']) == 'premature':
                code_terminal = name
        else:
            # A code in NOBODY's table: not in EXIT_CODES at all. It cannot be a
            # normal finish unless something says so, and nothing has, so it is
            # premature (UNDECLARED_KIND) and it gets a name derived from its
            # number. It must never vanish into the finished set.
            code_terminal = f'code_{exit_code}'

    ending_mismatch = bool(terminal and code_terminal
                           and terminal != code_terminal)
    if terminal is None:
        terminal = code_terminal

    # --- finished ------------------------------------------------------------
    # Only meaningful with no terminal state: a disqualified participant also
    # runs past the last page index once the ending is behind them, and that
    # must not read as DONE (the same collapsed-distinction as identity's
    # finished-vs-terminal).
    finished = False
    if terminal is None:
        idx, last = pp._index_in_pages, pp._max_page_index
        # `codes['finished']` became a SET of codes (ctx['finished_codes']): a
        # study declaring kind='finished' on its own code makes that code a real
        # completion here, not just a colour. See codes_of_kind().
        finished = (
            exit_code in ctx['finished_codes']
            or common.STAGE_FINISHED in stamps
            or (isinstance(idx, int) and isinstance(last, int)
                and pp.visited and idx > last)
        )

    # --- the timeline step the marker occupies -------------------------------
    timeline = ctx['timeline']
    if terminal is not None:
        step = _reached_step(terminal, stamps, timeline, v)
    elif finished:
        step = DONE_STEP
    else:
        step = _position_step(pp, timeline)
    app = app_of_step(timeline, step)
    app_info = timeline['apps'].get(app)

    # --- round progress, carried inside the marker ---------------------------
    # For ANY multi-round app, as that app declares (C.MONITOR_ROUNDS; see the
    # timeline section): "2 of 10", or "2", or nothing. Active rows only — a
    # terminal or finished row's marker is its outcome. The round is capped at
    # the fraction's total, because an app that runs fewer rounds than it
    # imported keeps counting `_round_number` through the skipped ones.
    round_shown = round_total = None
    if (app_info and app_info['rounds_mode'] != 'hidden'
            and terminal is None and not finished):
        r = pp._round_number
        round_shown = int(r) if isinstance(r, int) and r >= 1 else 1
        cap = app_info['rounds_total'] or app_info['num_rounds']
        if cap:
            round_shown = min(round_shown, cap)
        round_total = app_info['rounds_total']

    # --- quiz cell ------------------------------------------------------------
    quiz = _quiz_cell(v, stamps, step, terminal, ctx['quiz_max_failures'],
                      ctx['quiz_outcomes'].get(pp.id), ctx['through_quiz'])

    # --- INTRO TIME: the whole intro app, both rounds -------------------------
    intro = _intro_seconds(stamps, step, terminal, finished, now)

    # --- TOTAL TIME: first stamp -> now (live) / to the study's end (frozen) --
    # The companion timer to intro (Julian, 2026-08-23): pill 1 is intro (freezes
    # at the intro boundary), pill 2 is this — the whole time since they started,
    # intro INCLUDED, still counting for an active row. See _total_seconds for
    # exactly which moment starts it and which stops it per outcome.
    total = _total_seconds(stamps, terminal, finished, now)

    # --- amber: too long IN THIS PHASE, against the phase's threshold --------
    # _last_page_timestamp is stamped by oTree when the participant lands on a
    # page, so (now - it) is time on the CURRENT page. Only an ACTIVE row can
    # stall: terminal and finished rows are not waiting on anything, and a
    # never-arrived row has no page to be stuck on.
    # The threshold comes from the row's own step (round-2 item 6); the ELAPSED
    # it is compared against is per phase too (the pills change, 2026-08-13) —
    # see _stall_elapsed for which phase counts a page, a round or the whole
    # block, and why.
    seconds_on_page = None
    ts = pp._last_page_timestamp
    if pp.visited and isinstance(ts, int) and ts > 0:
        seconds_on_page = max(0, int(now) - ts)
    active = pp.visited and terminal is None and not finished
    stall_limit = ctx['stall_seconds'].get(step, DEFAULT_STALL_SECONDS)
    stall_elapsed = _stall_elapsed(app, app_info, stamps, intro,
                                   seconds_on_page, now)
    stalled = bool(active and stall_elapsed is not None
                   and stall_elapsed >= stall_limit)

    # --- finished HERE but never clicked back to the platform ----------------
    # A participant who reached Results is `finished` in our data — but on
    # Prolific their submission stays open until they click "Back to Prolific",
    # and an open submission is an UNPAID one that this table otherwise renders
    # as a normal finisher. The stamp is best-effort instrumentation
    # (outro.results_live_method), so this pill is a prompt to look, never a
    # verdict.
    #
    # GATED ON prolific_completion_redirects, EXPLICITLY, AND THE GATE IS THE
    # POINT (Julian, 2026-08-13) — do not "simplify" this to
    # finished-and-not-returned: with redirects off there is NO button to have
    # clicked, so the flag would be meaningless and would fire on every lab
    # participant forever. The grace period exists because a completer reading
    # their receipt has legitimately not clicked yet (see
    # DASHBOARD_RETURN_GRACE_SECONDS in settings.py). A legacy row whose
    # `finished` was derived without a stamp never flags — no clock to judge.
    awaiting_return = False
    if finished and ctx['completion_redirects']:
        fin_ts = stamps.get(common.STAGE_FINISHED)
        awaiting_return = bool(
            isinstance(fin_ts, (int, float))
            and (now - fin_ts) >= ctx['return_grace']
            and common.STAGE_PROLIFIC_RETURN_CLICKED not in stamps)

    # --- tab-monitor violations while they CLIMB -----------------------------
    # Until now the operator saw only the disqualification, after it happened.
    # Ship the server-authoritative count (common.focus_live_method's
    # tab_monitor_focus_loss_count) with the configured limit next to it, so somebody at 2
    # of 3 can be spoken to BEFORE ejection. Active rows only: once terminal
    # the DQ pill says it, and a finisher is past intervening — the count
    # itself stays in the export either way. None (not 0) when there is
    # nothing to show, so the client renders no pill at all.
    monitor_count = None
    if ctx['tab_monitor_on'] and terminal is None and not finished:
        try:
            c = int(v.get('tab_monitor_focus_loss_count') or 0)
        except Exception:
            c = 0
        if c >= 1:
            monitor_count = c

    obs = _online_observations(v, pp, ctx, terminal, finished)

    # --- entry-only: de-emphasised, and hideable by the header toggle --------
    # NOT-ARRIVED ONLY (changed 2026-08-12 on review, from "anyone whose step
    # is entry"): a participant sitting on the consent page is a PRESENT
    # person, and dimming them makes them look absent — the opposite of what
    # an operator scanning the room needs. The dim treatment means "nobody is
    # here", nothing else. Terminal rows are still never entry-only — a
    # screen-out must not be hideable by accident.
    entry_only = terminal is None and not finished and not pp.visited

    row = dict(
        # THE TREATMENT CELL this participant holds, '' if none yet. Read from
        # the raw vars blob like everything else here (the dirty-flag rule at the
        # top of this function), and used to split the FINISHED figure per cell.
        treatment=str(v.get('treatment_group') or ''),
        # Row identity: participant.label — the seat number in the lab, the
        # Prolific ID online. code is the fallback the operator can still act
        # on when no label exists yet (bare-link entry before the ID page).
        label=str(pp.label or ''),
        code=str(pp.code),
        arrived=bool(pp.visited),
        step=step,
        # The marker's round (None = no round shown) and, for a 'fraction'
        # app, the total it is "of". Two keys rather than a pre-formatted
        # string so the client and the tests read the same numbers.
        round=round_shown,
        round_total=round_total,
        terminal=terminal,
        # FROM THE TABLE, with the per-field fallbacks: a declared emoji, else
        # NONE (never a placeholder glyph — the gap is the signal), and a
        # declared label, else the code's own key plus its number.
        terminal_emoji=(ending_emoji(terminal, ctx['exit_meta'])
                        if terminal else None),
        terminal_label=(ending_label(terminal, exit_code, ctx['exit_meta'])
                        if terminal else None),
        # Which ENDED-EARLY group this ending belongs to: 'entry', 'started', or
        # None for UNCLASSIFIED. Never guessed.
        terminal_when=(ending_when(terminal, ctx['exit_meta'])
                       if terminal else None),
        # The flags and the exit code named DIFFERENT endings. A dashboard-map
        # defect channel, like unmapped_app — not a participant problem.
        ending_mismatch=ending_mismatch,
        # NO EXIT_CODE_META ENTRY AT ALL. Not the same as "declared but with no
        # emoji", which is a legitimate half-declaration; this is the code
        # nobody has described, running on every fallback at once.
        ending_undeclared=bool(terminal
                               and terminal not in ctx['exit_meta']),
        finished=finished,
        quiz=quiz,
        # INTRO TIME (round-2 item 5) — renamed from instructions_*, and a
        # different measurement, not just a different label: see _intro_seconds.
        intro_seconds=intro['seconds'],
        intro_live=intro['live'],
        # TOTAL TIME (2026-08-23) — pill 2 of the per-participant timer. Always
        # >= intro_seconds (see _total_seconds); live=True keeps counting in the
        # client, so the operator can watch how long the study is taking in real
        # time. Frozen (live=False) once the participant has finished or ended.
        total_seconds=total['seconds'],
        total_live=total['live'],
        earnings=ctx['earnings'].get(pp.id),
        seconds_on_page=seconds_on_page,
        stalled=stalled,
        # Which threshold this row is judged against, so the state cell can name
        # it — "8:12 on page" means nothing without "…and the limit here is 3m".
        stall_limit=stall_limit,
        # THE NUMBER THE THRESHOLD ACTUALLY JUDGED, which is also the number
        # the timing pill SHOWS — one value for display and detection, so the
        # pill can never say "Intro 12:00" about a verdict reached on some
        # other quantity. stall_section is the phase name written next to it.
        stall_elapsed=stall_elapsed,
        stall_section=(app_info['section'] if app_info
                       else UNMAPPED_SECTION_LABEL if step == UNMAPPED_STEP
                       else str(step)),
        # Non-SEPA CONDITION pill (lab only; sepa == 0 only — see
        # _non_sepa_ids for the three deliberate narrowings). A condition, not
        # an outcome: it stays True on a finished row.
        non_sepa=bool(pp.id in ctx['non_sepa']),
        # Finished but no "Back to Prolific" click recorded (redirect sessions
        # only — see the gate comment above, which is load-bearing).
        awaiting_return=awaiting_return,
        # Tab-monitor count while climbing, with the limit it climbs towards
        # (config value, never a number in the markup).
        monitor_count=monitor_count,
        monitor_max=ctx['tab_monitor_max'],
        # THE ONLINE OBSERVATIONS from the screen recorder, next to the tab
        # count (see _online_observations): AI-panel marker showings and
        # side-panel departures. None / False = no pill.
        **obs,
        entry_only=entry_only,
        # WHO THIS PARTICIPANT IS WAITING ON, as display names — [] for
        # everybody on this template, which ships no wait pages (see
        # _waiting_for, and .claude/decisions/dashboard.md). Only an ACTIVE row can be waiting:
        # a finished or terminal participant is not blocked on anybody, and a
        # stale value must not outlive the wait.
        waiting_for=(_waiting_for(v, ctx['names'])
                     if (terminal is None and not finished) else []),
        current_page=str(pp._current_page_name or ''),
        # The app name ONLY when it could not be placed on the timeline (it is
        # not in this session's app_sequence), so the operator is told which.
        # None on every normal row: this is a "something is wrong" channel, not
        # a general-purpose app column.
        unmapped_app=(str(pp._current_app_name or '')
                      if step == UNMAPPED_STEP else None),
        # ADD A COLUMN HERE: compute it defensively (a failure must blank the
        # cell, not kill the row), add the <th> in _COLGROUP_HTML and the cell
        # branch at ADD A COLUMN HERE (render) in _PAGE_HTML below.
    )
    return row


def _position_step(pp, timeline) -> str:
    """Which step a LIVE participant's marker occupies, from oTree's own page
    cursor (app + page name, updated as each page renders). The marker
    advances exactly when a step completes, because completing it is what
    moves the cursor onto the next block's first page.

    THREE OUTCOMES, KEPT APART ON PURPOSE (see UNMAPPED_STEP):
      * a page in an app of THIS session -> that app's step (or, for a split
        app, the sub-step listing the page; an unlisted page -> its first)
      * no cursor written yet            -> the FIRST step, where they are
      * a page in any OTHER app          -> UNMAPPED_STEP, a visible non-answer
    """
    first = timeline['steps'][0]['id'] if len(timeline['steps']) > 1 else None
    if not pp.visited:
        return first or UNMAPPED_STEP
    app = pp._current_app_name or ''
    page = pp._current_page_name or ''
    if not app:
        # Arrived, but oTree has not written a cursor yet. This is genuinely
        # the start of the flow, not an unknown position — the first step is a
        # fact here, which is why it is NOT the unmapped case.
        return first or UNMAPPED_STEP
    if app not in timeline['apps']:
        return UNMAPPED_STEP
    split = PAGE_SPLIT_STEPS.get(app)
    if split:
        for sid, _label, pages in split:
            if page in pages:
                return sid
        return split[0][0]
    return app


# WHERE A TERMINAL ROW HAD REACHED: the stage stamps that mark a step as
# COMPLETED, in the template's vocabulary (common.STAGE_*). NAME-BOUND: each is
# written by one template app (consent by `before`, the next two by `intro`,
# task_done by `main`), so an app with no stamp of its own is located only by
# being the step after the last completed one. A consent stamp counts as
# leaving `before` — what the marker has always shown for an ending after
# consent.
_COMPLETION_STAMPS = (
    ('STAGE_CONSENT', 'before'),
    ('STAGE_INSTRUCTIONS_DONE', 'instructions'),
    ('STAGE_QUIZ_DONE', 'quiz'),
    ('STAGE_TASK_DONE', 'main'),
)


def _steps_through(timeline, step) -> frozenset:
    """Every step id up to and including `step`; empty if it is not there."""
    ids = step_ids(timeline)
    if step not in ids:
        return frozenset()
    return frozenset(ids[:ids.index(step) + 1])


def _reached_step(terminal, stamps, timeline, v=None) -> str:
    """Where the marker HAD REACHED when a terminal state ended the session —
    the step the emoji fills. Evidence, not page position: a disqualified
    participant's position has already moved on to the ending pages.

    Screen-out and declined consent can only happen at entry (the `before`
    app's step, or the first step if a study renamed it). Comprehension DQ can
    only happen on the quiz (its quiz_done stamp fires on the same submit that
    disqualifies, so the stamp alone would claim the step after it).
    Everything else is the step AFTER the furthest one a stamp says was
    completed — and for a tab-monitor DQ, also at least the step holding the
    page where the disqualifying focus loss was recorded (server-side page
    name, `tab_monitor_focus_events`), which is what places a DQ correctly when
    a study inserts an app with no stamps between the quiz and the task.
    """
    from core import common   # local, like every common/settings import in this
    # module — the dashboard must stay importable with oTree absent
    # (the _FALLBACK_EXIT_CODES reasoning); the stage-name constants
    # (common.STAGE_*) are only needed at request time.
    ids = step_ids(timeline)
    first = ids[0] if len(ids) > 1 else DONE_STEP
    if terminal in ('screened_out', 'no_consent'):
        return steps_of_app('before')[0] if 'before' in timeline['apps'] \
            else first
    if terminal == 'comprehension' and 'quiz' in ids:
        return 'quiz'
    reached = 0
    for stamp_name, done_step in _COMPLETION_STAMPS:
        if (getattr(common, stamp_name) in stamps and done_step in ids):
            reached = max(reached, ids.index(done_step) + 1)
    if terminal == 'tab_monitor' and v:
        located = _focus_loss_step(v, timeline)
        if located in ids:
            reached = max(reached, ids.index(located))
    return ids[min(reached, len(ids) - 1)] if ids else UNMAPPED_STEP


def _focus_loss_step(v, timeline):
    """The step holding the page of the LAST ejecting-phase focus loss, or
    None. Only the 'task' region counts — that is the region whose count
    disqualifies; the outro's record-only events happen AFTER an ejection, on
    the ending pages, and would drag the marker there."""
    events = v.get('tab_monitor_focus_events') or []
    page = None
    for event in reversed(list(events)):
        if isinstance(event, dict) and event.get('region') == 'task':
            page = event.get('page')
            break
    if not page:
        return None
    found = []
    for app in timeline['apps']:
        try:
            names = _page_names(app)
        except Exception:
            continue
        if page in names:
            found.append(app)
    if len(found) != 1:                 # unknown or ambiguous: no claim
        return None
    app = found[0]
    split = PAGE_SPLIT_STEPS.get(app)
    if split:
        for sid, _label, pages in split:
            if page in pages:
                return sid
        return split[0][0]
    return app


def _page_names(app) -> set:
    """The page class names in an app's page_sequence (oTree's
    `_current_page_name` is the class name)."""
    import importlib
    for name in (app, f'{app}.pages'):
        try:
            seq = getattr(importlib.import_module(name), 'page_sequence', None)
        except Exception:
            continue
        if seq:
            return {getattr(p, '__name__', str(p)) for p in seq}
    return set()


def _quiz_cell(v, stamps, step, terminal, max_failures, last_attempt_passed,
               through_quiz=frozenset(('before', 'instructions', 'quiz'))) -> dict:
    """The quiz-attempts cell: white before any attempt, filling as wrong
    attempts rise, RED at quiz_comprehension_max_failures, GREEN with the attempt
    count once passed (so 1 = passed first try), and VIOLET-BORDERED "forced"
    when the participant left the quiz without ever answering it correctly.

    `comprehension_failed_attempts` counts WRONG submissions (intro.quiz.error_message), so
    the green count is comprehension_failed_attempts + 1: the wrong ones plus the one that
    passed. `quiz_done` alone is not "passed": it is stamped on ANY exit from
    the quiz page, including the lab's re-read detour and the disqualifying
    submit — so passed additionally requires having moved past the
    instructions/quiz block with no comprehension DQ.

    THE FORCED STATE (added 2026-08-13; the full trace is question B in
    _ai/change_requests_round2.md, local only). Being past the quiz was ALSO
    not "passed":
    an experimenter using the admin panel's "advance slowest participants"
    pushes a participant past it having answered nothing, and the row then
    claimed a pass — for every participant at once, since that button advances
    everyone at the same index. `last_attempt_passed` (from
    _quiz_outcome_map) is the only thing that distinguishes them: it is
    False when the LAST graded submission still had items wrong.

    It is deliberately NOT rendered as a failure. Nothing is wrong with the
    PARTICIPANT — an operator did this on purpose — so the cell says "forced",
    in the same violet the dashboard already uses for "something here is not a
    participant behaviour". `None` (nothing graded, e.g. a DEBUG clickthrough
    with quiz_verify off) leaves the old behaviour exactly as it was: no
    evidence is not evidence of a force-advance.
    """
    from core import common   # local, like every common/settings import in this
    # module — the dashboard must stay importable with oTree absent
    # (the _FALLBACK_EXIT_CODES reasoning); the stage-name constants
    # (common.STAGE_*) are only needed at request time.
    attempts_wrong = int(v.get('comprehension_failed_attempts', 0) or 0)
    past_quiz = (
        common.STAGE_QUIZ_DONE in stamps
        and terminal != 'comprehension'
        and step not in through_quiz
    )
    forced = bool(past_quiz and last_attempt_passed is False)
    passed = past_quiz and not forced
    if forced:
        state = 'forced'
    elif passed:
        state = 'green'
    elif terminal == 'comprehension' or (
            max_failures and attempts_wrong >= max_failures):
        state = 'red'
    elif attempts_wrong > 0:
        state = 'progress'
    else:
        state = 'idle'
    fill = 0.0
    if max_failures:
        fill = min(1.0, attempts_wrong / max_failures)
    return dict(
        state=state,
        attempts_wrong=attempts_wrong,
        display=(attempts_wrong + 1) if passed else attempts_wrong,
        fill=round(fill, 3),
    )


def _intro_seconds(stamps, step, terminal, finished, now) -> dict:
    """INTRO TIME: the WHOLE time inside the `intro` app, across BOTH rounds —
    from leaving the `before` app until the quiz is finished with (Julian,
    2026-08-13, round-2 item 5). Live while the participant is still in there.

    WHAT CHANGED, AND WHY IT IS A DIFFERENT STATISTIC, NOT A RENAME. The old
    measure ran to `instructions_done` and stopped, explicitly excluding the
    re-read; so a lab participant who read the instructions, failed the quiz,
    re-read everything and passed on the second pass was reported as having
    spent only the first read. The number Julian wants is the total cost of the
    comprehension block, which is precisely the part that a failed quiz makes
    longer. Under this definition a re-read after a failed quiz KEEPS COUNTING,
    which is the point of it.

    THE START is `left_before_app`, written by every page of the `before` app
    and overwritten each time (common.stamp_left_before_app), so it is the
    moment they left the entry block whichever pages that config shows.
    The max() over the three older entry stamps is kept as a FALLBACK for
    participants who were already mid-flow when this was deployed — they have
    no `left_before_app` stamp and never will, and the alternative is a blank
    column for exactly the people an operator is watching most closely. New
    participants never reach it.

    THE END is `quiz_done`, which `stamp_stage` OVERWRITES, so its value is the
    LAST exit from the quiz page — round 2's for a re-reader, round 1's for
    everybody else. But the stamp alone cannot end the measurement: a
    re-reader has a round-1 `quiz_done` while still sitting in the
    instructions. So the clock stops only once the participant is out of the
    intro block (or terminal, or finished), and runs live until then. That is
    the one subtlety in this function; do not "simplify" it to reading the
    stamp.
    """
    from core import common   # local, like every common/settings import in this
    # module — the dashboard must stay importable with oTree absent
    # (the _FALLBACK_EXIT_CODES reasoning); the stage-name constants
    # (common.STAGE_*) are only needed at request time.
    start = stamps.get(common.LEFT_BEFORE_APP_STAGE)
    if not isinstance(start, (int, float)):
        start = max(
            (t for k in (common.STAGE_CONSENT, common.STAGE_CONFIRM_ID,
                         common.STAGE_TAB_MONITOR_AGREED)
             for t in [stamps.get(k)] if isinstance(t, (int, float))),
            default=None,
        )
    if start is None:
        return dict(seconds=None, live=False)
    in_intro = step in steps_of_app('intro')    # its split sub-steps
    if in_intro and terminal is None and not finished:
        return dict(seconds=max(0, int(now - start)), live=True)
    end = stamps.get(common.STAGE_QUIZ_DONE)
    if isinstance(end, (int, float)) and end >= start:
        return dict(seconds=int(end - start), live=False)
    # Out of the intro block with no quiz stamp: a screen-out or a declined
    # consent never got there, and reporting 0 would be a claim about time they
    # never spent.
    return dict(seconds=None, live=False)


def _total_seconds(stamps, terminal, finished, now) -> dict:
    """TOTAL TIME: from the participant's FIRST recorded stage stamp until now
    (live) or until they left the study (frozen). Companion to _intro_seconds,
    and the same shape: ``dict(seconds=…|None, live=bool)``.

    IT INCLUDES THE INTRO TIME, BY CONSTRUCTION, AND ALWAYS EXCEEDS IT (Julian's
    "not time since intro ended"). The intro clock's START is `left_before_app`
    (or, as a fallback, one of the entry stamps), and EVERY one of those is a
    key in `stamps`; total's start is the MINIMUM stamp, so it is at or before
    the intro start on every row and total >= intro always. Pill 2 can never
    read shorter than pill 1.

    THE MOMENT THE CLOCK STARTS — the earliest stage timestamp
    (``min(stamps.values())``). That is the first moment we have evidence the
    participant advanced a page, i.e. began the study, and it is the SAME anchor
    the overview's EXPERIMENT figure uses (`_time_summary`, min stamp -> finished
    stamp), so a finished row's total pill equals that participant's contribution
    to the experiment average. Arrival itself is deliberately NOT the start:
    nothing writes an arrival timestamp into `stage_timestamps`, and the brief is
    to start from what is already recorded rather than invent state. So a
    participant who has arrived but not yet submitted a single page has no total
    yet (no pill) — exactly as they have no intro time yet.

    THE MOMENT THE CLOCK STOPS — decided HERE, explicitly, per outcome:
      * ACTIVE (no terminal state, not finished) -> LIVE. Counts to `now` and
        keeps counting; the client ticks it every second between polls.
      * FINISHED -> frozen at the `finished` stamp (STAGE_FINISHED). Chosen over
        "the last stamp" so this equals the overview's EXPERIMENT duration to the
        second — Results computes `earned` and stamps `finished` together, and a
        later `prolific_return_clicked` stamp (receipt-reading time) must NOT be
        billed to the study.
      * TERMINAL (screened out / comprehension DQ / tab-monitor DQ) -> frozen at
        the LAST recorded stamp (``max(stamps.values())``). A terminal
        participant has no `finished` stamp, and there is no dedicated
        ejection-moment stamp, so the last thing they completed is the closest
        evidence of when they left. KNOWN LIMITATION, stated because it is a
        deliberate choice not an oversight: a tab-monitor DQ can fire on a page
        whose stage was never stamped, so this can UNDER-count that final page by
        the time spent on it. It never OVER-counts, and it never claims time we
        cannot see — the honest failure direction (see the ENDINGS header).

    Defensive like _intro_seconds: no usable stamps, or an incoherent end before
    the start, degrade to no pill (seconds=None), never a raise — the
    instrumentation-must-never-break-a-page rule, applied at cell granularity.
    """
    from core import common   # local, like every common/settings import in this
    # module — the dashboard must stay importable with oTree absent
    # (the _FALLBACK_EXIT_CODES reasoning); the stage-name constants
    # (common.STAGE_*) are only needed at request time.
    values = [t for t in stamps.values() if isinstance(t, (int, float))]
    if not values:
        return dict(seconds=None, live=False)
    start = min(values)
    if terminal is None and not finished:
        return dict(seconds=max(0, int(now - start)), live=True)
    end = stamps.get(common.STAGE_FINISHED)
    if not isinstance(end, (int, float)):
        end = max(values)
    if end < start:                          # incoherent stamps -> no claim
        return dict(seconds=None, live=False)
    return dict(seconds=int(end - start), live=False)


def _stall_elapsed(app, app_info, stamps, intro, seconds_on_page, now):
    """The elapsed time the phase threshold is judged against — and the number
    the timing pill SHOWS, so display and detection cannot disagree (the pills
    change, 2026-08-13: the warning names the SECTION and the elapsed IN it).

    PER APP, matching what each threshold MEANS in settings.py — the elapsed
    and the threshold must measure the same thing, or the colour is unreadable.
    THE DEFAULT, for every app including a fork's new one, is TIME ON THE
    CURRENT PAGE. Two template apps have a phase clock instead (`clock ==
    'phase'`, decided per session in timeline_for_apps — see PHASE_CLOCK_APPS):

      * before — page time. The 60s entry threshold is a per-page number:
        cumulative time across the entry block includes reading the consent
        text, which legitimately takes minutes, so a block-level 60s would
        flag every careful reader.
      * intro — the WHOLE intro app so far (the live intro clock,
        _intro_seconds — one implementation, not a second stopwatch). The 480s
        threshold is documented as "instructions + quiz, whole intro app";
        judging it against one page under-fired: somebody could sit 7 minutes
        on each half and never trip a per-page check.
      * main — page time, because the threshold is PER SINGLE ROUND ("A STUDY
        WITH A LONGER TASK PAGE MUST RAISE THIS", settings.py) and a round has
        no start stamp; its decision page is where the time goes, so page time
        is the round to within a click.
      * outro — since `task_done`, the block's start stamp. The 300s threshold
        is written for the whole outro (demographics + bank form).

    Falls back to page time wherever a stamp is missing (a participant already
    mid-flow when the stamp was deployed), which is the pre-pills behaviour.
    """
    from core import common   # local, like every common/settings import in this
    # module — the dashboard must stay importable with oTree absent
    # (the _FALLBACK_EXIT_CODES reasoning); the stage-name constants
    # (common.STAGE_*) are only needed at request time.
    if not app_info or app_info['clock'] != 'phase':
        return seconds_on_page
    if app == 'intro':
        if intro['live'] and intro['seconds'] is not None:
            return intro['seconds']
        return seconds_on_page
    if app == 'outro':
        t = stamps.get(common.STAGE_TASK_DONE)
        if isinstance(t, (int, float)):
            return max(0, int(now - t))
        return seconds_on_page
    return seconds_on_page


# =============================================================================
# INSTALL — the identity.py discipline (see the module docstring for the one
# deliberate difference: the call site survives even the drift raise)
# =============================================================================

# THE ROUTE-TABLE HALF LIVES IN `otree_routes.py`, NOT HERE (2026-08-23).
#
# Appending a route to oTree is ONE concept, and since /health arrived it has
# TWO callers. The vocabulary below is re-exported rather than redefined so this
# module's existing readers, tests and messages keep their names, but there is
# exactly one implementation of "import otree.urls, tell mid-import apart from
# version drift, check the table's shape, stay idempotent, extend both the table
# and a live router". See otree_routes.py for the reasoning and the oTree
# internals it was verified against.
#
# WHAT STAYED HERE, AND WHY IT MUST: the AdminView shape check below. It is
# about WHO MAY LOOK AT THIS PAGE, which is this module's commitment and not a
# property of extra routes in general — /health deliberately has no auth at all.
from core import otree_routes

INSTALLED = otree_routes.INSTALLED            # newly appended
ALREADY = otree_routes.ALREADY                # idempotent no-op
NOT_IMPORTABLE = otree_routes.NOT_IMPORTABLE  # otree.urls not importable yet

# Route names, used for idempotency and by tests. Starlette exposes them for
# url_for, so they must not collide with oTree's own view names.
ROUTE_NAMES = ('ExperimenterDashboardIndex', 'ExperimenterDashboard',
               'ExperimenterDashboardData', 'ExperimenterDashboardQuizMistakes')

_install_log = []


def _checked_admin_view():
    """THE AUTH SHAPE CHECK, and the reason it is not in `otree_routes`.

    The endpoints subclass ``otree.views.cbv.AdminView`` and reuse its login
    cookie check. If AdminView no longer has that machinery, "reuse oTree's
    login" is silently reusing NOTHING — an unauthenticated dashboard showing
    every participant's earnings and conduct. That is the loud-drift case, so
    it raises rather than degrading.

    Called from inside the route builder handed to `otree_routes.install`, so it
    runs only when an install is really about to happen — never on the
    idempotent ALREADY path, exactly as before.
    """
    from otree.views import cbv
    AdminView = getattr(cbv, 'AdminView', None)
    if AdminView is None or not callable(
            getattr(AdminView, '_is_logged_in', None)) or not callable(
            getattr(AdminView, 'inner_dispatch', None)):
        raise RuntimeError(
            'experimenter_dashboard.install_dashboard_route: '
            'otree.views.cbv.AdminView no longer provides _is_logged_in / '
            'inner_dispatch, which are the login machinery these endpoints '
            'reuse. The installed oTree has drifted; the dashboard has NOT '
            'been installed, because installing it without a login check '
            'would expose it to participants. Re-check the admin auth flow '
            'against the installed oTree and update experimenter_dashboard.py.')
    return AdminView


def install_dashboard_route():
    """Append the dashboard routes to otree.urls.routes (and to the live app
    router, if otree.asgi has somehow already built the app — Starlette's
    Router matches against that list per request, so a late append still
    serves). Returns INSTALLED / ALREADY / NOT_IMPORTABLE.

    RAISES only on VERSION DRIFT: otree.urls loaded but `routes` is not the
    list this file was written against, or AdminView no longer carries the
    login machinery the endpoints reuse. A caller at boot must catch that
    raise and log it — the dashboard must break, never the boot (module
    docstring).

    THE DASHBOARD DOES NOT ASK FOR THE GLOBAL-LOCK EXEMPTION that /health takes
    (`otree_routes.exempt_from_global_lock`). It reads a whole session's rows,
    and the module docstring above already accepts the lock's cost as this
    feature's one real price; running unlocked would trade that for an operator
    screen reading half-committed state.
    """
    return otree_routes.install(
        ROUTE_NAMES,
        lambda: _build_routes(_checked_admin_view()),
        'experimenter_dashboard.install_dashboard_route',
        _install_log)


def dashboard_is_installed() -> bool:
    """Are the routes actually in the table right now? Never raises."""
    return otree_routes.is_installed(ROUTE_NAMES)


def install_dashboard_route_or_note():
    """THE BOOT-TIME CALL SITE WRAPPER (used at the end of outro/__init__.py).

    Installs, and NEVER raises — not even on drift. identity's assert point
    rightly fails the boot, because what it guards is a participant 500; a
    dashboard that cannot install harms nobody but the operator, and failing
    every participant's boot over an operator page would invert the module's
    own first rule. Drift is still LOUD: logged at error level and printed,
    with the reason, so the operator who finds the 404 finds this next.

    THE FAILURE MESSAGES MUST NOT INTERPOLATE URL_BASE — they use the literal
    '/experimenter_dashboard' instead. This is not cosmetic: URL_BASE is the
    likeliest symbol to BE the failure (a rename/delete of the constant is
    what makes install raise in the first place — `_ai/dashboard_blast_radius.md`
    scenario 4′), and an f-string that reads `{URL_BASE}` while REPORTING that
    very failure raises a SECOND NameError, which escapes this handler and the
    unguarded call site in outro/__init__.py and kills the boot. A
    failure-reporter that can fail on the thing it is reporting is no reporter
    at all. The literal is the same string URL_BASE holds and the same fallback
    vars_for_admin_report trusts. See .claude/decisions/dashboard.md (2026-08-17).
    """
    try:
        outcome = install_dashboard_route()
        if outcome == NOT_IMPORTABLE:
            message = (
                '[dashboard] EXPERIMENTER DASHBOARD NOT INSTALLED: otree.urls '
                'was not importable at the app-import install point, which no '
                'supported boot path should reach. Participants are '
                'unaffected; /experimenter_dashboard will 404. '
                f'Attempts: {_install_log!r}')
            logger.error(message)
            print(message, flush=True)
        return outcome
    except Exception as exc:
        message = (
            '[dashboard] EXPERIMENTER DASHBOARD NOT INSTALLED (version '
            f'drift): {exc}\nParticipants are unaffected; '
            '/experimenter_dashboard will 404 until experimenter_dashboard.py '
            'is updated for the installed oTree.')
        logger.error(message)
        print(message, flush=True)
        return 'drift'


def note_admin_tab_problems():
    """THE ADMIN-TAB SHAPE CHECK (the identity.py discipline, applied to the
    dashboard's admin "Report" tab; called from the end of outro/__init__.py
    right after the route install).

    The tab rides oTree's SUPPORTED admin-report extension point: at session
    creation, Session._set_admin_report_app_names scans each app for
    <app>/admin_report.html and Session.html renders a Report tab when one is
    found. That is data-driven — nothing is patched — which also means the
    failure mode is SILENT: if oTree renames the lookup or drops the feature,
    the tab just stops appearing and nobody notices. This check makes that
    drift LOUD (logged and printed, never raised — the tab is an operator
    convenience, and the standalone URL keeps working regardless), while
    staying QUIET when oTree is legitimately not importable yet.

    DELIBERATELY NO bare `except Exception` around the whole thing: the
    import failure (quiet), the missing symbols (loud drift) and the
    invisible template (loud) are three different situations and are handled
    apart — collapsing them is how a missing tab becomes something nobody can
    see (CLAUDE.md, the guard example).
    """
    try:
        from otree.models.session import Session
        from otree.templating import get_template_name_if_exists
        from otree.templating.errors import TemplateLoadError
    except ImportError as exc:
        # Legitimately not available (a bare import of this module outside
        # oTree). Not drift — note it and move on.
        logger.info('[dashboard] admin-tab check skipped: %s', exc)
        return 'not_importable'

    if not callable(getattr(Session, 'has_admin_report', None)) or not callable(
            getattr(Session, '_set_admin_report_app_names', None)):
        message = (
            '[dashboard] ADMIN TAB WILL NOT APPEAR (version drift): '
            'otree.models.session.Session no longer carries has_admin_report/'
            '_set_admin_report_app_names, the admin-report machinery the '
            'Report tab rides (verified against oTree 6.0.15). The dashboard '
            'itself is unaffected and stays at /experimenter_dashboard/'
            '<session_code>; update outro/admin_report.html and this check '
            'for the installed oTree.')
        logger.error(message)
        print(message, flush=True)
        return 'drift'

    try:
        get_template_name_if_exists(['outro/admin_report.html',
                                     'outro/AdminReport.html'])
    except TemplateLoadError:
        message = (
            '[dashboard] ADMIN TAB WILL NOT APPEAR: oTree\'s template lookup '
            'cannot see outro/admin_report.html, so sessions created now get '
            'no Report tab. Either the file moved or the lookup convention '
            'drifted. The dashboard itself is unaffected and stays at '
            '/experimenter_dashboard/<session_code>.')
        logger.error(message)
        print(message, flush=True)
        return 'template_invisible'

    return 'ok'


# THE NAME-BOUND LOOKUPS — the places this module still reads a TEMPLATE app by
# name, because what it reads is that app's own data, not its position. The
# timeline itself needs none of them. Each is wrapped, so a session without the
# app gets a blank cell or no pill, never an error — which is exactly why
# note_timeline_problems says so out loud at launch.
NAME_BOUND_APPS = {
    'before': 'treatment pill (before.treatment_assignment); entry-ending '
              'marker placement',
    'intro': 'quiz cell outcome and "forced" state, quiz-mistakes panel, intro '
             'timer; its Instructions/Quiz split (PAGE_SPLIT_STEPS)',
    'main': 'task_done stamp: terminal-marker placement after the task, '
            'questionnaire stall clock',
    'outro': 'earnings cell + EARNINGS pill (outro.earned), Non-SEPA pill '
             '(outro.sepa)',
}


def timeline_problems(session_configs) -> list:
    """Human-readable warnings about the session configs, for the launch log.

    A config whose app_sequence lacks a NAME_BOUND_APPS app gets those pills
    blank, and a timeline step id colliding with another (an app named 'done',
    a split sub-step named like an app) would make two steps indistinguishable.
    Pure: takes the configs, returns strings, raises nothing it can avoid.
    """
    problems = []
    reserved = {DONE_STEP, UNMAPPED_STEP}
    for cfg in session_configs or []:
        try:
            name = str(cfg.get('name', '?'))
            seq = [str(a) for a in (cfg.get('app_sequence') or [])]
        except Exception:
            continue
        for app, what in NAME_BOUND_APPS.items():
            if app not in seq:
                problems.append(
                    f'config {name!r}: no {app!r} app in app_sequence, so these '
                    f'monitor features will be blank: {what}.')
        ids = [sid for app in seq for sid in steps_of_app(app)]
        clashes = sorted({i for i in ids if ids.count(i) > 1 or i in reserved})
        if clashes:
            problems.append(
                f'config {name!r}: timeline step id(s) {clashes} collide (an '
                f'app or a PAGE_SPLIT_STEPS sub-step named like another step, '
                f'or "done"/"unmapped"); rename one or the markers will be '
                f'ambiguous.')
    return problems


def note_timeline_problems():
    """THE LAUNCH-TIME TIMELINE CHECK (called from the end of outro/__init__.py
    beside the route install). LOGGED AND PRINTED, NEVER RAISED — the same
    rule as the install notes: a monitor gap must not cost a participant a
    boot, but a fork must SEE which pills will be blank before a session runs
    rather than discover it mid-session."""
    try:
        from settings import SESSION_CONFIGS
    except Exception as exc:
        logger.info('[dashboard] timeline check skipped: %s', exc)
        return []
    try:
        problems = timeline_problems(SESSION_CONFIGS)
    except Exception:
        logger.exception('[dashboard] timeline check failed')
        return []
    for p in problems:
        message = f'[dashboard] MONITOR WARNING: {p}'
        logger.warning(message)
        print(message, flush=True)
    return problems


def assert_dashboard_route():
    """THE SINGLE PLACE A MISSING DASHBOARD IS A FAILURE — for TESTS, which
    boot oTree and must fail loudly if the install silently regressed.
    Deliberately NOT called at boot; see install_dashboard_route_or_note."""
    outcome = install_dashboard_route()
    if not dashboard_is_installed():
        raise RuntimeError(
            f'experimenter_dashboard.assert_dashboard_route: install reports '
            f'{outcome!r} but the routes are not in otree.urls.routes. '
            f'Attempts: {_install_log!r}')
    return outcome


# =============================================================================
# ENDPOINTS — built lazily, only when the install has oTree in hand
# =============================================================================

def _requires_login_now() -> bool:
    """The same AUTH_LEVEL mapping url_patterns_from_builtin_module applies to
    oTree's own views — except DEMO also requires login here (docstring)."""
    from otree import settings as otree_settings
    return {'STUDY': True, 'DEMO': True, '': False, None: False}[
        otree_settings.AUTH_LEVEL]


def _build_routes(AdminView):
    """The three Route objects. Endpoint classes are defined HERE, not at
    module scope, so importing this module can never drag oTree in (rule 2:
    nothing at module scope may be able to fail and take the app down)."""
    from starlette.responses import HTMLResponse, JSONResponse, Response
    from starlette.routing import Route

    requires_login = _requires_login_now()

    class _DashboardBase(AdminView):
        _requires_login = requires_login

        def inner_dispatch(self, request):
            # AUTH FIRST, FAIL CLOSED: if the check itself breaks, deny.
            try:
                if self._is_unauthorized():
                    return self.redirect('Login')
            except Exception:
                logger.exception('[dashboard] auth check failed — denying')
                return Response(status_code=403, content='Forbidden')
            # READ-ONLY: GET is the only verb. (AdminView's POST/CSRF
            # machinery is deliberately never reached.)
            if request.method.lower() != 'get':
                return Response(status_code=405, content='read-only',
                                headers={'Allow': 'GET'})
            # FAIL SOFT: any handler bug renders the error panel, HTTP 200,
            # so nothing propagates into oTree's error machinery and the
            # commit middleware has nothing to roll back.
            try:
                return self.dashboard_get(request, **request.path_params)
            except Exception as exc:
                logger.exception('[dashboard] handler failed')
                return self.error_response(exc)

        def error_response(self, exc):
            return HTMLResponse(_error_panel_html(exc), status_code=200)

    class ExperimenterDashboardIndex(_DashboardBase):
        url_pattern = URL_BASE

        def dashboard_get(self, request):
            from otree.database import db
            from otree.models import Session
            items = []
            for s in db.query(Session).order_by(Session.id.desc()):
                items.append(
                    f'<li><a href="{URL_BASE}/{escape(s.code)}">'
                    f'<strong>{escape(s.code)}</strong></a>'
                    f' — {escape(str(s.config.get("name", "")))}'
                    f' ({s.num_participants} participants)</li>')
            body = ('<ul class="dash-sessions">' + ''.join(items) + '</ul>'
                    if items else '<p>No sessions yet.</p>')
            return HTMLResponse(_index_html(body))

    class ExperimenterDashboard(_DashboardBase):
        url_pattern = URL_BASE + '/{code}'

        def dashboard_get(self, request, code):
            from otree.database import db
            from otree.models import Session
            session = db.query(Session).filter_by(code=code).one_or_none()
            if session is None:
                return HTMLResponse(_error_panel_html(
                    LookupError(f'no session with code {code!r}')))
            return HTMLResponse(_page_html(session))

    class ExperimenterDashboardData(_DashboardBase):
        url_pattern = URL_BASE + '/{code}/data'

        def dashboard_get(self, request, code):
            from otree.database import db
            from otree.models import Session
            # The JSON leg fails soft as JSON, not as an HTML panel: the
            # poller shows the error strip and keeps the last good table.
            try:
                session = db.query(Session).filter_by(code=code).one_or_none()
                if session is None:
                    return JSONResponse(
                        dict(ok=False, error=f'no session {code!r}'))
                return JSONResponse(session_snapshot(session))
            except Exception as exc:
                logger.exception('[dashboard] data build failed')
                return JSONResponse(
                    dict(ok=False, error=f'{type(exc).__name__}: {exc}'))

    class ExperimenterDashboardQuizMistakes(_DashboardBase):
        # THE FOURTH ROUTE — the on-demand quiz-mistakes panel (spec §3a). Same
        # wrapper as the others (auth-first/fail-closed, GET-only), and it fails
        # SOFT AS JSON exactly like ExperimenterDashboardData: any bug returns
        # ok:false (HTTP 200), so the panel shows an error strip and the main
        # table — a separate route on its own poll — never notices. Feature-
        # missing (a renamed intro app, a dropped column) is NOT an error: the
        # snapshot returns ok:true available:false and the panel says "no data".
        url_pattern = URL_BASE + '/{code}/quiz_mistakes'

        def dashboard_get(self, request, code):
            from otree.database import db
            from otree.models import Session
            try:
                session = db.query(Session).filter_by(code=code).one_or_none()
                if session is None:
                    return JSONResponse(
                        dict(ok=False, error=f'no session {code!r}'))
                return JSONResponse(
                    dict(ok=True, **quiz_mistakes_snapshot(session)))
            except Exception as exc:
                logger.exception('[dashboard] quiz-mistakes build failed')
                return JSONResponse(
                    dict(ok=False, error=f'{type(exc).__name__}: {exc}'))

    return [
        Route(ExperimenterDashboardIndex.url_pattern,
              ExperimenterDashboardIndex, name='ExperimenterDashboardIndex'),
        Route(ExperimenterDashboard.url_pattern,
              ExperimenterDashboard, name='ExperimenterDashboard'),
        Route(ExperimenterDashboardData.url_pattern,
              ExperimenterDashboardData, name='ExperimenterDashboardData'),
        Route(ExperimenterDashboardQuizMistakes.url_pattern,
              ExperimenterDashboardQuizMistakes,
              name='ExperimenterDashboardQuizMistakes'),
    ]


# =============================================================================
# HTML — the operator screen. Density beats elegance; readable across a room.
# =============================================================================

def _base_css_href() -> str:
    v = _setting('STATIC_VERSION', '')
    return f'/static/global/css/base.css?v={escape(str(v))}'


def _error_panel_html(exc) -> str:
    """The error panel every wrapped handler degrades to. Plain, safe,
    self-contained; says what broke and that participants are unaffected."""
    detail = escape(f'{type(exc).__name__}: {exc}')
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Dashboard error</title>
<link rel="stylesheet" href="{_base_css_href()}">
<style>
 body {{ padding: 40px; }}
 .dash-error-panel {{ max-width: 720px; margin: 0 auto; background: var(--card-bg, #fff);
   border: 2px solid var(--danger, #c2384a); border-radius: var(--r-md, 12px); padding: 24px 28px; }}
 .dash-error-panel h1 {{ color: var(--danger, #c2384a); font-size: 1.2rem; margin: 0 0 .5em; }}
 .dash-error-panel code {{ background: var(--sunken, #f4f6fa); padding: 2px 6px; border-radius: 4px; }}
</style></head><body>
<div class="dash-error-panel">
  <h1>Experimenter dashboard error</h1>
  <p>The dashboard hit a bug while building this view. <strong>The study
  itself is unaffected</strong> — participant pages do not run this code.</p>
  <p><code>{detail}</code></p>
  <p>The full traceback is in the server log. Reload to retry.</p>
</div></body></html>"""


def _index_html(body: str) -> str:
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Experimenter dashboard</title>
<link rel="stylesheet" href="{_base_css_href()}">
<style> body {{ padding: 40px; }} .dash-wrap {{ max-width: 720px; margin: 0 auto; }}
 .dash-sessions {{ line-height: 2; }} </style></head>
<body><div class="dash-wrap">
<h1>Experimenter dashboard</h1>
<p>Pick the running session to supervise:</p>
{body}
</div></body></html>"""


def _page_html(session) -> str:
    """The dashboard shell. Data arrives only via the poll (the first paint
    happens on the first tick), so this page carries no per-participant state
    and never goes stale."""
    code = escape(session.code)
    title = escape(str(session.config.get('display_name', '')
                       or session.config.get('name', '')))
    return (page_template_for_steps(session_timeline(session)['steps'])
            .replace('__CSS_HREF__', _base_css_href())
            .replace('__SESSION_CODE__', code)
            .replace('__SESSION_TITLE__', title)
            .replace('__DATA_URL__', f'{URL_BASE}/{code}/data')
            .replace('__POLL_MS__', str(int(poll_seconds() * 1000))))


def page_template_for_steps(steps) -> str:
    """THE FOUR DERIVATIONS OF THE STEP LIST, resolved for ONE timeline: the
    header cells, the grid's track count, the connector inset (half a track)
    and the client's step order. Every one of them comes from `steps` (a
    session's timeline, see timeline_for_apps); none is typed twice. Before
    2026-10-02 these were resolved once at import from a fixed STEP_LABELS;
    now the page is per session, so they are resolved per page — same
    discipline, one list. Also called by scripts/site_previews to draw the
    website's monitor preview from a fixture timeline.

    The JSON is made safe for a <script> block: '<' is escaped so no label or
    id can close the script element.
    """
    n = max(1, len(steps))
    download = data_download.page_parts()
    return (_PAGE_HTML
            .replace('__DOWNLOAD_BUTTON__', download['button'])
            .replace('__DOWNLOAD_OVERLAY__', download['overlay'])
            .replace('__DOWNLOAD_CSS__', download['css'])
            .replace('__DOWNLOAD_JS__', download['js'])
            .replace('__STEP_HEADER__', _step_header_html(steps))
            .replace('__STEP_COUNT__', str(n))
            .replace('__TL_INSET__', f'{100 / n / 2:.2f}%')
            .replace('__STEPS_JSON__',
                     json.dumps([str(s['id']) for s in steps])
                     .replace('<', '\\u003c')))


# The column headers. ADD A COLUMN HERE: one <th>, in the position the cell
# branch in renderRow (below) will fill.
def _step_header_html(steps) -> str:
    """The timeline's header cells, DERIVED from the session's timeline — one
    <span> per step, in timeline order.

    Joined with NO whitespace between the spans, deliberately: `.tl-header` is a
    CSS grid, and while whitespace-only text between grid items generates no
    boxes, emitting none at all means the item count cannot depend on how this
    string happens to be formatted. Labels go through escape() like every other
    interpolated value in this file, even though they are developer-authored —
    the rule is not conditional on where the text came from.
    """
    out = []
    for s in steps:
        label = escape(str(s['label']))
        # <wbr> after underscores: raw app names (belief_elicitation_task)
        # have no other break opportunity, and the .tl-wrap rung of the
        # fitting ladder needs one. Invisible when the label fits.
        out.append(f'<span title="{label}"><span class="tl-hl">'
                   f'{label.replace("_", "_<wbr>")}</span></span>')
    return ''.join(out)


# SORTABLE COLUMNS (2026-08-25). A column an operator can order by carries the
# `sortable` class and a `data-sort` KEY; the client's click handler and its
# comparators (makeSortable / cmpRows in the page JS) read that key, and the
# `.sort-ind` span is where the ▲/▼ direction marker is written. THE TIMELINE
# COLUMN IS DELIBERATELY NOT SORTABLE — it stays a single per-row action button
# (complete/advance), never a sort key (Julian, 2026-08-25). Add a `data-sort`
# key here AND a matching branch in cmpRows to make a new column sortable.
_COLGROUP_HTML = f"""
  <th class="c-label sortable" data-sort="label"
      title="Click to sort by participant (natural order)">Participant<span
      class="sort-ind" aria-hidden="true"></span></th>
  <th class="c-timeline">
    <div class="tl-header">__STEP_HEADER__</div>
  </th>
  <th class="c-quiz sortable" data-sort="quiz" title="Quiz attempts — click to
sort by how many attempts were wrong">Quiz<span class="sort-ind"
      aria-hidden="true"></span>
    <!-- THE QUIZ-MISTAKES AFFORDANCE. Reuses the SAME `.th-info` styling the
         State header uses for its threshold legend (quiet, hoverable,
         focusable) — no new affordance. Inert until clicked: it issues ONE
         fetch to /quiz_mistakes into an overlay (see the panel JS) and never
         rides the 2-second poll. This is the only footprint on the live
         table. Clicking THIS icon opens the panel and does NOT sort — the sort
         handler ignores clicks that land on a `.th-info`. -->
    <span class="th-info" id="quiz-mistakes-info" tabindex="0" role="button"
          title="What people got wrong on the quiz — click to open">&#9432;</span>
  </th>
  <th class="c-instr sortable" data-sort="time" title="Two timers per
participant. INTRO: the whole time in the intro app, both rounds, from leaving
the entry pages until the quiz is finished with — it FREEZES at that boundary.
TOTAL: time since they started (the first recorded page), the intro included,
still counting while they are live. Click to sort by TOTAL time.">Time<span
      class="sort-ind" aria-hidden="true"></span></th>
  <th class="c-earn sortable" data-sort="earnings"
      title="Click to sort by earnings">Earnings<span class="sort-ind"
      aria-hidden="true"></span></th>
  <th class="c-state sortable" data-sort="state" title="Click to sort by status
— active/live first, then finished, then disqualified">State<span
      class="sort-ind" aria-hidden="true"></span>
    <!-- THE THRESHOLD LEGEND (item 17). A `title` tooltip, which is the pattern
         the other headers on this table already use — no second mechanism.
         The text is written by the poll from `stall_legend` in the JSON, so the
         values come from settings.py and a tuned threshold shows up on the next
         tick; nothing here is a number in the markup. It sits on a NORMAL row's
         header rather than on the amber rows alone, because the point is being
         able to SEE what the thresholds are, not only to explain an amber row
         after the fact. -->
    <span class="th-info" id="stall-info" tabindex="0"
          title="loading thresholds…">&#9432;</span>
  </th>
"""

_PAGE_HTML = ("""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>Dashboard — __SESSION_TITLE__</title>
<link rel="stylesheet" href="__CSS_HREF__">
<style>
/* OPERATOR SCREEN. base.css supplies the tokens (colours, radii, shadow) so
   this looks like the study's control room, not a debug page — but density
   and across-the-room legibility outrank the participant pages' whitespace. */

/* THE PAGE IS A FIXED-HEIGHT COLUMN, NOT A SCROLLING DOCUMENT (2026-08-25).
   The summary block (#overview) and the table's COLUMN-HEADER ROW must stay put
   while only the participant ROWS scroll under them. So the body fills its
   viewport EXACTLY and never scrolls itself: the overview is a fixed-size flex
   item at the top, and the table lives inside .dash-scroll — the one element on
   the page that scrolls — with a sticky <thead>.

   WHY THIS SURVIVES BOTH EMBEDDINGS (the whole brief). Standalone, the body's
   viewport is the browser window. In the oTree Report tab the page is inside a
   100dvh iframe (outro/admin_report.html), so the body's viewport is the
   iframe. In BOTH the body has a definite height to divide between the pinned
   overview and the scroll area, and the sticky header sticks to the top of
   .dash-scroll — NOT to the window — so it does not matter which of the two is
   scrolling around us, nor how tall the (variable-height) overview is. A
   viewport-relative sticky header would need a hard-coded top offset equal to
   the overview's height and would break the moment the pills wrapped to a new
   line; pinning inside our own scroll container sidesteps that entirely.
   100dvh (not 100vh) is the unit the iframe itself uses and base.css standard. */
html { height: 100%; }
body { padding: 18px 22px; font-size: 15px; line-height: 1.35;
  margin: 0; box-sizing: border-box; height: 100dvh;
  display: flex; flex-direction: column; overflow: hidden; }
.dash-top { display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap;
  margin-bottom: 10px; }
.dash-top h1 { font-size: 1.15rem; margin: 0; }
.dash-top .session-code { color: var(--ink-mute); font-size: .9rem; }
.dash-counts { color: var(--ink-soft); font-size: .9rem; }
.dash-status { margin-left: auto; font-size: .85rem; color: var(--ink-mute); }
.dash-status.err { color: var(--danger); font-weight: 650; }
.dash-controls { font-size: .85rem; color: var(--ink-soft); user-select: none;
  display: inline-flex; align-items: baseline; gap: 5px; cursor: pointer; }
/* THE HIDING, SAID OUT LOUD. Muted, because it is a note about the VIEW and
   not an alarm about the session — but never absent while rows are missing:
   a table quietly shorter than the session is how an operator concludes the
   room is emptier than it is. Paired with the control that lifts it. */
.count-hidden { color: var(--ink-mute); }
.count-hidden b { color: var(--ink-soft); }

/* THE SCROLL CONTAINER — the ONLY thing on the page that scrolls (2026-08-25).
   The card frame (border, radius, shadow) lives HERE rather than on the table
   so the sticky header below pins against a clean top edge and the table's own
   top border can never scroll up out from under it. `overflow: auto` scrolls
   BOTH ways: vertically for the rows (the point), and horizontally so a wide
   table scrolls inside this box instead of the page — which is what keeps the
   body's own `overflow: hidden` from ever clipping a column.
   `min-height: 0` is LOAD-BEARING, not decoration: a flex child will not shrink
   below its content's height without it, so the full table would push the body
   past 100dvh and the whole page would scroll again — defeating the sticky. */
.dash-scroll { flex: 1 1 auto; min-height: 0; overflow: auto;
  border: 1px solid var(--line); border-radius: var(--r-md);
  box-shadow: var(--shadow); background: var(--card-bg); }
table.dash { width: 100%; border-collapse: collapse; background: var(--card-bg); }
/* THE COLUMN-HEADER ROW PINS to the top of .dash-scroll while rows scroll
   underneath it (2026-08-25). The separating line is a BOX-SHADOW, not
   border-bottom: with border-collapse the cell's bottom border belongs to the
   table's own collapsed border box, which scrolls away from a sticky <th> in
   several engines, so a border-bottom underline would vanish on scroll. A
   box-shadow is painted as part of the th and rides pinned with it. The sunken
   background is what stops the scrolling rows showing THROUGH the header; the
   z-index keeps it above any positioned cell content (timeline markers etc.). */
table.dash thead th { position: sticky; top: 0; z-index: 5;
  box-shadow: inset 0 -1px 0 var(--line-strong); }
table.dash th { text-align: left; font-size: .78rem; text-transform: uppercase;
  letter-spacing: .04em; color: var(--ink-mute); background: var(--sunken);
  padding: 7px 10px; }
/* SORTABLE HEADERS (2026-08-25). A clickable column header darkens on hover and
   suppresses text selection so a repeated click toggles the direction without
   selecting the label. The timeline header carries none of this — it is not a
   sort key. The ▲/▼ marker is written into `.sort-ind` by updateSortIndicators
   only on the ACTIVE column, so exactly one column ever shows a direction. */
table.dash th.sortable { cursor: pointer; user-select: none;
  -webkit-user-select: none; }
table.dash th.sortable:hover { color: var(--ink); }
.sort-ind { font-size: .72em; color: var(--accent); font-weight: 700;
  /* reserve nothing when empty: an inactive column shows no glyph and no gap */
  margin-left: 3px; letter-spacing: 0; }
.sort-ind:empty { margin-left: 0; }
table.dash td { padding: 6px 10px; border-bottom: 1px solid var(--line);
  vertical-align: middle; }
/* ONE ROW HEIGHT (2026-10-03): a td height is a MINIMUM in table layout, set to
   a labelled row with its page hint (two text lines), so rows without a hint
   (finished, not arrived) no longer come out 6px shorter than their
   neighbours. A row whose state pills genuinely wrap still grows. */
table.dash tbody td { height: 48px; }
table.dash tr:last-child td { border-bottom: none; }

tr.entry-only td { opacity: .45; }        /* de-emphasised, still there */
/* AMBER ROW TINT: KEPT alongside the yellow timing pill, deliberately (the
   pills change, 2026-08-13). The two are complementary, not duplicate: the
   tint is the across-the-room salience — what makes a stalled row findable in
   a 20-row table without reading it — and the pill carries the FACTS (which
   phase, how long). Dropping the tint would leave a small pill in the last
   column as the only signal; dropping the pill would restore "something is
   slow" with no what-or-how-much. If the pair ever reads as noisy on a real
   lab monitor, the tint is the one to drop — the pill holds the information. */
tr.stalled td { background: #fff3e0; }
tr.stalled td.c-label { box-shadow: inset 4px 0 0 var(--dash-amber); }
tr.terminal-row td { background: #fdf1f2; }
/* ROW TINT IS OUTCOME, PILLS ARE CONDITIONS (Julian, 2026-08-13). The tint is
   ONE consistent signal, readable across the room: GREEN finished, RED ended
   early, AMBER stalled, untinted still going. The four are mutually exclusive
   by construction (stalled requires an active row; finished requires no
   terminal state), so there is no precedence to resolve — but the rule to
   hold when adding the next state is the channel split: a CONDITION never
   touches the row. A finished non-SEPA participant keeps the GREEN row and
   the RED pill — the row says they completed, the pill says something about
   them still needs attention. Turning that row red would collapse outcome and
   condition back into one channel, which is exactly what the pills separated.
   The green is deliberately LIGHTER than the green pills' own background
   (#eaf6ef) so the finished tick, the earnings pill and the green quiz cell
   keep their edges against it instead of dissolving into a monotone row —
   the row colour only has to be scannable, not loud. */
tr.finished-row td { background: #f1faf4; }
tr.error-row td { color: var(--danger); }
/* UNRECOGNISED APP: its own colour, not amber and not the terminal pink — it is
   neither a slow participant nor an ended one: its app is not in this
   session's app_sequence, so the timeline has no step for it. */
tr.unmapped-row td { background: #f5f1fd; }
tr.unmapped-row td.c-label { box-shadow: inset 4px 0 0 var(--dash-unmapped); }

.c-label { width: 14%; font-weight: 650; color: var(--ink);
  font-variant-numeric: tabular-nums; }
.c-label .code-fallback { color: var(--ink-mute); font-weight: 400;
  font-size: .85em; }
.c-label .page-hint { display: block; color: var(--ink-mute);
  font-weight: 400; font-size: .72rem; }

/* --- the timeline: EQUAL SPACING via one track per step -------------------
   BOTH numbers below are DERIVED from the session's timeline, not typed: the
   track count is its step count, and the connector's inset is half a track
   (100/steps/2) so the line starts and ends at the centre of the first and
   last markers. Hard-coding them was two more copies of "how many steps are
   there" — a session with a seventh step on a fixed 6-track grid would
   silently drop it off the end of the row. */
/* 48%, AND NOT LESS: narrowing this squeezes the header grid until the long
   step labels ("Questionnaire") hit their min-content floor and the six tracks
   stop being equal — measured as a 3.8px spread by dashboard_render_check when
   it was 44%, and again at 1280px when the SECOND time pill (2026-08-23) landed
   and this still said 46%. Widened from 46% to 48% then, to give the header back
   the room the extra pill took from it, verified at 1152/1280/1512/1728px. The
   number may go UP (more slack for the labels) but never down. The state pills
   wrap inside their own cell (.state-pills is flex-wrap) and the two time pills
   are kept compact and on one line, so neither needs width ceded to it. */
.c-timeline { width: 48%; }
/* minmax(0, 1fr), NOT 1fr (2026-10-03). A bare `1fr` is minmax(auto, 1fr): a
   track can never be narrower than its content, so a long header label
   ("Questionnaire", a raw app name like belief_elicitation_task) or a wide
   marker ("10 of 10") silently widened ITS track, and the header columns
   drifted up to 40px off the row dots below them — at 1152px even on the stock
   six steps. With a 0 minimum every track is exactly 1/N of the column in the
   header and in every row, whatever is in it, so header and dots cannot
   disagree. What does not fit is handled by the fitting pass (fitTimeline in
   the page JS), never by moving the grid. */
.tl-header, .tl { display: grid;
  grid-template-columns: repeat(__STEP_COUNT__, minmax(0, 1fr));
  /* THE FLOOR the 0-minimum tracks took away: with no content minimum the
     auto table layout would hand the timeline whatever the other columns left
     (measured: 23px tracks for nine steps at 1024px, beside a half-empty
     Earnings column). 44px per step is the narrowest track that still holds a
     compact "2/10" marker; the label ladder handles the text. Derived from
     the step count like the two numbers above. */
  min-width: calc(__STEP_COUNT__ * 44px); }
/* THE HEADER LABEL FITTING LADDER. Each label is an outer grid cell (exactly
   one track) holding .tl-hl. fitTimeline() tries these classes on .tl-header
   IN ORDER and keeps the first under which no label overflows, so a header
   that fits is left exactly as it always looked:
     (none)         the shipped look;
     .tl-tight      letter-spacing 0 and a slightly smaller size;
     .tl-small      smaller again (.6rem, still legible), one line — what the
                    stock six labels need at 1152px;
     .tl-wrap       up to TWO lines inside the track, breaking at spaces and
                    after underscores (the server emits <wbr> there);
     .tl-stagger    alternate labels drop to a second row, so each may use
                    two tracks' width centred on its OWN track (its neighbours
                    are on the other row) — still exactly aligned;
     .tl-stagger.tl-wrap  both. The last rung: anything still too long is
                    clamped with an ellipsis, and the outer cell's title
                    carries the full label.
   EXCEPTION-free: it is all this one component, used by every session. */
.tl-header > span { font-size: .68rem; text-align: center; min-width: 0; }
.tl-header .tl-hl { display: block; white-space: nowrap; overflow: hidden;
  line-height: 1.2; }
/* Chromium breaks at <wbr> even under nowrap (measured), so the break points
   exist ONLY on the wrapping rungs; elsewhere a label is one line or it does
   not fit (and the ladder moves on). */
.tl-header:not(.tl-wrap) .tl-hl wbr { display: none; }
.tl-header.tl-tight > span { font-size: .64rem; letter-spacing: 0; }
.tl-header.tl-small > span { font-size: .6rem; }
.tl-header.tl-wrap .tl-hl { white-space: normal; display: -webkit-box;
  -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: normal; }
.tl-header.tl-stagger .tl-hl { width: calc(200% - 6px); margin-left: calc(-50% + 3px);
  text-overflow: ellipsis; }
.tl-header.tl-stagger > span:nth-child(even) .tl-hl { margin-top: 1.2em; }
.tl-header.tl-stagger.tl-wrap > span:nth-child(even) .tl-hl { margin-top: 2.4em; }
.tl { align-items: center; position: relative; height: 30px; }
.tl::before { content: ''; position: absolute; left: __TL_INSET__;
  right: __TL_INSET__;
  top: 50%; height: 2px; background: var(--line-strong); }
.tl .stepcell { position: relative; display: flex; justify-content: center; }
.tl .dot { width: 8px; height: 8px; border-radius: 50%;
  background: var(--card-bg); border: 2px solid var(--line-strong); z-index: 1; }
.tl .stepcell.donestep .dot { background: var(--accent);
  border-color: var(--accent); }
/* The marker: occupies ONE step, advances when the step completes. During
   TASK it carries the round ("3 of 10") and advances INSIDE the step. */
.tl .marker { z-index: 2; min-width: 26px; height: 22px; padding: 0 7px;
  border-radius: 11px; background: var(--accent); color: #fff;
  font-size: .78rem; font-weight: 650; display: flex; align-items: center;
  justify-content: center; white-space: nowrap;
  font-variant-numeric: tabular-nums; }
.tl .marker.done-marker { background: var(--ok); }
/* NARROW TRACKS (set by fitTimeline when a track is under ~60px): the round
   reads "2/10" instead of "2 of 10" and the pill sheds padding, so a marker
   stays about one track wide instead of covering the neighbouring dots. */
.tl-compact .tl .marker { padding: 0 4px; font-size: .72rem; }
/* Terminal override: the emoji + state colour fill the marker wherever the
   participant had reached. */
.tl .marker.terminal-marker { background: #fdeaec;
  border: 2px solid var(--danger); font-size: .95rem; padding: 0 5px; }

.c-quiz { width: 7%; }
.quizcell { position: relative; min-width: 52px; height: 22px;
  border: 1px solid var(--line-strong); border-radius: 6px; overflow: hidden;
  display: flex; align-items: center; justify-content: center;
  font-size: .8rem; font-weight: 650; background: var(--card-bg);
  font-variant-numeric: tabular-nums; }
.quizcell .fillbar { position: absolute; inset: 0; right: auto;
  background: var(--accent-soft); }
.quizcell span { position: relative; }
.quizcell.q-red { background: var(--danger); color: #fff;
  border-color: var(--danger); }
.quizcell.q-red .fillbar { display: none; }
.quizcell.q-green { background: var(--ok); color: #fff;
  border-color: var(--ok); }
.quizcell.q-green .fillbar { display: none; }
/* FORCED: an experimenter advanced them past the quiz without an answer (see
   _quiz_cell). Violet — the colour this screen already means "not a participant
   behaviour" by — and NOT red: nothing is wrong with the participant. */
.quizcell.q-forced { background: #f5f1fd; color: var(--dash-unmapped);
  border-color: var(--dash-unmapped); font-size: .72rem; }
.quizcell.q-forced .fillbar { display: none; }

/* --- PILLS: intro time and earnings (round-2 item 7) ----------------------
   These two are the QUANTITIES on this screen — the numbers an operator reads
   off rather than a state they glance at — so they get a shape of their own
   instead of sitting as bare text in a cell. Same pill for both, so the summary
   strip's averages below are visibly the same kind of thing.
   Times and money must NEVER truncate or wrap: an unreadable number is worse
   than no column (review, 2026-08-12). nowrap + tabular numerals, on the pill
   itself so it holds whatever the cell width does. */
.pill { display: inline-block; padding: 2px 9px; border-radius: 999px;
  background: var(--sunken); border: 1px solid var(--line);
  font-size: .82rem; font-weight: 650; color: var(--ink);
  font-variant-numeric: tabular-nums; white-space: nowrap; }
.pill.pill-live { background: var(--accent-soft); border-color: var(--accent);
  color: var(--accent); }
.pill.pill-earn { background: #eaf6ef; border-color: #bfe3cd; color: #1f7a46; }
/* THE TWO TIME PILLS share the Time column (Julian, 2026-08-23). Each carries a
   tiny key so INTRO and TOTAL are told apart across the room, not only by
   colour: INTRO freezes at the intro boundary (neutral once settled, accent
   while still live), TOTAL keeps counting (accent while live). The key rides on
   the pill's OWN baseline (align-items:baseline) so the little label and the
   time do not stagger. Kept on ONE line — `.c-instr` is `nowrap` and the two
   pills sit side by side — so a second timer never grows the row height (the
   site preview canvas is a fixed frame; a taller row would clip it). */
.time-pill { display: inline-flex; align-items: baseline; gap: 3px;
  padding: 2px 6px; }
.time-pill i { font-style: normal; font-size: .55rem; font-weight: 600;
  text-transform: uppercase; letter-spacing: .02em; color: var(--ink-mute); }
.time-pill.pill-live i { color: var(--accent); opacity: .8; }
.time-pill em { font-style: normal; }
.time-pill + .time-pill { margin-left: 4px; }
.c-instr { width: 10%; white-space: nowrap; }
.c-earn { width: 7%; white-space: nowrap; }

/* =========================================================================
   THE OVERVIEW BLOCK — the header row and the four condensed pills.

   WHAT AN OPERATOR READS, IN ORDER. Supervising a live session is not analysis.
   Over a two-second poll the questions are: is the room full → how is the
   DESIGN filling → who has LEFT and how → what is it COSTING → how LONG is it
   taking. Everything per-participant is already a column, so the block carries
   only aggregates and pushes every detail to the `title` tooltip this screen
   already uses everywhere.

   THE COLOUR RULE — state it as a rule, because it is the thing a later hand
   undoes first:

     THE CONTAINER IS NEUTRAL. COLOUR BELONGS TO VALUES, AND ONLY WHERE IT
     CARRIES A MEANING THIS SCREEN ALREADY USES ELSEWHERE.

       GREEN   (#1f7a46)      completed, or money — the SAME green as the
                              finished row tint, .spill-finished and .pill-earn
       RED     (--danger)     ended early — the SAME red as .terminal-row and
                              .spill-terminal
       AMBER   (--dash-amber) stalled — the SAME amber as tr.stalled and
                              .spill-stall
       NEUTRAL (--ink)        a plain count with no valence: an assigned total,
                              a duration, a count of people still going

   A tinted frame and a tinted title spend the colour before the eye reaches the
   number: by the time you read `4`, red has been used on the border, the fill
   and the word, so the number's redness adds nothing — and FINISHED people end
   up sitting inside a red object. Colour that is everywhere signals nothing.
   COROLLARY: a colour is never spent on a frame, a title, a key or a label.
   Those are structure. A value with no valence stays neutral; do not colour it
   to make a pill look livelier.

   THE HEADLINE GETS A SHAPE, THE DECOMPOSITION GETS INK. FINISHED appears
   twice — the session total in Participants, and split per treatment. The total
   sits in a green CHIP; the per-treatment numerators are green TEXT. One shape,
   so the eye lands on the total first. Two would compete and neither would lead.

   ALIGNMENT: ONE MODEL, BASELINE, PLUS ONE FIXED LINE BOX. Mixing
   `align-items: center` on a pill with `align-items: baseline` inside its value
   groups put the tiny keys 2.08px below the pill names (measured). Type of
   different sizes lines up on its BASELINE, not on its box centre — a box
   centre is a property of the line box, not of the glyphs. And baseline alone
   is not enough: a line box's HEIGHT scales with font size, so three type sizes
   gave three box heights and pills 32.5/34.5/38.5px tall. Hence `line-height`
   in PIXELS on every leaf, and an explicit pill height so no single inner chip
   can resize its family. Pinned by dashboard_render_check.
   ========================================================================= */
.dash-overview {
  background: var(--card-bg); border: 1px solid var(--line);
  border-radius: var(--r-md); box-shadow: var(--shadow);
  padding: 11px 14px 12px; margin-bottom: 14px;
  /* PINNED, by being the non-scrolling flex item at the top of the column: it
     keeps its natural (variable) height and the scroll area below takes the
     rest. flex-shrink 0 so a tall overview is never squeezed — the table gives
     up height instead, which is exactly the row area we want scrollable. */
  flex: 0 0 auto;
}
.dash-overview .dash-top { margin-bottom: 0; }
.ov-strip {
  display: flex; align-items: baseline; gap: 7px; flex-wrap: wrap;
  margin-top: 9px; padding-top: 10px; border-top: 1px solid var(--line);
}
.ov-strip:empty { display: none; }

.ov {
  display: inline-flex; align-items: baseline; gap: 8px;
  border: 1px solid var(--line); border-radius: 999px;
  padding: 0 11px 0 10px; height: 32px; background: var(--sunken);
  font-size: .8rem; color: var(--ink-soft);
  font-variant-numeric: tabular-nums; white-space: nowrap;
}
/* THE FIXED LINE BOX — see ALIGNMENT above. One height for every leaf,
   whatever its font size, so the boxes coincide instead of nesting. */
.ov, .ov * { line-height: 20px; }
.ov-label { font-size: .72rem; font-weight: 700; letter-spacing: .015em;
  color: var(--ink); }
/* A VALUE GROUP: tiny key, heavy number, optional denominator. The key is what
   makes a bare number legible without a tooltip. */
.ov-pair { display: inline-flex; align-items: baseline; gap: 4px; }
.ov-pair i { font-style: normal; font-size: .66rem; text-transform: uppercase;
  letter-spacing: .05em; font-weight: 650; color: var(--ink-mute); }
.ov-pair em { font-style: normal; font-size: .95rem; font-weight: 700;
  color: var(--ink); }
.ov-pair s { text-decoration: none; }
.ov-pair u { text-decoration: none; font-size: .95rem; font-weight: 700;
  color: var(--ink); }
.ov-sub, .ov-tail, .ov-unit, .ov-den {
  font-size: .68rem; letter-spacing: .01em; color: var(--ink-mute); }
.ov-tail { padding-left: 8px; border-left: 1px solid var(--line-strong); }

/* TREATMENTS. The NUMERATORS are completions, so they take the green; the
   DENOMINATORS are the balance — a plain count, no valence — so they stay
   neutral ink and the two side by side read as the comparison they are. */
.ov-treat .ov-pair em { color: #1f7a46; }
.ov-treat .ov-pair s { color: var(--ink-mute); opacity: .55; }

/* PARTICIPANTS. Neutral pill; the buckets carry the colour. The wide sibling
   gap lives HERE, on the one pill with a NESTED item to tell from its siblings
   — 12px between buckets against 4px inside the nest. */
.ov-people { gap: 12px; }
/* IN PROGRESS, WITH STALLED NESTED INSIDE IT. Stalled is a CONDITION on a
   subset of the people still going, not a fourth outcome; rendering it as a
   sibling number is exactly the ambiguity this arrangement removes (it used to
   sit on the header line beside "10 in progress" and read as a third parallel
   total). THREE CUES carry the containment, cheap and redundant:
     1. PARENTHESES — the universal "this qualifies the thing before it", and
        unlike an arrow or a bracket glyph they cannot come out as tofu;
     2. PROXIMITY — 4px to its parent against 12px between siblings, so the eye
        groups it before it reads it;
     3. COLOUR — amber, which on this screen already means STALLED and nothing
        else, against the neutral ink of the count it sits inside.
   The tooltip says "of which" in words, so the glance and the reading agree. */
.ov-nest { display: inline-flex; align-items: baseline; gap: 4px;
  font-size: .68rem; color: var(--ink-soft); }
.ov-nest em { font-style: normal; font-size: .95rem; font-weight: 700;
  color: var(--ink); }
.ov-stall { color: var(--dash-amber); font-weight: 650; }
.ov-chip { display: inline-flex; align-items: baseline; gap: 4px;
  background: #eaf6ef; border: 1px solid #bfe3cd; border-radius: 999px;
  padding: 0 9px; color: #1f7a46; font-size: .68rem; }
/* The chip's border adds 2px, so its inner line box is 2px shorter and it lands
   exactly on the pill's 20px line — otherwise this one element makes the
   Participants pill taller than its three siblings. */
.ov-chip, .ov-chip * { line-height: 18px; }
.ov-chip em { font-style: normal; font-size: .95rem; font-weight: 700;
  color: #1f7a46; }
.ov-early { font-size: .68rem; color: var(--danger); }
.ov-early em { font-style: normal; font-size: .95rem; font-weight: 700;
  color: var(--danger); }

/* EARNINGS. Money takes the same green .pill-earn already uses. */
.ov-earn .ov-pair em { color: #1f7a46; }
/* TIME. Durations have no valence, so they stay neutral. Each figure carries
   its OWN denominator: the two averages are over DIFFERENT populations. */
.ov-den { opacity: .85; }

/* THE UNDECLARED-CODE ALARM ROW. Below the strip, full width, hidden when
   empty. It was a chip inside the Participants pill and cost 95px of a 1366px
   strip, pushing the fourth pill onto a second line — an alarm should not be
   what breaks the layout, and it should not compete for width with routine
   counts. Its own row is both louder and cheaper. */
.ov-alert {
  display: flex; align-items: baseline; gap: 9px; flex-wrap: wrap;
  margin-top: 8px; padding: 7px 11px; font-size: .76rem;
  color: var(--ink-soft); background: #fdeaec;
  border: 1px solid #eab5bd; border-left: 4px solid var(--danger);
  border-radius: var(--r-sm);
}
.ov-alert:empty { display: none; }
.ov-alert code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas,
  monospace; font-size: .92em; color: var(--danger); }
.ov-alert b { color: var(--danger); }
.ov-flag { font-size: .66rem; font-weight: 700; padding: 2px 8px;
  border-radius: 999px; background: var(--danger); color: #fff;
  letter-spacing: .01em; }

/* =========================================================================
   THE HEADER ROW. It read as a run-on line — title, a bare grey code and three
   counts at one weight with one gap — so nothing said which part was the study,
   which was the identifier and which was the census. Two clusters now:

     [ title | SESSION <code> · 👤 x of y arrived ]      [ view control · updated ]

   THE SESSION CODE IS AN IDENTIFIER, SO IT IS SET LIKE ONE: a quiet uppercase
   key, then the code in a monospace chip. Monospace because a session code is
   read character by character and sometimes typed, and proportional type
   invites misreading rn/m and 1/l. SYSTEM monospace only — base.css's
   no-network constraint forbids a webfont and every platform ships one of
   these.
   THE SEPARATOR is the same U+00B7 the census already uses between its own
   segments, so the row has ONE separator vocabulary rather than a mix of dots,
   pipes and bare spaces.
   ========================================================================= */
.dash-top { gap: 10px; }
.hdr-rule { align-self: stretch; width: 1px; min-height: 1.1em;
  background: var(--line-strong); margin: 0 2px; }
.hdr-session { display: inline-flex; align-items: baseline; gap: 6px; }
.hdr-key { font-size: .68rem; text-transform: uppercase; letter-spacing: .06em;
  font-weight: 650; color: var(--ink-mute); }
.hdr-code {
  font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas,
               "Liberation Mono", monospace;
  font-size: .78rem; font-weight: 650; color: var(--ink);
  background: var(--sunken); border: 1px solid var(--line-strong);
  border-radius: var(--r-sm); padding: 2px 7px; letter-spacing: .02em;
}
.hdr-dot { color: var(--ink-mute); margin: 0 -3px; }
.dash-counts b { color: var(--ink); font-weight: 700;
  font-variant-numeric: tabular-nums; }
/* THE TWO CLUSTERS, actually separated. The view control is a VIEW control, not
   part of the census — glued to the arrival count it made the left half read as
   one run-on line again. `margin-left: auto` on the control opens the gap; the
   status must then give up its own auto margin, or the two would split the free
   space between them and strand the control mid-row. */
.dash-top .dash-controls { margin-left: auto; }
.dash-top .dash-status { margin-left: 0; }

/* The header's threshold affordance (item 17): quiet, but obviously hoverable,
   and focusable so it is reachable without a mouse. */
.th-info { cursor: help; color: var(--ink-mute); font-size: .95rem;
  margin-left: 4px; }
.th-info:hover, .th-info:focus { color: var(--accent); }
/* --- THE STATE COLUMN: A COLLECTION OF PILLS (Julian, 2026-08-13) ----------
   Not a single state: OUTCOME pills (a terminal state, the green finished
   tick) and CONDITION pills (the timing warning, the lab's Non-SEPA flag)
   ACCUMULATE in one cell — a finished row keeps its condition pills, because
   finishing does not make a condition go away. See stateHTML for the order.
   flex-wrap, so several pills stack to a second line instead of clipping
   (times and money must never truncate — the same rule as .pill above). */
/* THE COLUMN SHARES ADD UP TO 100 (2026-10-03): label 14, timeline 48, quiz 7,
   time 10, earnings 7, state 14. They used to total 104, so the auto table
   layout rescaled them and the STATE cell came out ~8% wide beside a half-empty
   Earnings column (whose content is one ~85px pill) — and "✓ finished" next
   to "Non-SEPA" wrapped onto two lines on every finished lab row. The timeline
   keeps its 48% (see .c-timeline); state took from earnings, quiz and label. */
.c-state { width: 14%; font-size: .85rem; }
.state-pills { display: flex; flex-wrap: wrap; gap: 3px 4px; align-items: center; }
/* ONE LINE WHERE IT CAN BE (2026-10-03). When a row's pills would wrap,
   fitTimeline() marks the cell .sp-compact and the OUTCOME pill drops its
   words, keeping its glyph: "✓ finished" -> "✓", a terminal pill -> its emoji.
   Lossless, because the outcome is already said twice on the same row (the
   row tint and the timeline marker) and the full text stays in the title;
   CONDITION pills (Non-SEPA, stall, monitor, return…) never shorten, they are
   the information. If the cell still wraps after that, it wraps — tidily, with
   the 3px row gap — never by clipping. */
.sp-compact .spill-finished .sp-text, .sp-compact .spill-terminal .sp-text {
  display: none; }
.spill { display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px;
  border-radius: 999px; font-size: .78rem; font-weight: 650;
  white-space: nowrap; border: 1px solid transparent;
  font-variant-numeric: tabular-nums; }
.spill .emoji { font-size: .95rem; }
.spill-finished { background: #eaf6ef; border-color: #bfe3cd; color: #1f7a46; }
.spill-terminal { background: #fdeaec; border-color: var(--danger);
  color: var(--danger); }
/* TIMING: yellow, filled. The pill names WHICH phase is slow and by how much;
   the amber row tint (above) is what makes the row findable at a glance. */
.spill-stall { background: #fff3c9; border-color: #eab308;
  color: var(--dash-amber); }
/* NON-SEPA: red background, white text (Julian's spec) — the one pill about
   money possibly not arriving, so it outshouts everything else in the cell. */
.spill-nonsepa { background: var(--danger); border-color: var(--danger);
  color: #fff; }
/* MONITOR CLIMBING: outlined red — the DQ's own colour and its own 👀, at
   reduced weight, because it is that state approaching rather than arrived. */
.spill-monitor { background: var(--card-bg); border-color: var(--danger);
  color: var(--danger); }
/* NO RETURN CLICK: outlined amber — a payment-flow worry, not a certainty
   (the stamp is best-effort), so quieter than the filled pills. */
.spill-return { background: var(--card-bg); border-color: var(--dash-amber);
  color: var(--dash-amber); }
.spill-unmapped { background: #f5f1fd; border-color: var(--dash-unmapped);
  color: var(--dash-unmapped); }
/* WAITING FOR: outlined ACCENT BLUE — informational, not wrong. See stateHTML. */
.spill-waiting { background: var(--card-bg); border-color: var(--accent);
  color: var(--accent); }
/* ONLINE OBSERVATIONS (the AI-panel marker 🤖, the side panel ◧; online
   sessions only, 2026-12-07): the SAME outlined accent blue as waiting-for,
   for the same meaning — informational, nobody is in trouble for it yet. An
   AI count that can still remove the participant takes .spill-monitor (the
   tab count's outlined red) instead; see stateHTML. No new colour: the
   COLOUR RULE above. */
.spill-observe { background: var(--card-bg); border-color: var(--accent);
  color: var(--accent); }
/* PRE-AGREEMENT sightings inside the 🤖 pill: the informational blue on the
   VALUE, so a red (removable) pill keeps red only on the counted number. */
.spill .sp-before { color: var(--accent); font-weight: 600; }

/* The two colours base.css has no token for: an operator-screen amber and the
   unrecognised-app violet. Declared as tokens rather than inlined so the row
   background and the text stay one decision. */
:root { --dash-amber: #b45309; --dash-unmapped: #6b21a8; }

/* =========================================================================
   THE QUIZ-MISTAKES PANEL (on-demand, opened from the Quiz header's ⓘ).
   INTENTION: show what people got wrong in the comprehension quiz and what
   they answered instead — first attempt only, first pass vs re-read pass kept
   apart, worst item first. This is the approved mock (_ai/quiz_mistakes_mock
   .html) reproduced in the dashboard's OWN tokens: the sunken/line/card
   surfaces, --shadow-lift, the danger red for wrong and --ok green for
   correct, and the unplaced-app violet (--dash-unmapped) for the re-read pass
   and the excluded-junk note — the same violet this screen already means
   "not a participant behaviour" by. The handful of tints below (the wrong/
   correct chip fills, the rate-bar track) are the mock's, carried over so the
   panel reads as one control room with the table. Escape-dismissible, the
   convention for generic modals here. Only the panel styles live here; the
   trigger reuses .th-info above.
   ========================================================================= */
.qm-overlay { position: fixed; inset: 0; z-index: 50; display: none;
  background: rgba(16, 32, 52, .28); padding: 24px; overflow: auto; }
.qm-overlay.open { display: block; }
.qm-panel { max-width: 1080px; margin: 0 auto; background: var(--card-bg);
  border: 1px solid var(--line); border-radius: var(--r-md);
  box-shadow: var(--shadow-lift); overflow: hidden; }
.qm-head { display: flex; align-items: flex-start; gap: 14px;
  padding: 16px 20px; border-bottom: 1px solid var(--line-strong);
  background: var(--sunken); }
.qm-head h2 { margin: 0 0 3px; font-size: 1.05rem; }
.qm-head .pop { font-size: .82rem; color: var(--ink-mute); }
.qm-head .pop b { color: var(--ink-soft); }
.qm-head .spacer { margin-left: auto; }
.qm-asof { font-size: .74rem; color: var(--ink-mute); white-space: nowrap; }
.qm-btn { font: inherit; font-size: .8rem; font-weight: 650; cursor: pointer;
  border: 1px solid var(--line-strong); background: var(--card-bg);
  color: var(--ink-soft); border-radius: 999px; padding: 3px 12px; }
.qm-btn:hover { border-color: var(--accent); color: var(--accent); }
.qm-close { border: none; background: transparent; font-size: 1.3rem;
  line-height: 1; color: var(--ink-mute); cursor: pointer; padding: 0 2px; }
.qm-close:hover { color: var(--accent); }
.qm-body { padding: 16px 20px 20px; }
.qm-msg { padding: 24px; text-align: center; color: var(--ink-mute); }
.qm-err { border: 1px solid var(--danger); background: #fdeaec;
  color: var(--danger); border-radius: var(--r-sm); padding: 10px 14px;
  font-size: .86rem; margin-bottom: 12px; }
.qm-excluded { display: flex; gap: 10px; align-items: flex-start;
  background: #f5f1fd; border: 1px solid #e2d6f7;
  border-left: 4px solid var(--dash-unmapped); border-radius: var(--r-sm);
  padding: 9px 12px; margin-bottom: 18px; font-size: .84rem;
  color: var(--ink-soft); }
.qm-excluded b { color: var(--dash-unmapped); }
.qm-section-label { font-size: .76rem; text-transform: uppercase;
  letter-spacing: .05em; color: var(--ink-mute); font-weight: 650;
  margin: 4px 2px 10px; }
.item-card { border: 1px solid var(--line); border-radius: var(--r-md);
  background: var(--card-bg); box-shadow: var(--shadow); margin-bottom: 12px;
  overflow: hidden; }
.item-card.missed { border-color: #eab5bd; }
.item-card > .prompt { padding: 10px 14px; border-bottom: 1px solid var(--line);
  display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.item-card > .prompt .qno { font-size: .72rem; font-weight: 650;
  color: var(--ink-mute); font-variant-numeric: tabular-nums; }
.item-card > .prompt .qtext { color: var(--ink); font-weight: 650;
  font-size: .95rem; }
.badge-missed { font-size: .68rem; font-weight: 700; text-transform: uppercase;
  letter-spacing: .04em; color: var(--danger); background: #fdeaec;
  border: 1px solid #eab5bd; border-radius: 999px; padding: 1px 8px; }
.passes { display: grid; grid-template-columns: 1fr 1fr; }
.pass { padding: 12px 14px; }
.pass + .pass { border-left: 1px solid var(--line); }
.pass > .phdr { display: flex; align-items: baseline; gap: 8px;
  margin-bottom: 9px; }
.pass > .phdr .name { font-size: .74rem; text-transform: uppercase;
  letter-spacing: .04em; font-weight: 650; color: var(--ink-soft); }
.pass > .phdr .n { font-size: .72rem; color: var(--ink-mute); }
.pass.reread > .phdr .name { color: var(--dash-unmapped); }
.rate { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.rate .bar { flex: 1; height: 7px; border-radius: 999px; background: #f0dfe2;
  overflow: hidden; }
.rate .bar > i { display: block; height: 100%; background: var(--ok); }
.rate.bad .bar > i { background: var(--danger); }
.rate .txt { font-size: .78rem; font-weight: 650; color: var(--ink-soft);
  font-variant-numeric: tabular-nums; white-space: nowrap; }
.opt-none { font-size: .8rem; color: var(--ink-mute); font-style: italic; }
.opts { display: flex; flex-direction: column; gap: 5px; }
.opt { display: grid; grid-template-columns: 1fr auto; gap: 8px 10px;
  align-items: center; }
.opt .lbl { display: flex; align-items: center; gap: 6px; min-width: 0; }
.opt .mark { flex: none; width: 15px; text-align: center; font-weight: 700;
  font-size: .82rem; }
.opt .txt { white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  font-size: .82rem; color: var(--ink); }
.opt .cnt { font-size: .78rem; font-weight: 650; color: var(--ink-soft);
  font-variant-numeric: tabular-nums; white-space: nowrap; }
.opt .track { grid-column: 1 / -1; height: 5px; border-radius: 999px;
  background: var(--sunken); overflow: hidden; }
.opt .track > i { display: block; height: 100%; }
.opt.correct .mark { color: var(--ok); }
.opt.correct .track > i { background: var(--ok); }
.opt.wrong .mark { color: var(--danger); }
.opt.wrong .txt { color: var(--danger); }
.opt.wrong .track > i { background: var(--danger); }
.pp-scroll { overflow-x: auto; border: 1px solid var(--line);
  border-radius: var(--r-md); box-shadow: var(--shadow);
  background: var(--card-bg); }
table.pp { border-collapse: collapse; width: 100%; min-width: 720px; }
table.pp th { text-align: left; font-size: .7rem; text-transform: uppercase;
  letter-spacing: .04em; color: var(--ink-mute); background: var(--sunken);
  padding: 7px 9px; border-bottom: 1px solid var(--line-strong);
  white-space: nowrap; }
table.pp th.qh { text-align: center; cursor: help; }
table.pp td { padding: 6px 9px; border-bottom: 1px solid var(--line);
  vertical-align: middle; font-size: .84rem; }
table.pp td.name { font-weight: 650; color: var(--ink);
  font-variant-numeric: tabular-nums; white-space: nowrap; }
table.pp td.pass-tag { font-size: .7rem; text-transform: uppercase;
  letter-spacing: .03em; color: var(--ink-mute); white-space: nowrap; }
table.pp td.pass-tag.reread { color: var(--dash-unmapped); font-weight: 650; }
table.pp td.cell { text-align: center; }
.mk { display: inline-flex; align-items: center; justify-content: center;
  min-width: 20px; height: 20px; border-radius: 6px; font-size: .78rem;
  font-weight: 700; padding: 0 5px; }
.mk.ok { background: #eaf6ef; color: var(--ok); border: 1px solid #bfe3cd; }
.mk.no { background: #fdeaec; color: var(--danger); border: 1px solid #eab5bd;
  cursor: help; }
.mk.blank { color: var(--ink-mute); }
tr.forced-row td { background: #faf7fe; }
tr.forced-row td.name { color: var(--dash-unmapped); }
.forced-tag { font-size: .72rem; font-weight: 650; color: var(--dash-unmapped);
  background: #f5f1fd; border: 1px solid #e2d6f7; border-radius: 999px;
  padding: 1px 8px; white-space: nowrap; }
tr.qm-unreadable td { color: var(--dash-amber); background: #fffceb; }
.later-row td { background: var(--sunken); font-size: .8rem;
  color: var(--ink-soft); }
.later-row.hidden { display: none; }
.later-wrap { display: flex; flex-direction: column; gap: 4px; padding: 2px 0; }
.later-line { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.later-line .an { font-size: .72rem; font-weight: 650; color: var(--ink-mute);
  white-space: nowrap; }
.chip { display: inline-flex; align-items: center; gap: 4px; padding: 1px 7px;
  border-radius: 999px; font-size: .74rem; white-space: nowrap;
  max-width: 260px; overflow: hidden; text-overflow: ellipsis; }
.chip.ok { background: #eaf6ef; color: #1f7a46; border: 1px solid #bfe3cd; }
.chip.no { background: #fdeaec; color: var(--danger); border: 1px solid #eab5bd; }
.expander { font: inherit; font-size: .74rem; font-weight: 650; cursor: pointer;
  border: 1px solid var(--line-strong); background: var(--card-bg);
  color: var(--ink-mute); border-radius: 999px; padding: 0 8px;
  line-height: 1.6; }
.expander:hover { border-color: var(--accent); color: var(--accent); }
.qm-legend { display: flex; gap: 14px; flex-wrap: wrap; margin: 8px 2px 14px;
  font-size: .76rem; color: var(--ink-mute); }
.qm-legend span { display: inline-flex; align-items: center; gap: 5px; }
@media (max-width: 720px) { .passes { grid-template-columns: 1fr; }
  .pass + .pass { border-left: none; border-top: 1px solid var(--line); } }
__DOWNLOAD_CSS__
</style></head>
<body>
<!-- THE OVERVIEW BLOCK: the header row, then the four condensed pills, then
     the alarm row. One section about who is here and how it is going. -->
<div class="dash-overview" id="overview">
  <div class="dash-top">
    <h1>__SESSION_TITLE__</h1>
    <span class="hdr-rule"></span>
    <span class="hdr-session"><span class="hdr-key">Session</span>
      <code class="hdr-code">__SESSION_CODE__</code></span>
    <span class="hdr-dot">&middot;</span>
    <span class="dash-counts" id="counts"></span>
    <label class="dash-controls" title="Not arrived = has not opened a page yet (participant.visited). Terminal rows — a screen-out, a declined consent — are never hidden, however they got there.">
      <input type="checkbox" id="show-not-arrived">
      show not-arrived rows</label>
    <span class="dash-status" id="status">connecting…</span>
    __DOWNLOAD_BUTTON__
  </div>
  <div class="ov-strip" id="ov-strip"></div>
  <div class="ov-alert" id="ov-alert"></div>
</div>
<!-- THE SCROLL CONTAINER: the summary above stays put, the <thead> below pins,
     and ONLY these rows scroll. See .dash-scroll / thead sticky in the CSS. -->
<div class="dash-scroll">
<table class="dash">
  <thead><tr>__COLGROUP__</tr></thead>
  <tbody id="rows"><tr><td colspan="6">Waiting for first data…</td></tr></tbody>
</table>
</div>
<!-- THE QUIZ-MISTAKES OVERLAY. Empty until the Quiz header's ⓘ is clicked; the
     panel JS fills it from one /quiz_mistakes fetch. Outside the table, so a
     broken panel cannot touch a single row. -->
<div class="qm-overlay" id="qm-overlay" aria-hidden="true"></div>
<!-- THE DOWNLOAD DATA OVERLAY (data_download.py), when its switch is on. -->
__DOWNLOAD_OVERLAY__
<script>
'use strict';
var DATA_URL = '__DATA_URL__';
var POLL_MS = Math.max(2000, parseInt('__POLL_MS__', 10) || 2000);
/* INJECTED from this session's timeline (timeline_for_apps in
   experimenter_dashboard.py), never retyped here: the client's idea of the
   step order must be the server's. */
var STEPS = __STEPS_JSON__;
var inFlight = false;      // skip a tick while the previous one is running
/* Set by fitTimeline when a track is too narrow for "2 of 10": the marker then
   reads "2/10". Read by timelineHTML, so it lands on the next paint. */
var compactMarkers = false;
var lastGood = null;
/* THE STALE-DATA BANNER's state (Julian, 2026-08-23). When a refresh fails the
   banner must say WHEN the last good data is from AND how long ago that was,
   with the age counting up while the server stays down — so a blip and a dead
   server look different at a glance. All three are needed:
     lastGoodAtMs   client clock at the last SUCCESSFUL load. The age is
                    measured from HERE, on the client's own clock, so it is
                    immune to any skew between the operator's browser and the
                    server — and it is also the base clock the live timer pills
                    tick from, so the two features share one notion of "when did
                    the good data arrive".
     lastGoodWall   the wall-clock time of that load, formatted once.
     failing        whether the LAST tick failed — drives the banner's text and
                    whether the 1s ticker keeps re-timestamping the age. */
var lastGoodAtMs = null;
var lastGoodWall = '';
var failing = false;

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
  });
}
function fmtSecs(s) {
  if (s == null) return '';
  var m = Math.floor(s / 60), r = s % 60;
  return m + ':' + (r < 10 ? '0' : '') + r;
}
/* AGE FOR THE STALE-DATA BANNER — how long ago the last good load was. Its own
   format, not fmtSecs: a stale banner reading "245:12" is unreadable at the
   glance it exists for (a blip vs a dead server), so this steps up units —
   "8s", "3m 20s", "1h 05m" — and stays legible however long the server stays
   down. */
function fmtAge(s) {
  if (s == null || s < 0) return '';
  if (s < 60) return s + 's';
  var m = Math.floor(s / 60), r = s % 60;
  if (m < 60) return m + 'm ' + (r < 10 ? '0' : '') + r + 's';
  var h = Math.floor(m / 60); m = m % 60;
  return h + 'h ' + (m < 10 ? '0' : '') + m + 'm';
}
/* ONE TIME PILL — a tiny key (`intro`/`total`) and the time. A LIVE pill gets
   `data-live` = its current seconds, which tickLivePills() reads and advances
   every second (the base is re-set on each successful poll). No value -> no
   pill, so a row with no usable stamp shows an empty cell, never `0:00`. */
function timePill(key, seconds, live, title) {
  if (seconds == null) return '';
  return '<span class="pill time-pill' + (live ? ' pill-live' : '') + '"' +
    (live ? ' data-live="' + seconds + '"' : '') +
    (title ? ' title="' + esc(title) + '"' : '') +
    '><i>' + esc(key) + '</i><em>' + fmtSecs(seconds) + '</em></span>';
}

function timelineHTML(row, meta) {
  var stepIdx = STEPS.indexOf(row.step);
  var cells = '';
  for (var i = 0; i < STEPS.length; i++) {
    var inner;
    if (i === stepIdx) {
      if (row.terminal) {
        inner = '<span class="marker terminal-marker" title="' +
                esc(row.terminal_label) + '">' + row.terminal_emoji + '</span>';
      } else if (row.step === 'done') {
        inner = '<span class="marker done-marker">✓</span>';
      } else if (row.round != null) {
        /* ANY multi-round app, as the app declares it (C.MONITOR_ROUNDS):
           "2 of 10" when the server sends a total, "2" when it does not. */
        inner = '<span class="marker">' + esc(row.round) +
                (row.round_total ? (compactMarkers ? '/' : ' of ') +
                                   esc(row.round_total) : '') +
                '</span>';
      } else {
        inner = '<span class="marker">●</span>';
      }
    } else {
      inner = '<span class="dot"></span>';
    }
    cells += '<div class="stepcell' + (i < stepIdx ? ' donestep' : '') + '">' +
             inner + '</div>';
  }
  return '<div class="tl">' + cells + '</div>';
}

function quizHTML(q) {
  if (!q) return '';
  var cls = 'quizcell q-' + q.state, body, title = '';
  /* U+00D7 multiplication sign, not U+2717 ballot X: the ballot X is tofu in
     several Linux system fonts (measured in the render check's Chromium). */
  if (q.state === 'green') body = '<span>✓ ' + q.display + '</span>';
  /* FORCED: advanced past the quiz by an experimenter without answering it.
     Says the WORD rather than a count — a count here would be read as attempts
     the participant made, which is the very confusion this state exists to
     end. The tooltip carries the explanation. */
  else if (q.state === 'forced') {
    body = '<span>forced</span>';
    title = 'advanced past the quiz from the admin panel — no correct answer ' +
            'was ever submitted';
  }
  else if (q.state === 'red') body = '<span>' + q.attempts_wrong + '×</span>';
  else if (q.state === 'progress')
    body = '<div class="fillbar" style="width:' + (q.fill * 100) + '%"></div>' +
           '<span>' + q.attempts_wrong + '×</span>';
  else body = '<span>&nbsp;</span>';
  return '<div class="' + cls + '"' +
         (title ? ' title="' + esc(title) + '"' : '') + '>' + body + '</div>';
}

/* THE STATE COLUMN IS A COLLECTION OF PILLS (Julian, 2026-08-13), not one
   state. Two kinds share the cell and ACCUMULATE:
     * OUTCOME pills — how the row ended: a terminal state, or the green
       finished tick. At most one of these.
     * CONDITION pills — facts that persist REGARDLESS of outcome: the yellow
       timing warning while a phase runs long, the lab's red Non-SEPA payment
       flag, the violet unplaced-app notice. A FINISHED participant with a
       flagged condition shows BOTH the tick and the condition pill — finishing
       does not make the condition go away.
   Order: outcome first, then conditions, so a row reads "what happened, then
   what to know about it". */
function stateHTML(row) {
  var pills = [];
  if (row.terminal)
    /* THE EMOJI IS OPTIONAL. An exit code with no EXIT_CODE_META entry has
       none, and it renders with none — never a placeholder glyph, because an
       invented one would make an undeclared code look styled. The pill is red
       because an undeclared code defaults to PREMATURE, not because it is
       unrecognised: a code declaring kind='finished' comes out green above. */
    /* .sp-text is what a crowded cell may hide (see .sp-compact) — and ONLY
       when there is an emoji left to carry the pill; an emoji-less ending
       keeps its words, never shrinking to an empty pill. */
    pills.push('<span class="spill spill-terminal" title="' +
               esc(row.terminal_label) + '">' +
               (row.terminal_emoji
                  ? '<span class="emoji">' + esc(row.terminal_emoji) +
                    '</span><span class="sp-text">' +
                    esc(row.terminal_label) + '</span>'
                  : esc(row.terminal_label)) + '</span>');
  else if (row.finished)
    pills.push('<span class="spill spill-finished" title="finished">✓' +
               '<span class="sp-text"> finished</span></span>');
  /* UNRECOGNISED APP: the timeline shows no marker for this row, so this cell
     has to say WHY — otherwise a row with no marker reads as a glitch. Names
     the app: it is not in this session's app_sequence, so the timeline (built
     from that sequence) has no step for it. Other pills accumulate next to
     it: both facts matter. */
  if (row.step === 'unmapped')
    pills.push('<span class="spill spill-unmapped" title="this app is not in ' +
               'the app_sequence of this session, so the timeline has no step ' +
               'for it">⁉️ app “' +
               esc(row.unmapped_app) + '” not on the timeline</span>');
  /* WAITING FOR — WHO this participant is blocked on, by their PARTICIPANT
     LABEL, never an in-session number. Rendered ONLY while they are actually
     waiting: nothing at all, no dash and no placeholder, for everybody else.
     That is why it is a pill in this cell rather than a column — a column would
     be empty for almost every row on almost every screen.
     INERT ON THIS TEMPLATE, DELIBERATELY: nothing ships a wait page, so
     `waiting_for` is [] for everyone (see _waiting_for and .claude/decisions/dashboard.md). It is
     implemented and tested against the shape a real wait page produces so a fork
     adding group matching gets the operator view for free. Do not delete it as
     dead code.
     Outlined ACCENT BLUE: an outlined pill is what this cell already uses for a
     condition that is DEVELOPING rather than settled (monitor outlined red,
     return outlined amber), and blue reads as informational rather than wrong —
     nobody is in trouble for waiting.
     TRUNCATED EXPLICITLY at two names: a silent cap would be a claim that the
     list is complete, so the remainder is stated as +N and the full list is in
     the tooltip. */
  if (row.waiting_for && row.waiting_for.length) {
    var who = row.waiting_for.map(esc),
        shown = who.slice(0, 2).join(', ') +
                (who.length > 2 ? ' +' + (who.length - 2) : '');
    pills.push('<span class="spill spill-waiting" title="Waiting for: ' +
               who.join(', ') + '">⏳ waiting for ' + shown + '</span>');
  }
  /* THE TIMING PILL names WHICH phase is slow and by how much: the section,
     and the elapsed IN that section — which is exactly the number the
     per-phase threshold judged (row.stall_elapsed, see _stall_elapsed), never
     a second measurement that could disagree with the verdict. The threshold
     it tripped is in the tooltip; the header's ⓘ lists all four. */
  if (row.stalled)
    pills.push('<span class="spill spill-stall" title="' +
               fmtSecs(row.stall_elapsed) + ' in this phase — amber past ' +
               fmtSecs(row.stall_limit) + ' (tune in settings.py; all ' +
               'thresholds under the State header’s ⓘ)">⚠️ ' +
               esc(row.stall_section) + ' ' + fmtSecs(row.stall_elapsed) +
               '</span>');
  /* TAB-MONITOR COUNT WHILE IT CLIMBS: count and limit TOGETHER (a bare "2"
     is unreadable; "2 of 3" is somebody about to be ejected). The limit is
     the configured tab_monitor_max_violations, shipped in the row — never a
     number written into this markup. Active rows only: after the DQ the
     terminal pill says it. */
  if (row.monitor_count != null)
    pills.push('<span class="spill spill-monitor" title="Tab/focus losses ' +
               'counted by the server monitor — disqualified on reaching ' +
               'the limit (tab_monitor_max_violations). Someone to speak to ' +
               'BEFORE that happens.">👀 ' + row.monitor_count +
               (row.monitor_max != null ? ' of ' + row.monitor_max : '') +
               '</span>');
  /* THE ONLINE OBSERVATIONS, next to the tab count (2026-12-07): what the
     screen recorder saw, from the stored fields (_online_observations). The
     server ships them for an ONLINE session only — a lab row never has them.
     Two styles, one rule: OUTLINED RED (the tab count's own style) only while
     a count can still REMOVE this participant, i.e. the server shipped a
     limit (ai_marker_max: level 'remove', active row) or the AI panel is
     showing right now on an enforcing page; otherwise OUTLINED ACCENT BLUE —
     informational, nobody is removed for it (record-only, 'warn', the
     side panel always, a finished row). Conditions, so they stay on a
     finished row. 🤖 is the marker removal's own emoji, as 👀 is the tab
     DQ's.
     PRE-AGREEMENT SIGHTINGS (ai_marker_before; Julian, 2026-12-07): showings
     on the `before` pages, logged but never counted. ALWAYS BLUE and never
     part of the "of N": inside the 🤖 pill as a separate ".sp-before" segment
     ("🤖 1 of 2 · +1 before", the segment in accent blue even inside a red
     pill, so the red stays on the number that can remove), or, with nothing
     counted, as their own blue pill "🤖 before 1". One pill either way: the
     State column's width budget. */
  var aiBefore = row.ai_marker_before != null
      ? '<span class="sp-before"> · +' + esc(row.ai_marker_before) +
        ' before</span>' : '';
  var aiBeforeTitle = row.ai_marker_before != null
      ? ' Also seen ' + row.ai_marker_before + '× BEFORE the agreement ' +
        '(the entry pages): recorded only, never counted, nobody warned.' : '';
  if (row.ai_marker_count == null && !row.ai_marker_showing &&
      row.ai_marker_before != null)
    pills.push('<span class="spill spill-ai spill-observe" title="' +
               esc('AI-assistant panel seen on the entry pages, before the ' +
                   'agreement: ' + row.ai_marker_before + '×. Recorded only, ' +
                   'never counted toward removal, the participant saw ' +
                   'nothing.') + '">🤖 before ' + esc(row.ai_marker_before) +
               '</span>');
  if (row.ai_marker_count != null || row.ai_marker_showing) {
    var aiArmed = row.ai_marker_max != null ||
                  (row.ai_marker_showing && row.ai_marker_level === 'remove');
    var aiTitle = 'AI-assistant panel seen on the page (agent_marker_count: ' +
                  'distinct showings) — ' +
                  (row.ai_marker_level === 'remove'
                     ? 'removed on reaching the limit ' +
                       '(ai_agent_marker_max_warnings)'
                     : row.ai_marker_level === 'warn'
                       ? 'the participant is warned each time, never removed'
                       : 'recorded only, the participant sees nothing') +
                  (row.ai_marker_showing ? '. Showing NOW on their page.' : '') +
                  aiBeforeTitle;
    pills.push('<span class="spill spill-ai ' +
               (aiArmed ? 'spill-monitor' : 'spill-observe') +
               '" title="' + esc(aiTitle) + '">🤖 ' +
               (row.ai_marker_count != null ? esc(row.ai_marker_count) : '') +
               (row.ai_marker_max != null && row.ai_marker_count != null
                  ? ' of ' + esc(row.ai_marker_max) : '') +
               (row.ai_marker_showing ? ' now' : '') + aiBefore + '</span>');
  }
  if (row.side_panel_count != null || row.side_panel_suspect)
    pills.push('<span class="spill spill-panel spill-observe" title="' +
               'Recorded only (the participant sees nothing). ' +
               (row.side_panel_count != null
                  ? 'Focus left the page with the tab still visible ' +
                    '(a browser side panel, a second screen, an OS dialog): ' +
                    esc(row.side_panel_count) + '×. ' : '') +
               (row.side_panel_suspect
                  ? 'Suspect: the page narrowed while focus or the pointer ' +
                    'left it on the right, as when a side panel opens.' : '') +
               '">◧ panel' +
               (row.side_panel_count != null
                  ? ' ' + esc(row.side_panel_count) : '') +
               (row.side_panel_suspect ? ' · suspect' : '') + '</span>');
  /* FINISHED BUT NO RETURN CLICK (redirect sessions only — the server sends
     awaiting_return only when prolific_completion_redirects is on, because
     with no button there is nothing to have clicked; see _participant_row's
     gate comment). Best-effort: the stamp rides the live socket, so treat as
     "go look", not proof. */
  if (row.awaiting_return)
    pills.push('<span class="spill spill-return" title="Finished the study ' +
               'but no “Back to Prolific” click was recorded — their ' +
               'submission may still be open (unpaid) on the platform">' +
               '↩ no return click</span>');
  /* NON-SEPA (lab only): the bank form's SEPA check recorded a NO. The server
     sends non_sepa only for sepa === 0 in a lab session — null (the check
     never ran: every Prolific row, and any lab config not collecting bank
     details) is NO pill, and a non-Dutch but in-SEPA account is NO pill
     either (see _non_sepa_ids for all three narrowings). */
  if (row.non_sepa)
    pills.push('<span class="spill spill-nonsepa" title="This participant’s ' +
               'IBAN is outside the SEPA area — check the transfer will work ' +
               'before they leave">Non-SEPA</span>');
  if (!pills.length)
    return row.arrived ? ''
         : '<span style="color:var(--ink-mute)">not arrived</span>';
  return '<div class="state-pills">' + pills.join('') + '</div>';
}

/* ======================= CLIENT-SIDE COLUMN SORTING ======================
   The rows already live in the page (the poll ships them as JSON and renderRow
   paints them), so sorting is done HERE, in the browser — it therefore works
   identically embedded in the oTree tab and standalone online, and needs no
   round-trip. `sortKey`/`sortDir` are module state, and repaint() re-applies
   them after EVERY 2s refresh, so a chosen sort survives the auto-refresh
   instead of snapping back to the server's default order on the next tick.

   THE DEFAULT IS THE STATE SORT (Julian, 2026-08-29): the monitor loads already
   grouped by statusRank ascending — active rows first (sorted by name), then
   finished, then the terminal/dq red rows, then not-arrived at the bottom, then
   error — so the red/terminal rows are grouped and the not-arrived rows sit at
   the bottom the moment the page opens, with no click required (.claude/decisions/dashboard.md:
   the monitor defaults to the state sort). The server still ships rows in natural-name,
   unlabelled-last order (sort_rows_by_displayed_name), and one click on the
   Participant header restores that name order. A column's click sets its key and
   resets to ascending; clicking the SAME column again flips the direction.

   THE TIMELINE COLUMN HAS NO KEY and is never made sortable (Julian,
   2026-08-25): it stays the per-row complete/advance action, not a sort. */
var sortKey = 'state';
var sortDir = 1;   // +1 ascending, -1 descending

/* Natural order, the CLIENT twin of natural_label_key / displayed_name on the
   server: digit runs compare AS NUMBERS and before text, text compares
   case-folded. One concept, and the two implementations must agree — a study
   whose seats are `a2 … a10` is the case that exposes a plain-string sort (the
   same trap the server comment records). */
function dispName(r) { return String(r.label || r.code || ''); }
/* Rows with NO LABEL (rendered as a bare participant code) sink below the
   labelled ones — the SAME "unlabelled last" rule the server's displayed-name
   order applies (sort_rows_by_displayed_name / the session_snapshot sort key:
   `1 if not label else 0`). Without this the client twin drifted: a bare code
   sorted purely by its own characters and jumped to wherever it happened to
   land, so clicking Participant did NOT restore the server's order "exactly"
   (.claude/decisions/dashboard.md, "click-to-sort") — and it only failed when a code sorted
   ahead of a real label, i.e. invisibly, on the random code. */
function noLabelRank(r) { return r.label ? 0 : 1; }
function naturalKey(s) {
  /* \\d / \\D so Python emits a single backslash into the JS (this template
     string is NOT raw — same doubling as QM_URL's regex below). */
  return (String(s == null ? '' : s).match(/\\d+|\\D+/g) || []).map(function (run) {
    return /^\\d+$/.test(run)
      ? {num: true, v: parseInt(run, 10)}
      : {num: false, v: run.toLowerCase()};
  });
}
function naturalCompare(a, b) {
  var ka = naturalKey(a), kb = naturalKey(b), n = Math.min(ka.length, kb.length);
  for (var i = 0; i < n; i++) {
    var x = ka[i], y = kb[i];
    if (x.num && y.num) { if (x.v !== y.v) return x.v - y.v; }
    else if (!x.num && !y.num) { if (x.v < y.v) return -1; if (x.v > y.v) return 1; }
    else return x.num ? -1 : 1;   // a numeric run sorts before a text run
  }
  return ka.length - kb.length;
}

/* Numeric sort values. A MISSING value is -1 so a not-yet-reached row (no quiz,
   no earnings, no clock) sorts as the smallest — bottom in descending, which is
   where "hasn't got there yet" belongs when you are ranking by most-of-X. */
function quizNum(r) { return r.quiz ? (r.quiz.attempts_wrong || 0) : -1; }
function timeNum(r) {
  var t = (r.total_seconds != null) ? r.total_seconds : r.intro_seconds;
  return (t == null) ? -1 : t;
}
function earnNum(r) { return (r.earnings == null) ? -1 : r.earnings; }

/* STATUS RANK for the State column (Julian, 2026-08-25): ACTIVE/LIVE first,
   then DONE, then DQ, then not-yet-arrived — so ascending puts the people who
   need watching at the top and the settled rows (finished + disqualified)
   below, exactly as asked. Order of tests matters: a terminal row can also be
   `finished`-shaped or never have `arrived`, so DQ is decided FIRST.
     0 active   — arrived, still going (in progress; stalled is still active)
     1 done     — finished normally
     2 dq       — any terminal/ended-early state (screen-out, DQ, declined)
     3 waiting  — not arrived yet (usually hidden anyway)
   The row tint uses the same three outcome flags, so the grouping the eye sees
   (amber/green/red) and the sort order cannot disagree. */
function statusRank(r) {
  if (r.error) return 4;
  if (r.terminal) return 2;
  if (r.finished) return 1;
  if (r.arrived) return 0;
  return 3;
}

/* One comparator, switched on the active key. The PRIMARY comparison carries
   the direction; the tiebreak is ALWAYS ascending natural name, so equal rows
   read down the room the same way whichever direction the primary is in. */
function cmpRows(a, b) {
  var d = 0;
  switch (sortKey) {
    case 'label':    d = (noLabelRank(a) - noLabelRank(b)) ||
                         naturalCompare(dispName(a), dispName(b)); break;
    case 'quiz':     d = quizNum(a) - quizNum(b); break;
    case 'time':     d = timeNum(a) - timeNum(b); break;
    case 'earnings': d = earnNum(a) - earnNum(b); break;
    case 'state':    d = statusRank(a) - statusRank(b); break;
    default: return 0;
  }
  if (d !== 0) return d * sortDir;
  return naturalCompare(dispName(a), dispName(b));   // stable, always ascending
}

/* Write the ▲/▼ marker onto the active column only, and set aria-sort for
   assistive tech. Called from repaint(), so it re-asserts after every refresh
   (the header markup is static and never repainted, but the state it reflects
   changes on click). */
function updateSortIndicators() {
  var ths = document.querySelectorAll('table.dash thead th.sortable');
  Array.prototype.forEach.call(ths, function (th) {
    var ind = th.querySelector('.sort-ind');
    if (th.getAttribute('data-sort') === sortKey) {
      if (ind) ind.textContent = sortDir > 0 ? '▲' : '▼';
      th.setAttribute('aria-sort', sortDir > 0 ? 'ascending' : 'descending');
    } else {
      if (ind) ind.textContent = '';
      th.removeAttribute('aria-sort');
    }
  });
}

/* Wire the click-to-sort once. A click on a `.th-info` icon (the quiz-mistakes
   opener, the stall legend) is NOT a sort — those keep their own behaviour, so
   the handler bails when the click landed on one. */
function makeSortable() {
  var ths = document.querySelectorAll('table.dash thead th.sortable');
  Array.prototype.forEach.call(ths, function (th) {
    th.addEventListener('click', function (ev) {
      if (ev.target.closest && ev.target.closest('.th-info')) return;
      var key = th.getAttribute('data-sort');
      if (sortKey === key) sortDir = -sortDir;
      else { sortKey = key; sortDir = 1; }
      if (lastGood) repaint(lastGood);   // re-render in the new order at once
      else updateSortIndicators();       // no data yet: at least show the arrow
    });
  });
}

function renderRow(row, meta) {
  if (row.error) {
    return '<tr class="error-row"><td class="c-label">' +
      esc(row.label || row.code) + '</td><td colspan="5">row failed to ' +
      'build — see server log (participant unaffected)</td></tr>';
  }
  var cls = [];
  if (row.entry_only) cls.push('entry-only');
  if (row.stalled) cls.push('stalled');
  if (row.terminal) cls.push('terminal-row');
  if (row.finished) cls.push('finished-row');
  if (row.step === 'unmapped') cls.push('unmapped-row');
  var label = row.label
    ? esc(row.label)
    : '<span class="code-fallback">' + esc(row.code) + '</span>';
  var pageHint = row.arrived && !row.finished
    ? '<span class="page-hint">' + esc(row.current_page) + '</span>' : '';
  /* PILLS, not bare cells (round-2 item 7). Money keeps its currency; the
     pill is what makes the two quantity columns read as quantities. */
  var earn = row.earnings != null
    ? '<span class="pill pill-earn">' + row.earnings.toFixed(2) +
      (meta.currency ? ' ' + esc(meta.currency) : '') + '</span>'
    : '';
  /* THE TWO TIME PILLS (Julian, 2026-08-23). INTRO freezes at the intro
     boundary; TOTAL counts from their first page and keeps going, intro
     included. A live pill carries `data-live` = its base seconds and is ticked
     up client-side every second by tickLivePills() — so it advances between the
     2s polls AND keeps advancing when a poll is FAILING (the same last-good
     mechanism as the stale banner). A live pill is marked by COLOUR (+ tooltip),
     never a suffix: an appended "…" read as a truncated value on review
     (2026-08-12). The value must always read as a clean time. */
  var intro = timePill('intro', row.intro_seconds, row.intro_live,
    row.intro_live ? 'time in the intro app so far — still going'
                   : 'time spent in the intro app (frozen once they left it)');
  var total = timePill('total', row.total_seconds, row.total_live,
    'total time since they started — the intro included' +
    (row.total_live ? ', still counting' : ''));
  var intro_cell = intro + total;
  return '<tr class="' + cls.join(' ') + '">' +
    '<td class="c-label">' + label + pageHint + '</td>' +
    '<td class="c-timeline">' + timelineHTML(row, meta) + '</td>' +
    '<td class="c-quiz">' + quizHTML(row.quiz) + '</td>' +
    '<td class="c-instr">' + intro_cell + '</td>' +
    '<td class="c-earn">' + earn + '</td>' +
    '<td class="c-state">' + stateHTML(row) + '</td>' +
    /* ADD A COLUMN HERE (render): one more td, matching the <th> you added
       to the header and the key you added in _participant_row. */
    '</tr>';
}

/* ============================ THE OVERVIEW ================================
   FOUR CONDENSED PILLS, one per KIND of question, generated from the snapshot.
   Nothing here repeats a number the header census already carries: `finished`
   and `ended early` moved OFF that line into the Participants pill, and
   `in progress` and `stalled` moved with them, because each was a subset of a
   count it sat beside (arrived ⊇ in progress ⊇ stalled) and nothing said so.
   The header keeps ONE count — a ratio, which explains its own relationship —
   and the pills carry the split: in progress + finished + ended early = arrived.

   Every value is escaped with esc() before it reaches the DOM, including
   treatment names and exit-code labels. The rule here is not conditional on
   where text came from (these templates do not auto-escape; a reflected XSS
   happened once already), and one of these values — the waiting-for pill's
   participant labels — is genuinely participant-supplied.
   ========================================================================= */
function ovPair(key, value, den) {
  return '<span class="ov-pair"><i>' + esc(key) + '</i><em>' + esc(value) +
         '</em>' + (den ? '<s class="ov-den">' + esc(den) + '</s>' : '') +
         '</span>';
}

function treatmentsHTML(data) {
  var t = data.treatments;
  /* FEWER THAN TWO CELLS -> NOTHING. With one cell the numbers would restate
     what the Participants pill already says (its assigned count is everyone who
     reached the instructions, its finished count IS the session finished), and
     a one-cell study has no distribution to show. The honest display of no
     distribution is nothing. An OFF-SCHEME value still forces the pill: there
     is genuinely something to see then. */
  if (!t || !t.cells) return '';
  if (t.cells.length < 2 && !(t.off_scheme && t.off_scheme.length)) return '';
  var parts = t.cells.map(function (c) {
    /* finished / assigned. The DENOMINATORS side by side are the balance the
       assigner maintains; the numerators are completion. */
    return '<span class="ov-pair"><i>' + esc(c.cell) + '</i><em>' +
           c.finished + '</em><s>/</s><u>' + c.assigned + '</u></span>';
  });
  (t.off_scheme || []).forEach(function (o) {
    parts.push('<span class="ov-tail">' + o.n + ' ' + esc(o.value) +
               ' (not a current cell)</span>');
  });
  if (t.unassigned) {
    parts.push('<span class="ov-tail">' + t.unassigned + ' unassigned</span>');
  }
  return '<span class="ov ov-treat" title="Treatment cells. Each pair is ' +
    'FINISHED of ASSIGNED, so the denominators side by side are the balance ' +
    'the assigner maintains (least-filled cell on arrival, random tie-break) ' +
    'and the numerators are completion. Assigned minus finished is NOT still ' +
    'going: it also holds anyone who abandoned or was ejected after the ' +
    'instructions. Names come from settings.TREATMENT_CELLS, so this can ' +
    'never show a treatment the code does not have.">' +
    '<b class="ov-label">Treatments</b>' + parts.join('') + '</span>';
}

function endingsHTML(data) {
  var e = data.endings;
  if (!e) return '';
  var NL = '\\n';
  /* The tooltip enumerates EVERY reason, including the zeros, so "nobody
     declined consent" is distinguishable from "we do not track that". */
  var lines = e.groups.map(function (g) {
    var head = '   ' + g.label + ' — ' + g.n;
    var kids = g.reasons.map(function (r) {
      return '      ' + r.label + ': ' + r.n;
    });
    return [head].concat(kids).join(NL);
  }).join(NL);
  var tip = 'THE STATE OF PEOPLE — the three buckets that partition everyone ' +
    'who has ARRIVED (the x of y above).' + NL +
    'IN PROGRESS ' + e.in_progress +
    (e.stalled ? ', OF WHICH STALLED ' + e.stalled +
      ' — too long in one phase against that phase threshold. A CONDITION ' +
      'on people who are still going, NOT a fourth outcome, which is why it ' +
      'is nested inside the in-progress number rather than set beside it.' : '') +
    NL + 'FINISHED ' + e.finished + NL + 'ENDED EARLY ' + e.ended_early + NL +
    lines + NL +
    'NOT SHOWN, deliberately: an "abandoned" count. Exit code 0 means "never ' +
    'reached an ending" and is what everyone is initialised to, so live it ' +
    'cannot tell somebody working right now from somebody who closed the tab ' +
    '— they are inside IN PROGRESS.';
  var nest = '<span class="ov-nest"><em>' + e.in_progress + '</em> in progress' +
    (e.stalled ? '<span class="ov-stall">(' + e.stalled + ' stalled)</span>'
               : '') + '</span>';
  return '<span class="ov ov-people" title="' + esc(tip) + '">' +
    '<b class="ov-label">Participants</b>' + nest +
    '<span class="ov-chip"><em>' + e.finished + '</em> finished</span>' +
    '<span class="ov-early"><em>' + e.ended_early + '</em> ended early</span>' +
    '</span>';
}

function earningsHTML(data) {
  var et = data.earnings_total;
  if (!et || et.total == null || !et.n) return '';
  var cur = data.currency ? esc(data.currency) : '';
  return '<span class="ov ov-earn" title="Earnings over the FINISHED ' +
    'participants — the average and the total, both read off the ONE figure ' +
    'summed on the server from the same earnings the rows show, so neither ' +
    'can disagree with the per-row cells. Earnings do not exist until the ' +
    'results page computes them, so this population is forced by the data.">' +
    '<b class="ov-label">Earnings</b>' +
    ovPair('avg', (et.total / et.n).toFixed(2)) +
    ovPair('total', et.total.toFixed(2)) +
    (cur ? '<span class="ov-unit">' + cur + '</span>' : '') +
    '<span class="ov-tail">of ' + et.n + '</span></span>';
}

function timeHTML(data) {
  var ts = data.time_summary;
  if (!ts || (!ts.intro_n && !ts.experiment_n)) return '';
  /* TWO AVERAGES, TWO POPULATIONS, each with its own denominator on the face.
     That is the whole point of the pill: intro time is available from the first
     person who clears the quiz, completion time only once somebody finishes the
     entire study, and reporting both over the finished set (as this did until
     2026-08-19) hid a much larger, much earlier intro population. */
  var out = '<span class="ov ov-time" title="TWO AVERAGES, TWO DIFFERENT ' +
    'POPULATIONS — each over the participants who completed THAT stage. ' +
    'INTRO: mean time inside the intro app, over everyone whose intro time is ' +
    'settled (they have a quiz_done stamp and are out of the intro) — it ' +
    'includes people now in the task, the questionnaire, finished, or ejected ' +
    'after the intro. EXPERIMENT: mean time for the whole run, first stamp to ' +
    'the finished stamp, over those who FINISHED the study; nothing else can ' +
    'have it. Both summed on the server from the same stage timestamps the ' +
    'rows use.">' + '<b class="ov-label">Time (avg)</b>';
  if (ts.intro_n) {
    out += ovPair('intro', fmtSecs(Math.round(ts.intro_avg)),
                  'of ' + ts.intro_n);
  }
  if (ts.experiment_n) {
    out += ovPair('experiment', fmtSecs(Math.round(ts.experiment_avg)),
                  'of ' + ts.experiment_n);
  }
  return out + '</span>';
}

function alertHTML(data) {
  /* THE UNDECLARED-CODE ALARM. Its own row, not a chip crammed into a pill: it
     is a CONFIGURATION defect, it appears only when one exists, and an alarm
     that has to compete for width with routine counts is an alarm nobody sees.
     Empty -> the row collapses (:empty). */
  var e = data.endings;
  if (!e || !e.undeclared || !e.undeclared.length) return '';
  var chips = e.undeclared.map(function (u) {
    return '<span class="ov-flag">' + esc(u.label) +
           (u.n > 1 ? ' \u00d7' + u.n : '') + '</span>';
  }).join('');
  return chips + '<span>an exit code with no <code>EXIT_CODE_META</code> ' +
    'entry — counted as <b>unclassified</b> under ended early, and rendered ' +
    'from its own key because nothing has declared a label, an emoji or a ' +
    'kind for it.</span>';
}

/* The STATE header's threshold legend (item 17), written from the JSON so the
   numbers are always the ones settings.py is currently serving. */
function paintStallLegend(data) {
  var el = document.getElementById('stall-info');
  if (!el || !data.stall_legend) return;
  /* NB the newlines are written '\\n' HERE because this whole page is a Python
     string literal in experimenter_dashboard.py: a bare '\n' would be turned
     into a REAL newline by Python, inside a single-quoted JS string, which is a
     syntax error — and a syntax error anywhere in this script means the poll
     never runs and the table never paints at all. (Measured: it did exactly
     that on the first attempt.) */
  var NL = '\\n';
  /* WHICH CLOCK each limit is judged on rides in the legend itself (`scope`,
     from the server's per-app timeline), so the text stays true for a study
     with different apps instead of naming the template's four. */
  el.title = 'A row turns amber after too long in one PHASE. Most phases ' +
    'count the current page (one round, on a one-page round); those marked ' +
    'whole phase count everything since the phase began. The limits:' + NL +
    data.stall_legend.map(function (p) {
      return '  • ' + p.label + ': ' + fmtSecs(p.seconds) +
             (p.scope === 'phase' ? ' (whole phase)' : '');
    }).join(NL) +
    NL + 'Tune them in settings.py (DASHBOARD_STALL_SECONDS_*).';
}

/* THE LAYOUT FITTING PASS (2026-10-03) — header labels, marker format and the
   state cells, judged from MEASURED widths because only the browser knows how
   wide a label or a pill set renders. The grid itself never moves (tracks are
   minmax(0, 1fr)); this only chooses how the contents fit into it. Reads are
   batched before writes. Returns true when the marker format changed (the
   caller repaints so every row uses it). Wrapped: a bug here costs tidiness,
   never the table. */
var FIT_LADDER = [[], ['tl-tight'], ['tl-tight', 'tl-small'],
                  ['tl-tight', 'tl-wrap'],
                  ['tl-tight', 'tl-stagger'],
                  ['tl-tight', 'tl-stagger', 'tl-wrap']];
function headerOverflows(hdr) {
  /* Too wide, clamped, or — on a one-line rung — taller than one line. The
     last test is the belt to the <wbr> braces above: a label that found a way
     to wrap where it should not have must count as not fitting. */
  var oneLine = !hdr.classList.contains('tl-wrap');
  return Array.prototype.some.call(hdr.children, function (cell) {
    var t = cell.firstElementChild;
    if (!t) return false;
    var lh = parseFloat(getComputedStyle(t).lineHeight) || 12;
    return t.scrollWidth > t.clientWidth + 1 ||
           t.scrollHeight > t.clientHeight + 1 ||
           (oneLine && t.clientHeight > lh * 1.5);
  });
}
function fitTimeline() {
  try {
    var hdr = document.querySelector('.tl-header');
    if (!hdr) return false;
    var all = ['tl-tight', 'tl-small', 'tl-wrap', 'tl-stagger'];
    for (var i = 0; i < FIT_LADDER.length; i++) {
      all.forEach(function (c) { hdr.classList.remove(c); });
      FIT_LADDER[i].forEach(function (c) { hdr.classList.add(c); });
      if (!headerOverflows(hdr)) break;
    }
    var first = hdr.firstElementChild,
        track = first ? first.getBoundingClientRect().width : 999,
        compact = track < 60,
        table = document.querySelector('table.dash');
    if (table) table.classList.toggle('tl-compact', compact);
    // State cells: compact only the rows whose pills would wrap.
    var cells = Array.prototype.slice.call(
      document.querySelectorAll('td.c-state .state-pills'));
    cells.forEach(function (c) { c.classList.remove('sp-compact'); });
    var wraps = cells.filter(function (c) {
      var p = c.children;
      return p.length > 1 &&
             p[p.length - 1].offsetTop > p[0].offsetTop + 2;
    });
    wraps.forEach(function (c) { c.classList.add('sp-compact'); });
    var changed = compact !== compactMarkers;
    compactMarkers = compact;
    return changed;
  } catch (e) {
    return false;
  }
}
var fitPending = false;
window.addEventListener('resize', function () {
  if (fitPending) return;
  fitPending = true;
  requestAnimationFrame(function () {
    fitPending = false;
    if (fitTimeline() && lastGood) repaint(lastGood);
  });
});

function repaint(data) {
  /* NOT-ARRIVED ROWS ARE HIDDEN BY DEFAULT (Julian, 2026-08-21), and the box
     REVEALS them rather than hiding them — so an unticked control, which is
     what an operator gets on load, is the quiet view of the room as it
     actually is. Before this the default was every seat in the session, and a
     lab session of 24 opened as 24 grey rows with nobody in any of them.

     THE PREDICATE IS `entry_only`, WHICH IS THE ONE THE SERVER ALREADY
     COMPUTES (_participant_row) FROM `participant.visited` — the same value
     the `arrived` field and the row-dimming class come from. It is NOT
     re-derived as `!r.arrived` here, which would be a second implementation of
     "has this participant arrived" living in the client, free to drift from
     the server's the day either changes (CLAUDE.md's inverted
     collapsed-distinction rule). It also carries a guard `!r.arrived` does
     not: a TERMINAL row is never entry_only, so a screen-out or a declined
     consent can never be hidden by this control even though nobody "arrived". */
  var showNotArrived = document.getElementById('show-not-arrived').checked;
  var rows = data.rows.filter(function (r) {
    return showNotArrived || !r.entry_only;
  });
  /* THE HIDDEN COUNT IS A SUBTRACTION, not a second count of the same thing:
     whatever the filter above removed is what is hidden, by construction, so
     the number under the header can never disagree with the table. */
  var hidden = data.rows.length - rows.length;
  /* RE-APPLY THE CHOSEN SORT AFTER EVERY REFRESH (2026-08-25). `rows` is a
     fresh array from .filter above, so sorting it in place is safe. The default
     sortKey is 'state' (state-grouped: active, done, dq/red, not-arrived), so
     the very first paint is already sorted and its indicator set; if the
     operator clears the sort back to the server order there is no such key and
     `rows` is left as-is. The indicators are refreshed here too so the ▲/▼ stays
     on the active column across polls — including on first paint. */
  if (sortKey) rows.sort(cmpRows);
  updateSortIndicators();
  var html = rows.map(function (r) { return renderRow(r, data); }).join('');
  /* AN EMPTY TABLE MUST SAY WHY. Before the first arrival every row is
     entry_only, so the default view is legitimately empty — and "No rows to
     show." on a session of 24 reads as a broken dashboard or an empty
     session. Neither is true, and an operator who believes either does the
     wrong thing. */
  document.getElementById('rows').innerHTML = html || (hidden
    ? '<tr><td colspan="6">Nobody has arrived yet — <b>' + hidden +
      '</b> not-arrived row' + (hidden === 1 ? '' : 's') + ' hidden. ' +
      'Tick <b>show not-arrived rows</b> above to see them.</td></tr>'
    : '<tr><td colspan="6">No rows to show.</td></tr>');
  document.getElementById('ov-strip').innerHTML =
    treatmentsHTML(data) + endingsHTML(data) + earningsHTML(data) +
    timeHTML(data);
  document.getElementById('ov-alert').innerHTML = alertHTML(data);
  paintStallLegend(data);
  /* Column widths follow the content (auto table layout), so the fit is
     re-judged after every paint. If the marker format had to flip, paint once
     more so every row uses it — at most once, the flag is now settled. */
  if (fitTimeline() && !data._refit) {
    data._refit = true;
    repaint(data);
    return;
  }
  var n = data.rows.length,
      /* ARRIVAL COUNT (Julian, 2026-08-13): how full the room is, at a
         glance. 👤 (bust-in-silhouette) rather than a person emoji: it
         renders as a solid neutral glyph with no face and no skin tone, so
         it stays legible at header size — with the standing caveat that
         emoji rendering depends on the operator machine's fonts. */
      arrived = data.rows.filter(function (r) { return r.arrived; }).length,
      /* Counted in the header too, not only per row: an unplaced app is a
         DASHBOARD defect, and it must be visible even when the affected row
         has scrolled out of sight. Same for a row whose flags and exit code
         name different endings. */
      unmapped = data.rows.filter(function (r) {
        return r.step === 'unmapped'; }).length,
      mismatched = data.rows.filter(function (r) {
        return r.ending_mismatch; }).length;
  /* THE HEADER CARRIES ONE COUNT, AND IT IS A RATIO (Julian, 2026-08-19).
     `finished`, `ended early`, `in progress` and `stalled` all moved into the
     Participants pill, because every one of them was a SUBSET of a count it sat
     beside — arrived ⊇ in progress ⊇ stalled — and a comma-separated list at one
     weight is the visual grammar of SIBLINGS. A ratio explains its own
     relationship; the pill explains the split. Do not reintroduce a bare
     "N participants" alongside the Y either (Julian, 2026-08-17): the arrival
     segment is the one place the total lives. */
  /* THE RATIO IS ALWAYS OF THE WHOLE SESSION — `n` is data.rows.length, the
     UNFILTERED total, so hiding rows can never make the room look smaller than
     it is. What the view is doing is then said out loud beside it: an operator
     must never have to infer that rows are missing from a table that simply
     has fewer lines in it than the session has seats. */
  document.getElementById('counts').innerHTML =
    '👤 <b>' + arrived + '</b> of <b>' + n + '</b> arrived' +
    (hidden ? ' · <span class="count-hidden">👁️‍🗨️ <b>' +
       hidden + '</b> not arrived, hidden</span>' : '') +
    (unmapped ? ' · ⁉️ ' + unmapped + ' in an app not on the timeline' : '') +
    (mismatched ? ' · ⁉️ ' + mismatched +
       ' with a flag/exit-code mismatch' : '');
  /* Sync the freshly-rendered live pills to the exact current second, so a
     repaint (a poll, or the not-arrived toggle) never briefly shows the server
     base before the next 1s uiTick catches up. */
  tickLivePills();
}

/* THE STATUS / STALE-DATA BANNER. Rebuilt from the three globals above on every
   success, every failure, AND every 1s UI tick while failing — so the age keeps
   climbing on its own even though no new data is arriving. `lastErr` is kept
   only for the tooltip; the visible line is the operator-facing summary. */
var lastErr = '';
function paintStatus() {
  var st = document.getElementById('status');
  if (!st) return;
  if (!failing) {
    st.textContent = lastGoodWall ? 'updated ' + lastGoodWall : 'connecting…';
    st.className = 'dash-status';
    st.removeAttribute('title');
    return;
  }
  st.className = 'dash-status err';
  st.title = lastErr ? 'refresh error: ' + lastErr : '';
  if (lastGoodAtMs == null) {
    /* Never got a single good load — there is no "last good data" to age. */
    st.textContent = '⚠ not connecting — no data yet';
    return;
  }
  var age = Math.floor((Date.now() - lastGoodAtMs) / 1000);
  /* WHEN it is from AND how long ago, the age ticking up second by second. */
  st.textContent = '⚠ refresh failing — last good data ' + lastGoodWall +
    ' (' + fmtAge(age) + ' ago)';
}

/* Advance every LIVE timer pill (intro while in intro, total while active) from
   its server base by the seconds elapsed on the client since the last good
   load. Runs every second, so the pills move smoothly between the 2s polls and
   KEEP moving while a poll is failing — the same last-good clock the banner
   ages from. */
function tickLivePills() {
  if (lastGoodAtMs == null) return;
  var delta = Math.floor((Date.now() - lastGoodAtMs) / 1000);
  var els = document.querySelectorAll('.pill[data-live]');
  for (var i = 0; i < els.length; i++) {
    var base = parseInt(els[i].getAttribute('data-live'), 10);
    if (isNaN(base)) continue;
    var v = els[i].querySelector('em') || els[i];
    v.textContent = fmtSecs(base + delta);
  }
}

function tick() {
  if (inFlight) return;              // 2s is a floor, not a promise
  inFlight = true;
  fetch(DATA_URL, {credentials: 'same-origin'})
    .then(function (resp) { return resp.json(); })
    .then(function (data) {
      if (!data.ok) throw new Error(data.error || 'server error');
      lastGood = data;
      lastGoodAtMs = Date.now();
      lastGoodWall = new Date().toLocaleTimeString();
      failing = false;
      repaint(data);
      paintStatus();
    })
    .catch(function (err) {
      failing = true;
      lastErr = err.message;
      /* Do NOT repaint — the last good table stays on screen. paintStatus()
         switches the banner to the stale-data message, and uiTick() keeps its
         age counting up from here. */
      paintStatus();
    })
    .then(function () { inFlight = false; });
}

/* THE 1-SECOND UI TICK, separate from the data poll. It never touches the
   network: it advances the live timer pills and, while a refresh is failing,
   re-ages the stale-data banner. */
function uiTick() {
  tickLivePills();
  if (failing) paintStatus();
}
setInterval(uiTick, 1000);

document.getElementById('show-not-arrived').addEventListener('change', function () {
  if (lastGood) repaint(lastGood);
});

/* Arm click-to-sort on the header cells (the timeline column is not among
   them). The <thead> is static markup present at parse time, so this binds
   once and survives every repaint — repaint only rewrites <tbody>. */
makeSortable();

/* ============================ QUIZ-MISTAKES PANEL ==========================
   ON DEMAND, never on the poll (spec §3b): the Quiz header's ⓘ issues ONE
   fetch to /quiz_mistakes and opens the overlay. tick() never touches this
   endpoint, so the panel cannot slow the live table and the table cannot
   re-trigger the panel. Everything shown is computed SERVER-SIDE (the counts,
   the rates, the ordering); the client only formats it and ESCAPES every value
   with esc() before it reaches the DOM — the same discipline renderRow uses,
   because the templates here do not auto-escape (a reflected XSS happened once
   already, CLAUDE.md). Escape closes it. */
var QM_URL = DATA_URL.replace(/\\/data$/, '/quiz_mistakes');
var qmOverlay = document.getElementById('qm-overlay');
var qmLoading = false;

function qmOpen() {
  qmOverlay.classList.add('open');
  qmOverlay.setAttribute('aria-hidden', 'false');
}
function qmClose() {
  qmOverlay.classList.remove('open');
  qmOverlay.setAttribute('aria-hidden', 'true');
}
function qmShow(inner) {
  qmOverlay.innerHTML = '<div class="qm-panel">' + inner + '</div>';
  qmOpen();
}
function qmPct(num, den) { return den > 0 ? Math.round(num / den * 100) : 0; }

function qmOptsHTML(pass) {
  if (!pass || !pass.n) return '<div class="opt-none">No attempts.</div>';
  var wrong = pass.options.filter(function (o) { return !o.correct; });
  if (!wrong.length)
    return '<div class="opt-none">No first-attempt mistakes.</div>';
  return '<div class="opts">' + pass.options.map(function (o) {
    var cls = o.correct ? 'correct' : 'wrong';
    var mark = o.correct ? '✓' : '✗';
    var cnt = o.correct ? (o.count + ' correct') : (o.count + ' chose');
    return '<div class="opt ' + cls + '"><div class="lbl">' +
      '<span class="mark">' + mark + '</span><span class="txt" title="' +
      esc(o.text) + '">' + esc(o.text) + '</span></div><span class="cnt">' +
      esc(cnt) + '</span><div class="track"><i style="width:' +
      qmPct(o.count, pass.n) + '%"></i></div></div>';
  }).join('') + '</div>';
}

function qmPassHTML(pass, kind, emptyMsg) {
  var name = kind === 'reread' ? 'Re-read pass' : 'First pass';
  var head = '<div class="phdr"><span class="name">' + name + '</span>';
  if (!pass || !pass.n) {
    return '<div class="pass ' + kind + '">' + head + '</div>' +
      '<div class="opt-none">' + esc(emptyMsg) + '</div></div>';
  }
  var pct = qmPct(pass.n_correct, pass.n);
  head += '<span class="n">n = ' + pass.n + '</span></div>';
  var rate = '<div class="rate' + (pct < 50 ? ' bad' : '') +
    '"><div class="bar"><i style="width:' + pct + '%"></i></div>' +
    '<div class="txt">' + pass.n_correct + ' of ' + pass.n + ' correct · ' +
    pct + '%</div></div>';
  return '<div class="pass ' + kind + '">' + head + rate +
    qmOptsHTML(pass) + '</div>';
}

function qmItemsHTML(data) {
  var rrEmpty = data.passes.reread.empty;
  return data.items.map(function (it) {
    var qno = it.qno != null ? ('Q' + it.qno) : it.field;
    var badge = it.missed
      ? '<span class="badge-missed">most missed</span>' : '';
    var drift = it.drifted
      ? '<span class="badge-missed" title="this field is no longer in the ' +
        'quiz">no longer in the quiz</span>' : '';
    var rr = rrEmpty ? qmPassHTML(null, 'reread', 'no re-read attempts')
                     : qmPassHTML(it.reread, 'reread', 'no re-read attempts');
    return '<div class="item-card' + (it.missed ? ' missed' : '') +
      '"><div class="prompt"><span class="qno">' + esc(qno) +
      '</span><span class="qtext">' + esc(it.prompt) + '</span>' + badge +
      drift + '</div><div class="passes">' +
      qmPassHTML(it.first, 'first', 'no attempts') + rr + '</div></div>';
  }).join('');
}

function qmMark(marks, field) {
  var m = marks && marks[field];
  if (!m || m.chosen_text == null) return '<span class="mk blank">·</span>';
  if (m.correct) return '<span class="mk ok">✓</span>';
  return '<span class="mk no" title="chose: ' + esc(m.chosen_text) +
    '">✗</span>';
}

function qmRowCells(data, marks) {
  return data.items.map(function (it) {
    return '<td class="cell">' + qmMark(marks, it.field) + '</td>';
  }).join('');
}

function qmLaterHTML(data, later, rowId) {
  var lines = later.map(function (l) {
    var name = l.pass === 'reread' ? 'Re-read pass' : 'First pass';
    var chips = data.items.map(function (it) {
      var m = l.items[it.field];
      if (!m || m.chosen_text == null) return '';
      var qno = it.qno != null ? ('Q' + it.qno) : it.field;
      return '<span class="chip ' + (m.correct ? 'ok' : 'no') + '" title="' +
        esc(it.prompt) + ' — ' + esc(m.chosen_text) + '">' + esc(qno) + ' ' +
        (m.correct ? '✓' : '✗') + ' ' + esc(m.chosen_text) + '</span>';
    }).join('');
    return '<div class="later-line"><span class="an">' + esc(name) +
      ' · attempt ' + l.n + ':</span>' + chips + '</div>';
  }).join('');
  return '<tr class="later-row hidden" data-later="' + rowId +
    '"><td colspan="' + (data.items.length + 3) + '"><div class="later-wrap">' +
    lines + '</div></td></tr>';
}

function qmParticipantsHTML(data) {
  var colspan = data.items.length + 3;
  var rows = data.participants.map(function (p, idx) {
    var who = esc(p.label || p.code);
    if (p.unreadable) {
      return '<tr class="qm-unreadable"><td class="name">' + who +
        '</td><td colspan="' + (colspan - 1) + '">unreadable log — left out ' +
        'of the counts above</td></tr>';
    }
    var rowId = 'r' + idx;
    var html;
    if (p.first_excluded) {
      html = '<tr class="forced-row"><td class="name">' + who +
        '</td><td class="pass-tag">first</td>' + data.items.map(function () {
          return '<td class="cell"><span class="mk blank">·</span></td>';
        }).join('') + '<td><span class="forced-tag">force-advanced — no ' +
        'answer</span></td></tr>';
    } else {
      var expander = p.later.length
        ? '<button class="expander" type="button" data-toggle="' + rowId +
          '">▾ ' + p.later.length + ' more</button>' : '';
      html = '<tr><td class="name">' + who +
        '</td><td class="pass-tag">first</td>' + qmRowCells(data, p.first) +
        '<td>' + expander + '</td></tr>';
    }
    if (p.reread) {
      html += '<tr><td class="name">' + who +
        '</td><td class="pass-tag reread">re-read</td>' +
        qmRowCells(data, p.reread) + '<td></td></tr>';
    }
    if (p.later.length) html += qmLaterHTML(data, p.later, rowId);
    return html;
  }).join('');
  var heads = data.items.map(function (it) {
    var qno = it.qno != null ? ('Q' + it.qno) : it.field;
    return '<th class="qh" title="' + esc(it.prompt) + '">' + esc(qno) +
      '</th>';
  }).join('');
  return '<div class="pp-scroll"><table class="pp"><thead><tr>' +
    '<th>Participant</th><th>Pass</th>' + heads +
    '<th></th></tr></thead><tbody>' + rows + '</tbody></table></div>';
}

function qmExcludedHTML(data) {
  var f = data.passes.first, r = data.passes.reread;
  if (!f.n_excluded && !r.n_excluded) return '';
  var names = f.excluded_labels.concat(r.excluded_labels).map(function (n) {
    return esc(n);
  }).join(', ');
  return '<div class="qm-excluded"><span>🚫</span><div><b>' + f.n_excluded +
    ' blank submission' + (f.n_excluded === 1 ? '' : 's') + ' excluded</b> ' +
    'from the first pass (' + r.n_excluded + ' from the re-read pass). A ' +
    'blank submission is what oTree posts when an experimenter uses ' +
    '<em>advance slowest participants</em> — every answer empty — not a ' +
    "participant's answers." + (names ? (' Here that was ' + names + '.') : '') +
    '</div></div>';
}

function qmRender(data) {
  if (!data.available) {
    return '<div class="qm-body"><div class="qm-msg">No quiz-mistake data ' +
      'available for this session' +
      (data.reason ? (' (' + esc(data.reason) + ')') : '') + '.</div></div>';
  }
  var p = data.passes;
  var pop = 'Headline is the <b>first attempt only</b> (later attempts are ' +
    'contaminated by guessing — kept underneath). First pass: <b>' +
    p.first.n_valid + ' valid attempt' + (p.first.n_valid === 1 ? '' : 's') +
    '</b> · Re-read pass: <b>' + (p.reread.empty ? '0' : p.reread.n_valid) +
    '</b>.';
  var asof = new Date(data.generated * 1000).toLocaleTimeString();
  var head = '<div class="qm-head"><div><h2>Comprehension quiz — what people ' +
    'got wrong</h2><div class="pop">' + pop + '</div></div>' +
    '<div class="spacer"></div><div style="text-align:right;display:flex;' +
    'flex-direction:column;gap:6px;align-items:flex-end"><span class="qm-asof">' +
    'data as of ' + esc(asof) + '</span><button class="qm-btn" type="button" ' +
    'id="qm-refresh">↻ Refresh</button></div><button class="qm-close" ' +
    'type="button" title="Close" id="qm-close">×</button></div>';
  var legend = '<div class="qm-legend"><span><span class="mk ok">✓</span> ' +
    'correct on first attempt</span><span><span class="mk no">✗</span> wrong ' +
    '(hover for the chosen option)</span><span><span class="forced-tag">' +
    'force-advanced</span> blank, excluded</span><span>▾ expand a row for ' +
    'later attempts</span></div>';
  var body = '<div class="qm-body">' + qmExcludedHTML(data) +
    '<div class="qm-section-label">By item · first attempt · worst first' +
    '</div>' + qmItemsHTML(data) + '<div class="qm-section-label" ' +
    'style="margin-top:22px">By participant · first-attempt marks</div>' +
    legend + qmParticipantsHTML(data) + '</div>';
  return head + body;
}

function qmLoad() {
  if (qmLoading) return;
  qmLoading = true;
  qmShow('<div class="qm-body"><div class="qm-msg">Loading…</div></div>');
  fetch(QM_URL, {credentials: 'same-origin'})
    .then(function (resp) { return resp.json(); })
    .then(function (data) {
      if (!data.ok) throw new Error(data.error || 'server error');
      qmShow(qmRender(data));
    })
    .catch(function (err) {
      qmShow('<div class="qm-body"><div class="qm-err">Couldn’t build the ' +
        'quiz breakdown (' + esc(err.message) + ') — the table is ' +
        'unaffected.</div><div class="qm-msg"><button class="qm-btn" ' +
        'type="button" id="qm-refresh">↻ Try again</button> ' +
        '<button class="qm-btn" type="button" id="qm-close">Close</button>' +
        '</div></div>');
    })
    .then(function () { qmLoading = false; });
}

/* One delegated listener: close, refresh, expand a row, or click the scrim. */
qmOverlay.addEventListener('click', function (ev) {
  var t = ev.target;
  if (t.closest('#qm-close')) { qmClose(); return; }
  if (t.closest('#qm-refresh')) { qmLoad(); return; }
  var exp = t.closest('.expander');
  if (exp) {
    var lr = qmOverlay.querySelector(
      '.later-row[data-later="' + exp.getAttribute('data-toggle') + '"]');
    if (lr) {
      var hidden = lr.classList.toggle('hidden');
      exp.textContent = (hidden ? '▾ ' : '▴ ') +
        exp.textContent.replace(/^[▾▴]\\s*/, '');
    }
    return;
  }
  if (t === qmOverlay) qmClose();      // click outside the panel closes
});
document.addEventListener('keydown', function (ev) {
  if (ev.key === 'Escape' && qmOverlay.classList.contains('open')) qmClose();
});
var qmInfo = document.getElementById('quiz-mistakes-info');
if (qmInfo) {
  qmInfo.addEventListener('click', qmLoad);
  qmInfo.addEventListener('keydown', function (ev) {
    if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); qmLoad(); }
  });
}

tick();
setInterval(tick, POLL_MS);
</script>
<script>__DOWNLOAD_JS__</script>
</body></html>"""
             # The column headers are static; the FOUR DERIVATIONS OF THE STEP
             # LIST (__STEP_HEADER__ inside them, __STEP_COUNT__, __TL_INSET__,
             # __STEPS_JSON__) are resolved PER SESSION by
             # page_template_for_steps, from that session's timeline.
             .replace('__COLGROUP__', _COLGROUP_HTML))
