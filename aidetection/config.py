"""THE ONE SETTINGS BLOCK for AI-use / bot detection (ported from the Experts
study: iteration 1 2026-12-06, iteration 2 2026-12-07).

``DETECTION_DEFAULTS`` lists every module of this folder once: what it records,
whether it can enforce (remove a participant) or only records, and its
session-config keys with their defaults. settings.py spreads ``flat_defaults()``
into SESSION_CONFIG_DEFAULTS, so ``common.cfg`` falls back to these values for a
session frozen before a key existed. A session config overrides ONLY the keys
it changes (start from a PRESET below, then add the differences).

OFF BY DEFAULT, EVERY MODULE BUT ONE. The exception, deliberate (Julian,
2026-12-07; .claude/decisions/screening_and_integrity.md), is the attestation
buttons (`ai_attest_buttons`, default 'hidden'): the decision buttons still
read "Next" and do not move; only their accessible name carries "this is my
own answer". Do not "correct" it to 'off' to match the others. With the
defaults a study otherwise behaves exactly as it did before this folder
existed: no script, no note, no live socket on the `before` pages, no live
message handled, no participant field written, no page shown. (The structural
traces are two columns oTree cannot vary per session, which exist and stay
blank: outro.Player.ai_self_report and before.Player.ai_agree.)

THE LAB PROFILE IS THE OTHER SIDE (Julian, 2026-12-07: "in the lab everything
is record only"): settings.RECRUITMENT_PROFILES['lab'] spreads LAB_RECORD
(below), so a lab session runs every recorder, invisibly, and the trigger
engine's lab cap (triggers.py) enforces in code that nothing there can warn, remove or show anything. The
defaults above are what the PROLIFIC profile (and a bare config) gets.

NOT HERE, ON PURPOSE: the template's own bot detection (welcome decoy, DOT-BI,
results honeypot; exit codes -5 / -6) predates this folder and stays in
core/common.py + core/dot_bi.py with its own switches (`bot_detection`,
`bot_detection_armed`). This folder only adds switches AROUND two of them
(`welcome_decoy*`, `dotbi_retry`), through hook lines. See aidetection/README.md.

This file has no oTree imports, so settings.py can import it at load time.
"""

