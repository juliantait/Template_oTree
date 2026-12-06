"""THE ONE SETTINGS BLOCK for AI-use / bot detection (ported from the Experts
study, 2026-12-06; iteration 1).

``DETECTION_DEFAULTS`` lists every module of this folder once: what it records,
whether it can enforce (remove a participant) or only records, and its
session-config keys with their defaults. settings.py spreads ``flat_defaults()``
into SESSION_CONFIG_DEFAULTS, so ``common.cfg`` falls back to these values for a
session frozen before a key existed. A session config overrides ONLY the keys
it changes (start from a PRESET below, then add the differences).

OFF BY DEFAULT, EVERY MODULE. With the defaults a study behaves exactly as it
did before this folder existed: no script, no note, no live message handled, no
participant field written, no page shown. (The one structural trace is the
outro.Player column `ai_self_report`, which oTree cannot vary per session: it
exists and stays blank.)

NOT HERE, ON PURPOSE: the template's own bot detection (welcome decoy, DOT-BI,
results honeypot; exit codes -5 / -6) predates this folder and stays in
core/common.py + core/dot_bi.py with its own switches (`bot_detection`,
`bot_detection_armed`). See aidetection/README.md, "What this folder does not hold".

This file has no oTree imports, so settings.py can import it at load time.
"""

DETECTION_DEFAULTS = {
    'ai_agent_marker': {
        'module': 'aidetection/agentmarker.py + _static/aidetection/agentwatch.js',
        'records': ('agent DOM markers (ChatGPT agent overlay / favicon badge / sidebar, '
                    'Claude SVG icon link): agent_marker_count, agent_marker_log, '
                    'agent_marker_disqualified'),
        # 'warn' / 'exclude': the max-th distinct showing removes the
        # participant (outro.Ended, exit -9 agent_marker). Outro pages are
        # record-only whatever the mode (the tab monitor's asymmetry).
        'can_enforce': True,
        'config': {
            # 'off' | 'record' (log only, no overlay) | 'warn' (overlay asking to
            # close the assistant; the ai_agent_marker_max_warnings-th distinct
            # showing removes) | 'exclude' (warn with a maximum of 1).
            'ai_agent_marker': 'off',
            'ai_agent_marker_max_warnings': 2,
            # PAGE SUBSET (see PAGE_SUBSET_KEYS): every monitored page except
            # the endings, where the participant must be able to reach Prolific.
            'ai_agent_marker_pages': {'except': ['Ended', 'NeutralReturn', 'Results']},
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
    'page_watch': {
        'module': 'aidetection/pagewatch.py + _static/aidetection/pagewatch.js',
        'records': "participant.page_watch: one snapshot per page load (window, focus, pointer, clicks, hand-back timing, injected DOM)",
        'can_enforce': False,
        'config': {
            'page_watch': False,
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
    if problems:
        raise ValueError('aidetection page subsets: ' + '; '.join(problems))
    return True


# Participant fields owned by this folder, in export order (settings.py splices
# this list into PARTICIPANT_FIELDS). NEVER INITIALISED at session creation: a
# study with the modules off leaves them blank in the export, exactly as before.
PARTICIPANT_FIELDS = [
    'agent_marker_count',         # AI-panel markers: distinct showings counted (warn / exclude) or seen (record)
    'agent_marker_log',           # [{event_id, phase, marker, ms, client_t, page_index, page, app, round, mode, ts, counted}]
    'agent_marker_disqualified',  # True once removed by the marker rule (exit -9 agent_marker)
    'page_watch',                 # {page-load key: latest snapshot} from pagewatch.js (page_watch on)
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
RECORD_ALL = preset(
    ai_agent_marker='record',
    page_watch=True,
)

# AGENT_TEST: a run of our own AI agents through the study. Records all, tells
# the assistant AI use is not allowed, asks the self-report, warns on a panel.
AGENT_TEST = preset(
    RECORD_ALL,
    ai_agent_marker='warn',
    ai_notice=True,
    ai_self_report=True,
)
