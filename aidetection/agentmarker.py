"""AI-PANEL MARKERS: agent DOM markers, recorded, warned and (at a threshold)
removed. Ported from the Experts study (agentmarker.py, Julian 2026-12-03) on
2026-12-06. SINCE 2026-12-07 THE `ai_marker` TRIGGER OF THE SCREEN RECORDER:
the browser half is the recorder's `ai` section (_static/aidetection/
screenrec.js; agentwatch.js is gone), the events arrive in its stream
(M+ / M- / MS / MC / MK / MR, aidetection/screenrec.py) and the trigger
engine (aidetection/triggers.py) hands them to `apply` below. The rules here
are unchanged but for the levels (Julian, 7 Dec).

WHAT IS DETECTED (in the browser)
---------------------------------
Only these specific markers, never a bare unnamed body-level div, never the
side-panel width, click holds or timing:

  codex_overlay   div#codex-agent-overlay-root              ChatGPT agent / Work mode
  codex_favicon   link[data-codex-favicon-badge]            ChatGPT agent / Work mode
  codex_sidebar   div#codex-browser-sidebar-comments-root   ChatGPT app browser
  claude_icon     link[rel~=icon] whose href is an SVG data URI without "codex"
                  (Claude in Chrome)

Evidence (Experts AI_in_Research report 2026-12-01): Claude marker 19/19
Claude runs, codex overlay + favicon 8/8 GPT-in-Chrome, sidebar 1/2 computer
use; the one human run silent on all of them. Grammarly / other extension
nodes match none of these selectors, so they are whitelisted by construction.

LEVELS (session config `ai_agent_marker`, read through common.cfg; the
trigger levels of triggers.py, decision 1 of 7 Dec)
------------------------------------------------------------------
  'off'      not evaluated (the default, and what a session frozen before
             the key reads); the recorder still records the markers in the
             stream
  'record'   logged and counted; no overlay, nobody removed
  'warn'     a fixed overlay (BlockOv) asks the participant to close the
             assistant; each distinct showing is one warning. NEVER REMOVES
             (changed 2026-12-07: 'warn' used to remove at the max)
  'remove'   warn, and the `ai_agent_marker_max_warnings`-th (default 2)
             distinct showing removes (what 'warn' did before 2026-12-07)
  'exclude'  kept as an alias: 'remove' with a maximum of 1 (the first
             showing removes)

WHERE IT RUNS: the MONITORED pages only (participant_tab_monitor bases: intro,
main, outro), so from the page after the tab-monitor agreement on. Those pages
already have a live socket (core/livechannel.py dispatches 'agent_marker'
here). The OUTRO is RECORD-ONLY whatever the mode, like the tab monitor there:
the task is over, removing a completer costs a real participant for nothing.
The endings (Ended, NeutralReturn, Results) are out of the default page subset
(`ai_agent_marker_pages`): the participant must be able to reach Prolific.

THE SERVER DECIDES; THE BROWSER ONLY REPORTS
--------------------------------------------
  stream events (triggers.py turns each into the dict `apply` takes):
  {type: 'agent_marker', event_id, marker, phase, ms, t, page_index}
  (the same dict is also the OLD live message type 'agent_marker', still
  handled for one release: a page left open on the cached agentwatch.js)
  * dedup on (event_id, phase): a resend counts once;
  * a stale tab's message (another page index, livechannel.is_stale) is logged
    in participant_extra['agent_marker_stale'] and ignored;
  * a 'shown' counts unless a counted showing is still OPEN on the same page
    index (a reload while the panel stays open is the same showing);
  * 'stuck' (still there after the participant pressed "Reload page", offered
    after 60 s): logged, closes the showing, and that PAGE runs record-only;
    the next page warns again (Julian, 2026-12-03);
  * at the maximum: agent_marker_disqualified True, exit code -9
    (EXIT_CODES['agent_marker']); the browser reloads and every later page
    request lands on outro.Ended (common.removed_from_study, outro.dq_cause).
No JavaScript: nothing is detected and nothing happens.

BEFORE THE AGREEMENT (the `before` pages: startpage, welcome,
ConfirmProlificID, TabMonitorAgree, DotBiGate): the trigger is UNARMED there
and so evaluated at 'record' whatever the level (decision 3 of 7 Dec: unarmed
triggers still fill their verdict columns): logged with mode
'pre_agreement', counted False, no overlay, never removes. Since the screen
recorder runs on every `before` page this happens whenever the level is not
'off'; `ai_agent_marker_pre_agreement` now only decides whether those pages
open a live socket for it (hooks.before_live_on) or the events ride the
page's POST. Julian 2026-12-03: "it should not be active before they actually
agree to it, but it should monitor right from the beginning". The screen-out
page (an ending) has no recorder.

STORED (participant fields, vars blob: no DB reset; never initialised, so a
study with the module off leaves them blank)
  agent_marker_count, agent_marker_log (capped), agent_marker_disqualified.

NEVER RAISES into a page: every entry point is wrapped.
"""