DETECTION_DEFAULTS = {
    'ai_agent_marker': {
        'module': 'aidetection/agentmarker.py (the ai_marker trigger; browser half: the screen recorder)',
        'records': ('agent DOM markers (ChatGPT agent overlay / favicon badge / sidebar, '
                    'Claude SVG icon link): agent_marker_count, agent_marker_log, '
                    'agent_marker_disqualified'),
        # 'warn' / 'exclude': the max-th distinct showing removes the
        # participant (outro.Ended, exit -9 agent_marker). Outro pages are
        # record-only whatever the mode (the tab monitor's asymmetry).
        'can_enforce': True,
        'config': {
            # 'off' | 'record' (log only, no overlay) | 'warn' (overlay asking to
            # close the assistant; NEVER removes, since 2026-12-07) | 'remove'
            # (warn, and the ai_agent_marker_max_warnings-th distinct showing
            # removes: what 'warn' did before 2026-12-07) | 'exclude' (kept as
            # an alias: remove with a maximum of 1).
            'ai_agent_marker': 'off',
            'ai_agent_marker_max_warnings': 2,
            # PAGE SUBSET (see PAGE_SUBSET_KEYS): every monitored page except
            # the endings, where the participant must be able to reach Prolific.
            'ai_agent_marker_pages': {'except': ['Ended', 'NeutralReturn', 'Results']},
            # PRE-AGREEMENT WATCH (iteration 2): True = the watcher also runs on
            # every `before` page (startpage, welcome, ConfirmProlificID,
            # TabMonitorAgree, DotBiGate) over their live socket, RECORD-ONLY
            # whatever ai_agent_marker says (log mode 'pre_agreement', never
            # counted, no overlay, nobody removed). Needs ai_agent_marker not
            # 'off'. False (default): the `before` pages carry no socket and
            # no watcher, exactly as before.
            'ai_agent_marker_pre_agreement': False,
        },
    },
    'ai_notice': {
        'module': 'aidetection/html/assets.html (hidden note) + aidetection/html/ai_notice_line.html',
        'records': 'nothing (it deters, it does not flag)',
        'can_enforce': False,
        'config': {
            # True: a visually hidden note addressed to AI assistants on every
            # page (in the DOM and the accessibility tree), plus one visible
            # statement on the tab-monitor agreement page.
            'ai_notice': False,
            # 'forbid' | 'allow'. 'allow' tells assistants they may complete the
            # study: a researcher-run AI test only. A TESTER SWITCH
            # (settings.TESTER_SWITCHES): the pre-launch check fails on it
            # unless ALLOW_AI_NOTICE_ALLOW=1 is set.
            'ai_notice_mode': 'forbid',
            'ai_notice_verify_url': '',     # an official page about AI use; '' = sentence left out
            'ai_notice_real_hosts': '',     # host(s) named as real, live studies; '' = left out
            # AI TICK (iteration 2, aidetection/aitick.py): True = the visible
            # line becomes a REQUIRED checkbox (before.Player.ai_agree) instead
            # of a plain statement, on the first page of
            # ai_notice_visible_pages the participant is shown, else on a page
            # of ai_notice_fallback_pages when no visible page will be shown
            # (e.g. tab_monitor off: no agreement page). 'forbid' mode only
            # ('allow' keeps the plain line). Only `before` pages that place
            # the tick can be named (aitick.TICK_PAGES; boot-checked).
            'ai_notice_tick': False,
            'ai_notice_visible_pages': ['TabMonitorAgree'],
            'ai_notice_fallback_pages': ['ConfirmProlificID'],
        },
    },
    'ai_self_report': {
        'module': 'aidetection/aiselfreport.py (page outro.AISelfReport before Results)',
        'records': 'outro.Player.ai_self_report (no / yes_helped / yes_did / prefer_not)',
        'can_enforce': False,    # a required answer; never affects payment
        'config': {
            'ai_self_report': False,
        },
    },
    'input_tracer': {
        'module': 'aidetection/inputtrace.py + _static/aidetection/inputtrace.js (iteration 4)',
        'records': ("participant.input_log: one compact event stream per page load (pointer "
                    "path, clicks, keystroke times, value changes, paste / copy, hand-back "
                    "timing; never key identities, values or clipboard contents); summary "
                    "columns input_paste_count, input_copy_count, input_value_no_pointer, "
                    "input_value_no_event, input_teleports, input_reentry_jumps, "
                    "input_click_no_approach, input_untrusted, input_fast_keys, input_suspect "
                    "(a draft rule, record-only); DERIVED from it: telemetry_welcome / "
                    "telemetry_quiz at those pages' POST (telemetry_behaviour_capture on), and "
                    "the page_watch / page_trace export columns, built AT EXPORT, never stored "
                    "during the study (page_watch / page_trace on)"),
        'can_enforce': False,     # record-only, online and in the lab
        'config': {
            # True = the tracer on EVERY page, `before` pages included (its
            # stream and the input_* summary columns). TRUE IN BOTH
            # RECRUITMENT PROFILES since 2026-12-07 (Julian: "input is tracked
            # from start to finish"); the default stays False like every
            # recorder. The three OLD keys stay as COMPAT ALIASES (frozen
            # sessions, prelaunch checks, the profiles): each switches the
            # tracer on AND asks for its old column, now derived:
            #   page_watch=True    every page; the page_watch export column
            #                      (built at export; window half from the
            #                      screen recorder)
            #   page_trace=True    every page; the page_trace export column
            #   telemetry_behaviour_capture=True (declared in settings.py, the
            #                      template's own key)  telemetry_welcome /
            #                      telemetry_quiz; ALONE (a session frozen
            #                      before input_tracer) only the welcome and
            #                      the quiz page, as it ran then
            # The live socket on the `before` pages comes with page_watch /
            # page_trace only (the lab; inputtrace.before_socket): with
            # input_tracer alone the stream rides the POST and the beacon.
            'input_tracer': False,
            'page_watch': False,
            'page_trace': False,
        },
    },
    'dotbi_retry': {
        'module': 'aidetection/dotbi_retry.py (hooks in before.DotBiGate)',
        'records': 'participant.bot_dotbi_variant, bot_dotbi_log [{t, variant, answer, ms, correct}]',
        # the gate itself enforces (bot_detection_armed, exit -5); this only
        # adds a second try with a fresh variant before it does
        'can_enforce': False,
        'config': {
            # False (default) = the template's one try, unchanged. True = a
            # wrong first answer re-shows the page with a FRESH variant
            # (dotbi_retry.MAX_TRIES = 2, the Experts value); passed = either
            # try right; a second wrong answer is what the gate acts on.
            'dotbi_retry': False,
        },
    },
    'welcome_decoy': {
        'module': 'aidetection/decoy.py (hooks in before.welcome)',
        'records': 'participant.honeypot_welcome_failed (unchanged)',
        'can_enforce': True,    # armed: a tick is the -5 bot return, as before
        'config': {
            # None (default) = follow bot_detection / bot_detection_armed,
            # i.e. exactly the template's decoy. True / False = set the decoy
            # on its own: e.g. welcome_decoy=True, welcome_decoy_armed=False
            # records the invisible decoy with DOT-BI off; or the decoy
            # recorded while DOT-BI stays armed. Prolific sessions only, like
            # the template's bot detection.
            'welcome_decoy': None,
            'welcome_decoy_armed': None,
        },
    },
    'tab_record_only': {
        'module': 'aidetection/triggers.py (the tab trigger at level record)',
        'records': 'participant.tab_observed_count, tab_observed_log; tab_monitor_flag observed',
        'can_enforce': False,
        'config': {
            # True = every ENFORCING tab-monitor page (intro, main) records
            # only: no overlay, no warning modal, nobody removed; focus losses
            # land in tab_observed_count / _log (not the task counter). For
            # runs of our own AI agents, whose side panel takes focus. A
            # PROLIFIC tester switch: a lab session is record-only anyway
            # (the lab cap in triggers.py) and never sets or needs this key.
            # Read by triggers.tab_level: tab_monitor on + this = 'record'.
            'tab_record_only': False,
        },
    },
    'screen_recorder': {
        'module': 'aidetection/screenrec.py + triggers.py + _static/aidetection/screenrec.js',
        'records': ("participant.screen_log: one compact event stream per page load (focus / "
                    "hidden tab, pointer exits with the edge, viewport, agent markers, foreign "
                    "nodes); reader columns screen_tab_count, screen_side_panel_count, "
                    "screen_right_exits, screen_viewport_shrinks, screen_side_panel"),
        # the recorder itself never enforces; the triggers on top of it do
        # (tab: exit -3, AI-panel marker: exit -9), each at its own level
        'can_enforce': False,
        'config': {
            # True in BOTH recruitment profiles. The tab monitor, the focus
            # trace and the AI-panel markers switch the recorder on by
            # themselves (screenrec.active), so False here only matters for a
            # study with all of them off.
            'screen_recorder': False,
            # THE TAB TRIGGER'S LEVEL (triggers.tab_level): None (default) =
            # follow the old keys (tab_monitor on = 'remove': warn, remove at
            # tab_monitor_max_violations; + tab_record_only = 'record'), so a
            # frozen session keeps its behaviour. Or 'off' / 'record' / 'warn'
            # (warn every time, NEVER remove) / 'remove'. The lab caps every
            # level at 'record'; the agreement page still needs tab_monitor on.
            'trigger_tab': None,
        },
    },
    'attest_buttons': {
        'module': 'aidetection/attest.py + the decision buttons\' templates',
        'records': 'nothing (an A/B arm: compare outcomes the other modules record)',
        'can_enforce': False,
        'config': {
            # 'hidden' | 'visible' | 'off'. THE ONE MODULE ON BY DEFAULT
            # (Julian, 2026-12-07, a deliberate exception to "every switch
            # OFF"): 'hidden' changes nothing a sighted participant sees (the
            # button still reads "Next"); the attestation sits only in the
            # button's accessible name (aria-label) and data-attest, where an
            # agent reading the DOM or the accessibility tree meets it.
            # 'visible' = the button text itself carries it; 'off' = plain.
            'ai_attest_buttons': 'hidden',
            'attest_pages': 'all',
        },
    },
}