import time

from core import livechannel

MSG_TYPE = 'agent_marker'
MODES = ('off', 'record', 'warn', 'remove', 'exclude')
ENFORCING = ('remove', 'exclude')   # the levels that can remove
# Only 'shown' can ever count. appear / disappear: one marker came / went (the
# fine trace); reload: "Reload page" pressed.
PHASES = ('shown', 'cleared', 'stuck', 'reload', 'appear', 'disappear')
MARKERS = ('codex_overlay', 'codex_favicon', 'codex_sidebar', 'claude_icon')

EXIT_KEY = 'agent_marker'          # settings.EXIT_CODES key (-9)
DQ_CAUSE = 'agent_marker'          # outro.dq_cause value

COUNT_FIELD = 'agent_marker_count'
LOG_FIELD = 'agent_marker_log'
DQ_FIELD = 'agent_marker_disqualified'
STALE_KEY = 'agent_marker_stale'   # in participant_extra (common.extra_set)
_LOG_MAX = 300
_STALE_MAX = 30

# The participant-facing texts. The script receives them in js_vars, so the
# wording lives here ONCE (a test pins it). Plain, never accusing a person.
TITLE = 'An AI assistant is reading this page'
TEXT = ('Please close any AI assistant or browser side panel (for example '
        'ChatGPT or Claude) and do not use it during this study. The page '
        'continues automatically once it is closed.')
RELOAD_LABEL = 'Reload page'
# a second paragraph when the NEXT showing removes them (never in 'exclude',
# which has no warning step)
TEXT_LAST = 'If this happens again, you cannot continue with the study.'


def _cfg(config, name):
    from core import common
    return common.cfg(config, name)


def _read(participant):
    """The participant's vars for READING without marking the row dirty
    (oTree's ``participant.vars`` calls ``changed()`` on every access; the
    Experts study lost a force-advance record to that write-back)."""
    try:
        v = participant._vars
        if v is not None:
            return v
    except Exception:
        pass
    return participant.vars


def mode_of(config):
    """The level that APPLIES (the config value cleaned; 'exclude' kept as
    the alias so the log says what the session ran). In the lab every
    level reads as 'record' (the trigger engine's lab cap)."""
    try:
        from aidetection import triggers
        m = triggers.marker_mode(config)
        if m != 'off' and triggers.is_lab(config):
            return 'record'
        return m
    except Exception:
        return 'off'


def max_warnings(config):
    """1 for 'exclude'; else ai_agent_marker_max_warnings (>= 1)."""
    try:
        from aidetection import triggers
        return triggers.marker_max(config)
    except Exception:
        return 2


PRE_MODE = 'pre_agreement'


def pre_agreement_on(config):
    """The pre-agreement watch runs (mode not 'off' and the key on)."""
    try:
        return mode_of(config) != 'off' and bool(_cfg(config, 'ai_agent_marker_pre_agreement'))
    except Exception:
        return False


def _is_before(participant):
    """The participant is on a `before` page (the server's own record)."""
    try:
        return str(participant._current_app_name or '') == 'before'
    except Exception:
        return False