# ---- PER-PAGE SUBSETS --------------------------------------------------------
# A `<module>_pages` key: 'all', a list of page CLASS names, {'except': [names]}
# (every page but these, so a page added later is covered by default), or
# 'none' / False. The module's own switch still decides whether it runs at all;
# the subset only narrows it. Names are checked against the real page
# sequences at boot (check_page_subsets, called from settings.py).
PAGE_SUBSET_KEYS = {
    'ai_agent_marker': 'ai_agent_marker_pages',
    'attest': 'attest_pages',
}
_ALL = ('all', True, None)
_NONE = ('none', False, '')


def page_in_subset(cfg, module, page_name):
    """True if the module's page subset includes this page class name.
    `cfg` is any mapping; a missing key reads as the default in
    DETECTION_DEFAULTS. Never raises (False on a malformed value)."""
    key = PAGE_SUBSET_KEYS[module]
    try:
        value = cfg.get(key, flat_defaults()[key])
    except Exception:
        value = flat_defaults()[key]
    try:
        if isinstance(value, str) and value.strip().lower() in ('all', 'none'):
            value = value.strip().lower()
        if isinstance(value, dict):
            return page_name not in tuple(value.get('except') or ())
        if value in _ALL:
            return True
        if value in _NONE:
            return False
        if isinstance(value, str):
            return page_name == value
        return page_name in tuple(value)
    except Exception:
        return False


def _page_sequence(app_root, app_name):
    """Page class names in one app's page_sequence, read with ast (no oTree
    import, so settings.py can call it at boot)."""
    import ast
    import os
    path = os.path.join(app_root, app_name, '__init__.py')
    with open(path, encoding='utf-8') as fh:
        tree = ast.parse(fh.read())
    names = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == 'page_sequence' for t in node.targets):
            if isinstance(node.value, (ast.List, ast.Tuple)):
                names += [e.id for e in node.value.elts if isinstance(e, ast.Name)]
    return names


def check_page_subsets(session_configs, app_root):
    """BOOT CHECK: every name in a `<module>_pages` value is a page class of
    that config's apps. Raises ValueError naming every unknown one, so a typo
    stops the server instead of silently watching no page."""
    problems = []
    cache = {}
    defaults = flat_defaults()
    for cfg in session_configs:
        pages = set()
        for app in cfg.get('app_sequence', []):
            if app not in cache:
                cache[app] = _page_sequence(app_root, app)
            pages.update(cache[app])
        for key in PAGE_SUBSET_KEYS.values():
            value = cfg.get(key, defaults[key])
            if isinstance(value, dict):
                if set(value) != {'except'}:
                    problems.append(f"{cfg.get('name')}: {key} dict form is {{'except': [names]}}, got {sorted(value)}")
                    continue
                value = list(value['except'] or [])
                if not value:
                    continue
            elif isinstance(value, str) and value.strip().lower() in ('all', 'none'):
                continue
            elif value in _ALL or value in _NONE:
                continue
            names = [value] if isinstance(value, str) else list(value)
            unknown = sorted(n for n in names if n not in pages)
            if unknown:
                problems.append(f"{cfg.get('name')}: {key} names no page of this config: {unknown}")
    problems += _tick_page_problems(session_configs, defaults)
    if problems:
        raise ValueError('aidetection page subsets: ' + '; '.join(problems))
    return True


# The `before` pages that place the AI tick (aidetection/html/ai_notice_line.html
# included in their template, the field in their get_form_fields). Mirrored in
# aitick.TICK_PAGES; kept here so this file stays import-free for settings.py.
TICK_PAGES = ('TabMonitorAgree', 'ConfirmProlificID')


def _tick_page_problems(session_configs, defaults):
    out = []
    for cfg in session_configs:
        for key in ('ai_notice_visible_pages', 'ai_notice_fallback_pages'):
            value = cfg.get(key, defaults[key])
            names = [value] if isinstance(value, str) else list(value or [])
            bad = sorted(n for n in names if n not in TICK_PAGES)
            if bad:
                out.append(f"{cfg.get('name')}: {key} may only name {list(TICK_PAGES)} "
                           f"(the pages that place the tick), got {bad}")
    return out