def is_disqualified(participant):
    try:
        return bool(_read(participant).get(DQ_FIELD, False))
    except Exception:
        return False


def _in_study(participant):
    """Still in the study: no ending recorded, no other removal."""
    v = _read(participant)
    if v.get('exit_code') not in (0, None):
        return False
    return not (v.get('tab_monitor_disqualified') or v.get('comprehension_disqualified')
                or v.get(DQ_FIELD))


def page_on(config, page_name):
    try:
        from aidetection import config as dcfg
        return dcfg.page_in_subset(config, 'ai_agent_marker', page_name)
    except Exception:
        return False


def _page_ejects(participant):
    """Does the participant's CURRENT page belong to the ejecting phase? The
    page class decides (an OutroMonitoredPage is record-only), looked up from
    the server's own record of where they are, never from the browser. False
    (record-only, the safe direction) when it cannot be told."""
    try:
        import importlib
        from core.participant_tab_monitor import MonitoredPage, OutroMonitoredPage
        mod = importlib.import_module(str(participant._current_app_name))
        cls = getattr(mod, str(participant._current_page_name))
        return issubclass(cls, MonitoredPage) and not issubclass(cls, OutroMonitoredPage)
    except Exception:
        return False


def is_stuck(participant, page_index):
    """'stuck' was logged on THIS page index: record-only on this page only."""
    try:
        if page_index is None:
            return False
        return any(isinstance(e, dict) and e.get('phase') == 'stuck'
                   and e.get('page_index') == page_index
                   for e in (_read(participant).get(LOG_FIELD) or []))
    except Exception:
        return False


def _open_index(log):
    """Page index of the counted showing still open (None = none open)."""
    open_idx = None
    for e in log:
        if not isinstance(e, dict):
            continue
        if e.get('phase') == 'shown' and e.get('counted'):
            open_idx = e.get('page_index')
        elif e.get('phase') in ('cleared', 'stuck'):
            open_idx = None
    return open_idx


def client_config(player, phase):
    """SCREENREC.trig.ai_marker for screenrec.js: the level that applies on
    this page and whether the overlay may show, the count so far, an open
    showing, the overlay texts. {} when the trigger is off, the page is out of
    the subset, or the participant is no longer in the study. `phase` is the
    page base's ('eject' | 'outro' | 'before'). Never raises."""
    try:
        config = player.session.config
        mode = mode_of(config)
        if mode == 'off':
            return {}
        part = player.participant
        from core import common
        if common.is_screened_out(part) or not _in_study(part):
            return {}
        idx = livechannel.current_index(player)
        if phase == 'before':
            level = 'record'
        else:
            if not page_on(config, str(part._current_page_name or '')):
                return {}
            level = 'remove' if mode == 'exclude' else mode
            if phase != 'eject' or is_stuck(part, idx):
                level = 'record'
        log = _read(part).get(LOG_FIELD) or []
        return dict(
            level=level, ui=level in ('warn', 'remove'),
            max=max_warnings(config),
            count=int(_read(part).get(COUNT_FIELD) or 0),
            open=bool(idx is not None and _open_index(log) == idx),
            title=TITLE, text=TEXT, text_last=TEXT_LAST, reload_label=RELOAD_LABEL,
        )
    except Exception:
        return {}


def log_stale(participant, data):
    """A marker event from a STALE tab (another page index): logged in
    participant_extra['agent_marker_stale'], never acted on."""
    try:
        from core import common
        part = participant
        try:
            current = int(part._index_in_pages)
        except Exception:
            current = None
        log = list(common.extra_get(part, STALE_KEY) or [])
        log.append(dict(event_id=str(data.get('event_id') or '')[:40],
                        phase=str(data.get('phase') or '')[:10],
                        sent_index=data.get('page_index'),
                        current_index=current,
                        ts=int(time.time())))
        if len(log) > _STALE_MAX:
            log = log[:1] + log[-(_STALE_MAX - 1):]
        common.extra_set(part, STALE_KEY, log)
    except Exception:
        pass