# Participant fields owned by this folder, in export order (settings.py splices
# this list into PARTICIPANT_FIELDS). NEVER INITIALISED at session creation: a
# study with the modules off leaves them blank in the export, exactly as before.
PARTICIPANT_FIELDS = [
    'agent_marker_count',         # AI-panel markers: distinct showings counted (warn / exclude) or seen (record)
    'agent_marker_log',           # [{event_id, phase, marker, ms, client_t, page_index, page, app, round, mode, ts, counted}]
    'agent_marker_disqualified',  # True once removed by the marker rule (exit -9 agent_marker)
    'page_watch',                 # {page-load key: snapshot}: since 2026-12-07 NOT stored, BUILT AT EXPORT from input_log + screen_log (page_watch on); declared for the export column and the copies sessions run on iteration 4 stored
    # iteration 2
    'page_trace',                 # {page-load key: per-field trace}: BUILT AT EXPORT like page_watch (page_trace on)
    'ai_notice_shown',            # True once a page rendered the AI notice (ai_notice on)
    'bot_dotbi_variant',          # DOT-BI: the opaque variant id of the last graded try (dotbi_retry on)
    'bot_dotbi_log',              # DOT-BI: [{t, variant, answer, ms, correct}] one per graded try (dotbi_retry on)
    'tab_observed_count',         # tab_record_only: focus losses recorded on enforcing pages (never removes)
    'tab_observed_log',           # tab_record_only: [{page, app, round, page_index, ts}] behind the count
    # iteration 3: the screen recorder (screenrec.py)
    'screen_log',                 # {page-load key: {page, app, round, pi, load, rx, sq, ev: [[t, kind, ...]]}}
    'screen_tab_count',           # departures past the threshold with the tab HIDDEN, every page, armed or not
    'screen_side_panel_count',    # departures past the threshold with the tab VISIBLE (side-panel trigger, record-only)
    'screen_right_exits',         # pointer exits by the right edge
    'screen_viewport_shrinks',    # page width dropped >= 200 px with the outer window unchanged
    'screen_side_panel',          # '' | 'suspect' (a shrink + a visible-tab focus loss or right exit on one load)
    # iteration 4: the input tracer (inputtrace.py)
    'input_log',                  # {page-load key: {page, app, round, pi, load, rx, sq, ev: [[t, kind, ...]]}}
    # iteration 4b: the input tracer's summary columns (inputtrace.input_columns, record-only)
    'input_paste_count',          # paste events, every page
    'input_copy_count',           # copy events, every page
    'input_value_no_pointer',     # value changes (input / change event) with no pointer or key within 300 ms
    'input_value_no_event',       # values that changed with no event at all (set by a script)
    'input_teleports',            # pointer jumps > 300 px with no path between
    'input_reentry_jumps',        # the same jump right after the pointer left / the window lost focus
    'input_click_no_approach',    # presses with no approach path
    'input_untrusted',            # untrusted clicks (not relayed from a key) and untrusted submits
    'input_fast_keys',            # trusted keydown gaps under 15 ms
    'input_suspect',              # '' | 'suspect': DRAFT rule, >= 2 of 5 signs on one page load
]


def flat_defaults():
    """Every module's session-config keys with their defaults, as one flat dict
    for SESSION_CONFIG_DEFAULTS. Refuses a key declared by two modules."""
    out = {}
    for name, mod in DETECTION_DEFAULTS.items():
        for key, value in mod['config'].items():
            if key in out:
                raise ValueError(f'detection config key {key!r} declared twice (module {name!r})')
            if isinstance(value, list):
                value = list(value)
            elif isinstance(value, dict):
                value = {k: (list(v) if isinstance(v, list) else v) for k, v in value.items()}
            out[key] = value
    return out


def preset(*bases, **overrides):
    """A session config's detection overrides: the presets named, then the keys
    given. Every key must be a detection key, so a typo fails at boot."""
    known = flat_defaults()
    out = {}
    for base in bases:
        out.update(base)
    out.update(overrides)
    unknown = sorted(set(out) - set(known))
    if unknown:
        raise KeyError(f'not a detection config key: {unknown}')
    return out


# ---- PRESETS ---------------------------------------------------------------
# Spread one into a session config, then add the differences:
#     dict(name='prolific_ai_test', ..., **aidetection_config.AGENT_TEST)
#
# RECORD_ALL: every recorder on, nobody removed, nothing an agent can read.
# (page_watch / page_trace also open the `before` pages' live socket for the
# tracer: inputtrace.before_socket.)
RECORD_ALL = preset(
    ai_agent_marker='record',
    ai_agent_marker_pre_agreement=True,
    input_tracer=True,
    page_watch=True,
    page_trace=True,
)

# AGENT_TEST: a run of our own AI agents through the study. Records all, tells
# the assistant AI use is not allowed, asks the self-report, warns on a panel.
AGENT_TEST = preset(
    RECORD_ALL,
    ai_agent_marker='warn',
    ai_notice=True,
    ai_notice_tick=True,
    ai_self_report=True,
)

# LAB_RECORD: THE LAB PROFILE'S DETECTION KEYS (settings.RECRUITMENT_PROFILES
# ['lab'], Julian 2026-12-07: "in the lab everything is record only"). Every
# recorder on, everything a participant could SEE off: the marker watch in
# 'record' (pre-agreement too), page watch, page trace; the hidden AI note
# (visually hidden, in the DOM and accessibility tree only) and the hidden
# attestation (buttons still read "Next"). Explicitly OFF: the tick (a
# visible checkbox; Prolific-only, triggers.tick_allowed), the self-report
# (a visible page) and the DOT-BI retry (bot_detection is off in the lab
# anyway). Written out in full so the admin shows every value a lab session
# ran with. The lab cap (triggers.py) enforces the same in code for a
# misconfigured lab session (every level reads as 'record', the tick never
# renders).
LAB_RECORD = preset(
    RECORD_ALL,
    ai_notice=True,
    ai_notice_tick=False,
    ai_self_report=False,
    dotbi_retry=False,
    ai_attest_buttons='hidden',
)