def _clean_marker(value):
    raw = value if isinstance(value, (list, tuple)) else str(value or '').split(',')
    out = [m for m in (str(x).strip() for x in raw) if m in MARKERS]
    return ','.join(dict.fromkeys(out)) or 'unknown'


def live(player, data):
    """The OLD 'agent_marker' live message (a page still open on the cached
    agentwatch.js; one release): stale check, then `apply`."""
    if not isinstance(data, dict):
        return None
    if mode_of(player.session.config) == 'off':
        return None
    if livechannel.is_stale(player, data):
        log_stale(player.participant, data)
        return None          # oTree would deliver a reply to the CURRENT tab
    return apply(player, data)


def apply(player, data):
    """ONE marker event of the participant's CURRENT page (the trigger engine
    has done the stale check): dedup, log, count, decide. Returns
    {id_in_group: {type, action, event_id, phase, count, max}} or None."""
    part = player.participant
    config = player.session.config
    mode = mode_of(config)
    if mode == 'off' or not isinstance(data, dict):
        return None
    phase = str(data.get('phase') or '')
    event_id = str(data.get('event_id') or '')[:40]
    if phase not in PHASES or not event_id:
        return None
    max_w = max_warnings(config)

    def reply(action):
        return {player.id_in_group: dict(
            type=MSG_TYPE, action=action, event_id=event_id, phase=phase,
            count=int(part.vars.get(COUNT_FIELD) or 0), max=max_w)}

    if is_disqualified(part):
        return reply('disqualified')
    if not _in_study(part):
        return None
    # the page is the server's own record of where they are, never the browser's
    page_name = str(part._current_page_name or '')
    before = _is_before(part)          # unarmed before the agreement: record-only
    if not before and not page_on(config, page_name):
        return None

    log = list(part.vars.get(LOG_FIELD) or [])
    if any(isinstance(e, dict) and e.get('event_id') == event_id and e.get('phase') == phase
           for e in log):
        return reply('dup')

    try:
        ms = int(float(data.get('ms') or 0))
    except (TypeError, ValueError):
        ms = None
    idx = livechannel.current_index(player)
    ejects = _page_ejects(part)
    stuck_here = is_stuck(part, idx)
    eff = mode if (ejects and not stuck_here) else 'record'
    if before:
        eff = PRE_MODE
    counted = False
    if phase == 'shown' and not before:
        open_idx = _open_index(log)
        counted = not (open_idx is not None and open_idx == idx) and not stuck_here
    try:
        client_t = int(float(data.get('t'))) if data.get('t') not in (None, '') else None
    except (TypeError, ValueError):
        client_t = None
    try:
        rnd = int(player.round_number)
    except Exception:
        rnd = None
    entry = dict(event_id=event_id, phase=phase, marker=_clean_marker(data.get('marker')),
                 ms=ms, client_t=client_t, page_index=idx, page=page_name[:60],
                 app=str(part._current_app_name or '')[:20], round=rnd, mode=eff,
                 ts=round(time.time(), 3), counted=counted)
    log.append(entry)
    if len(log) > _LOG_MAX:
        log = log[:1] + log[-(_LOG_MAX - 1):]
    part.agent_marker_log = log
    if counted:
        part.agent_marker_count = int(part.vars.get(COUNT_FIELD) or 0) + 1

    action = 'recorded'
    if phase == 'stuck':
        action = 'stuck'
    elif phase == 'shown' and counted and eff in ('warn', 'remove', 'exclude'):
        # 'warn' never removes (Julian, 7 Dec); 'remove' / 'exclude' at the max
        if eff in ENFORCING and int(part.vars.get(COUNT_FIELD) or 0) >= max_w:
            from core import common
            part.agent_marker_disqualified = True
            common.set_exit_code(part, common.EXIT_CODES[EXIT_KEY])
            action = 'disqualified'
        else:
            action = 'warned'
    return reply(action)


livechannel.register(MSG_TYPE, live)
