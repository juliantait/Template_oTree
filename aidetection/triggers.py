"""THE TRIGGER ENGINE: the one place that decides what a screen-recorder event
DOES (AI detection iteration 3, 2026-12-07; Julian's decisions of 7 Dec).
The recorder (screenrec.py) stores the stream; this reads the new events and
decides, per trigger, at the level that applies.

LEVELS (decision 1)
-------------------
  off      not evaluated
  record   evaluated, logged ('T' events, verdict columns), nothing shown
  warn     + the participant is warned; NEVER removes
  remove   warn, then removal at the max-th (the tab monitor's old
           behaviour; the marker's old 'warn' with a maximum)
  The marker's config value 'exclude' stays an alias: remove with max 1.

THE EFFECTIVE LEVEL of a trigger on a page = the config level, capped:
  * lab cap      a lab session never warns or removes (Julian: "in the lab
                 everything is record only"; enforced here + prelaunch);
  * arming cap   not armed = record. The tab trigger is armed by the
                 participant's "I agree" on before.TabMonitorAgree (the
                 server's stage stamp `tab_monitor_agreed`, no longer the
                 browser's sessionStorage); the marker trigger by being on a
                 monitored page (after the agreement point);
  * phase cap    the `before` pages, the outro and opted-out pages record only
                 (the outro asymmetry: a completer is never removed).
UNARMED IS NOT OFF (decision 3): a trigger that is not armed (the lab, the
pages before the agreement) is still evaluated at 'record' and fills its
verdict columns ("what would have fired").

THE TRIGGERS
------------
  tab         a departure past the threshold with the tab HIDDEN (a `D` event
              with k 'h'). Only a hidden tab (decision 2, 2026-12-07): a focus
              loss while the tab stays visible is NOT a tab violation any more.
              Writes the tab monitor's legacy columns exactly as the old core
              did (the counting core below, moved from core/common.py), in
              three counters kept apart: the ejecting phase
              (tab_monitor_focus_loss_count, removes at the max), the outro
              (tab_monitor_focus_loss_count_outro, never removes) and
              record-only enforcing pages (tab_observed_count / _log: the lab,
              tab_record_only, unarmed). Exit -3.
  side_panel  a departure past the threshold with the tab VISIBLE (`D` k 'b':
              focus in a browser side panel, a second screen, an OS dialog).
              RECORD-ONLY, always (decision 2: until lab data shows how often
              humans do it). Verdict column: screen_side_panel_count
              (screenrec.reader_columns). No config key: a level only one
              value of which is allowed would be a knob that does nothing.
  ai_marker   an agent marker showing (`MS`, and the M+/M-/MC/MK/MR phases):
              agentmarker.py's rules unchanged (open showing on the same page
              index = same showing; 'stuck' makes the page record-only; the
              max-th showing removes at 'remove'). Exit -9.

Every decision is appended to the load's record as a server event
[t, 'T', trigger, level, action, epoch], so the stream alone explains every
verdict.

PURE PART (top of this file) has no oTree / core import: settings.py and
scripts/prelaunch_check.py use it. Never raises into a page.
"""
import time

LEVELS = ('off', 'record', 'warn', 'remove')
TRIGGERS = ('tab', 'side_panel', 'ai_marker')
EXIT_TAB = 'tab_monitor'                 # settings.EXIT_CODES key (-3)

def _rank(level):
    try:
        return LEVELS.index(level)
    except ValueError:
        return 0


def cap(level, top):
    """min(level, top) on the off < record < warn < remove scale."""
    return level if _rank(level) <= _rank(top) else top


# ---- pure: config -> levels --------------------------------------------------

def is_lab(config):
    """A lab session (recruitment 'lab', read RAW: the rule must not invent a
    study type). Never raises."""
    try:
        return str(config.get('recruitment') or '').strip().lower() == 'lab'
    except Exception:
        return False


def _get(config, key, default=None):
    try:
        v = config.get(key, default)
        return default if v is None else v
    except Exception:
        return default


def tab_level(config):
    """The tab trigger's CONFIG level. `trigger_tab` if set; else the old
    keys: `tab_monitor` off -> 'off', `tab_record_only` -> 'record', else
    'remove' (the old monitor: warn, remove at the max). Before the lab cap."""
    explicit = str(_get(config, 'trigger_tab', '') or '').strip().lower()
    if explicit in LEVELS:
        return explicit
    if not _get(config, 'tab_monitor', False):
        return 'off'
    if _get(config, 'tab_record_only', False):
        return 'record'
    return 'remove'


MARKER_MODES = ('off', 'record', 'warn', 'remove', 'exclude')


def marker_mode(config):
    """The marker's config value, cleaned: one of MARKER_MODES."""
    m = str(_get(config, 'ai_agent_marker', 'off') or 'off').strip().lower()
    return m if m in MARKER_MODES else 'off'


def marker_level(config):
    """The marker trigger's CONFIG level ('exclude' -> 'remove')."""
    m = marker_mode(config)
    return 'remove' if m == 'exclude' else m


def marker_max(config):
    """1 for 'exclude' (the alias); else ai_agent_marker_max_warnings (>= 1)."""
    if marker_mode(config) == 'exclude':
        return 1
    try:
        return max(1, int(_get(config, 'ai_agent_marker_max_warnings', 2)))
    except (TypeError, ValueError):
        return 2


def levels(config):
    """{trigger: config level} after the lab cap (never above 'record' in
    the lab). The side-panel trigger is 'record' whenever the recorder runs."""
    lab = is_lab(config)
    out = dict(tab=tab_level(config), side_panel='record', ai_marker=marker_level(config))
    if lab:
        out = {k: cap(v, 'record') for k, v in out.items()}
    return out


def needs_recorder(config):
    """A trigger that reads the stream is on, so the recorder must run."""
    try:
        return (tab_level(config) != 'off' or marker_level(config) != 'off'
                or bool(_get(config, 'telemetry_focus_trace', False)))
    except Exception:
        return False


def tab_agreement_skipped(config):
    """before.TabMonitorAgree is not shown: the lab arms nothing, so there is
    nothing to agree to (the participant sees exactly what they saw before)."""
    return is_lab(config)


def tick_allowed(config):
    """The AI tick may render (Prolific only)."""
    return not is_lab(config)


def enforcing_problems(config):
    """For a LAB effective config: every way a trigger could still warn,
    remove or show something, as short strings ([] = the rule holds). Called
    by scripts/prelaunch_check.py. The runtime cap makes these impossible;
    this says so at launch, before anyone relies on it. Fails closed."""
    try:
        if not is_lab(config):
            return []
        out = []
        lv = levels(config)
        if lv['tab'] in ('warn', 'remove'):
            out.append('the tab trigger would ENFORCE (warn / remove)')
        if lv['ai_marker'] in ('warn', 'remove'):
            out.append(f"ai_agent_marker {marker_mode(config)!r} would warn / remove")
        if config.get('ai_notice_tick') and tick_allowed(config):
            out.append('ai_notice_tick would render the visible AI tick')
        if config.get('tab_monitor') and not tab_agreement_skipped(config):
            out.append('the tab-monitor agreement page would be shown')
        return out
    except Exception as exc:
        return [f'the lab rule could not be checked ({type(exc).__name__})']


# ---- runtime: where is the participant, is it armed ---------------------------

def _read(participant):
    try:
        v = participant._vars
        if v is not None:
            return v
    except Exception:
        pass
    return participant.vars


def phase_of(participant):
    """'before' | 'eject' | 'outro' | 'unmonitored' for the participant's
    CURRENT page, from the server's own record of where they are (the page
    CLASS decides, never the browser). 'unmonitored' when it cannot be told
    (the safe, record-only direction)."""
    try:
        app = str(participant._current_app_name or '')
        if app == 'before':
            return 'before'
        import importlib
        from core.participant_tab_monitor import MonitoredPage, OutroMonitoredPage
        cls = getattr(importlib.import_module(app), str(participant._current_page_name))
        if not (isinstance(cls, type) and issubclass(cls, MonitoredPage)) or not cls.monitored:
            return 'unmonitored'
        return 'outro' if issubclass(cls, OutroMonitoredPage) else 'eject'
    except Exception:
        return 'unmonitored'


def tab_armed(participant, config):
    """The tab trigger is armed: the participant agreed on TabMonitorAgree
    (the stage stamp before.TabMonitorAgree.before_next_page writes). Never
    in the lab (no agreement page)."""
    try:
        if is_lab(config):
            return False
        from core import common
        return bool((_read(participant).get('stage_timestamps') or {})
                    .get(common.STAGE_TAB_MONITOR_AGREED))
    except Exception:
        return False


def tab_effective(participant, config, phase):
    """The tab trigger's level on this page, and whether this page writes the
    legacy columns (the monitored pages, the old monitor's reach)."""
    lv = levels(config)['tab']
    if lv == 'off':
        return 'off', False
    legacy = phase in ('eject', 'outro')
    if phase != 'eject' or not tab_armed(participant, config):
        return cap(lv, 'record'), legacy
    return lv, legacy


def client_config(player, phase):
    """SCREENREC.trig for screenrec.js: what the browser may SHOW, and the
    counting hint. `phase` is the page base's own ('eject' | 'outro' |
    'before'); the server re-derives it at evaluation time."""
    out = {}
    try:
        config = player.session.config
        part = player.participant
        lv, legacy = tab_effective(part, config, phase)
        from core import common
        out['tab'] = dict(
            level=lv, ui=lv in ('warn', 'remove'), mon=legacy,
            max=int(common.cfg(config, 'tab_monitor_max_violations')),
            od=int(common.cfg(config, 'tab_monitor_overlay_delay_ms')))
    except Exception:
        out['tab'] = dict(level='record', ui=False, mon=False)
    try:
        from aidetection import agentmarker
        aim = agentmarker.client_config(player, phase)
        if aim:
            out['ai_marker'] = aim
    except Exception:
        pass
    return out


# =============================================================================
# THE TAB MONITOR'S COUNTING CORE (moved from core/common.py, unchanged in
# what it writes; scripts/tests/screenrec_legacy_equivalence_test.py holds the
# old code frozen and compares). `p` is the participant.
# =============================================================================

# Ordered least-to-most severe. The order IS the semantics ("most severe
# wins"); do not reorder it for tidiness.
TAB_MONITOR_FLAG_ORDER = ('', 'observed', 'warned', 'disqualified')


def observed(pvars):
    """Any record-only observation on an enforcing page (pure)."""
    try:
        return int(pvars.get('tab_observed_count') or 0) > 0
    except Exception:
        return False


def derive_tab_monitor_flag(pvars):
    """The reader-facing verdict (pure; see core/common.py's block comment):
    '' | 'observed' | 'warned' | 'disqualified'."""
    if pvars.get('tab_monitor_disqualified'):
        return 'disqualified'
    if int(pvars.get('tab_monitor_focus_loss_count') or 0) > 0:
        return 'warned'
    if (int(pvars.get('tab_monitor_focus_loss_count_outro') or 0) > 0
            or observed(pvars)):
        return 'observed'
    return ''


def derive_tab_monitor_where(pvars, monitored=True):
    """WHERE the observations happened: region word ('task', 'questionnaire',
    'task+questionnaire') + the page names in first-seen order;
    'not-monitored' when the monitor was off (pure)."""
    if not monitored:
        return 'not-monitored'
    task = (int(pvars.get('tab_monitor_focus_loss_count') or 0) > 0
            or observed(pvars))
    outro = int(pvars.get('tab_monitor_focus_loss_count_outro') or 0) > 0
    if task and outro:
        region = 'task+questionnaire'
    elif task:
        region = 'task'
    elif outro:
        region = 'questionnaire'
    else:
        return ''
    seen, pages = set(), []
    for event in [*(pvars.get('tab_monitor_focus_events') or []),
                  *(pvars.get('tab_observed_log') or [])]:
        page = (event or {}).get('page')
        if page and page not in seen:
            seen.add(page)
            pages.append(page)
    if not pages:
        return region
    return f"{region}: {', '.join(pages)}"


def refresh_tab_monitor_flag(p, monitored=True):
    p.tab_monitor_flag = derive_tab_monitor_flag(p.vars)
    p.tab_monitor_where = derive_tab_monitor_where(p.vars, monitored=monitored)


def _record_focus_event(p, region):
    """The page comes from the SERVER (participant._current_page_name), never
    the browser. After the counter, so a failure here cannot cost a count."""
    try:
        page = getattr(p, '_current_page_name', None) or ''
        events = list(p.vars.get('tab_monitor_focus_events') or [])
        events.append(dict(page=page, region=region, ts=int(time.time())))
        p.tab_monitor_focus_events = events
    except Exception:
        pass


def _note_missed(p, client_count):
    """At-least evidence of losses that never reached us: the client's running
    count ahead of ours. Only a STRICTLY greater client count is evidence (a
    lower one is a cleared sessionStorage / second tab), and max() not +=.

    FIX 2026-12-07: the server total now includes tab_observed_count. The old
    core left it out, so after record-only losses (the lab, tab_record_only)
    the first outro loss reported a false drop."""
    try:
        if not isinstance(client_count, int) or isinstance(client_count, bool):
            return
        v = p.vars
        server_total = (int(v.get('tab_monitor_focus_loss_count') or 0)
                        + int(v.get('tab_monitor_focus_loss_count_outro') or 0)
                        + int(v.get('tab_observed_count') or 0))
        gap = client_count - server_total
        if gap <= 0:
            return
        previous = int(v.get('tab_monitor_focus_losses_missed_at_least') or 0)
        p.tab_monitor_focus_losses_missed_at_least = max(previous, gap)
    except Exception:
        pass


_OBSERVED_LOG_MAX = 200


def _observe(p, round_number, page_index):
    """A record-only loss on an enforcing page: tab_observed_count / _log,
    never the removal counter (that column means "counted toward removal")."""
    try:
        p.tab_observed_count = int(p.vars.get('tab_observed_count') or 0) + 1
        log = list(p.vars.get('tab_observed_log') or [])
        log.append(dict(page=str(p._current_page_name or '')[:60],
                        app=str(p._current_app_name or '')[:20],
                        round=round_number, page_index=page_index, ts=int(time.time())))
        if len(log) > _OBSERVED_LOG_MAX:
            log = log[:1] + log[-(_OBSERVED_LOG_MAX - 1):]
        p.tab_observed_log = log
        refresh_tab_monitor_flag(p)
    except Exception:
        pass


STALE_LOG_KEY = 'tab_monitor_stale'
_STALE_MAX = 50


def _extra_get(p, key):
    return (p.vars.get('participant_extra') or {}).get(key)


def _extra_set(p, key, value):
    bucket = dict(p.vars.get('participant_extra') or {})
    bucket[key] = value
    p.participant_extra = bucket


def log_stale(p, event_id, ts, sent_index, current_index):
    """A loss from a STALE tab (another page index): logged, never counted."""
    try:
        log = list(_extra_get(p, STALE_LOG_KEY) or [])
        log.append(dict(event_id=str(event_id or '')[:40], ts=ts,
                        page=getattr(p, '_current_page_name', None) or '',
                        sent_index=sent_index, current_index=current_index))
        if len(log) > _STALE_MAX:
            log = log[:1] + log[-(_STALE_MAX - 1):]
        _extra_set(p, STALE_LOG_KEY, log)
    except Exception:
        pass


def apply_tab_loss(p, config, event_id, client_count, effective, legacy_phase,
                   round_number=None, page_index=None):
    """THE ONE COUNTING CORE. One deduped tab loss on a page whose legacy
    phase is 'eject' or 'outro', at the effective level. Returns 'disqualified'
    | 'warned' | 'recorded' | 'dup' | None."""
    if not _get(config, 'tab_monitor', False) and tab_level(config) == 'off':
        return None
    seen = p.vars.get('tab_monitor_focus_event_ids') or []
    if event_id in seen:
        return 'dup'                                   # dedup: count each real loss once
    seen.append(event_id)
    p.tab_monitor_focus_event_ids = seen
    if legacy_phase == 'outro':
        # OUTRO: its OWN counter, never removes (the phase asymmetry).
        p.tab_monitor_focus_loss_count_outro = int(p.vars.get('tab_monitor_focus_loss_count_outro') or 0) + 1
        _record_focus_event(p, 'questionnaire')
        _note_missed(p, client_count)
        refresh_tab_monitor_flag(p)
        return 'recorded'
    if effective == 'record':
        _observe(p, round_number, page_index)
        _note_missed(p, client_count)
        return 'recorded'
    count = int(p.vars.get('tab_monitor_focus_loss_count') or 0) + 1
    p.tab_monitor_focus_loss_count = count
    _record_focus_event(p, 'task')
    _note_missed(p, client_count)
    if effective == 'remove':
        from core import common
        max_violations = int(common.cfg(config, 'tab_monitor_max_violations'))
        if count >= max_violations:
            p.tab_monitor_disqualified = True
            p.exit_code = common.EXIT_CODES[EXIT_TAB]
            refresh_tab_monitor_flag(p)
            return 'disqualified'
    refresh_tab_monitor_flag(p)
    return 'warned'


def legacy_focus_loss(player, data, ejects):
    """THE OLD MESSAGE, one release only (deploy 2026-12-07): a page still
    open on the old cached tab_monitor.js sends {'type': 'focus_loss',
    event_id, count, page_index}. It counted blur as well as a hidden tab and
    carries no kind, so it is counted as a tab loss, as it was. The page base
    gives the phase (`ejects`); the stale-tab drop ran before this
    (participant_tab_monitor.drop_stale). Returns the old reply."""
    try:
        if not isinstance(data, dict) or data.get('type') != 'focus_loss':
            return None
        config = player.session.config
        if not config.get('tab_monitor'):
            return None
        part = player.participant
        phase = 'eject' if ejects else 'outro'
        eff, _legacy = tab_effective(part, config, phase)
        from core import livechannel
        action = apply_tab_loss(part, config, data.get('event_id'), data.get('count'), eff, phase,
                                getattr(player, 'round_number', None), livechannel.current_index(player))
        if action == 'disqualified':
            return {player.id_in_group: dict(action='disqualified')}
    except Exception:
        pass
    return None


# =============================================================================
# EVALUATE: new events of one load -> decisions
# =============================================================================

def _t_event(t, trigger, level, action):
    return [int(t), 'T', trigger, level, action, round(time.time(), 3)]


# stream kind -> the marker phase agentmarker.apply takes
MARKER_PHASES = {'M+': 'appear', 'M-': 'disappear', 'MS': 'shown', 'MC': 'cleared',
                 'MK': 'stuck', 'MR': 'reload'}


def _load_t0(rec):
    """The client's epoch ms at page load (the L event's t0), for client_t."""
    try:
        for e in (rec or {}).get('ev') or []:
            if e[1] == 'L' and isinstance(e[2], dict):
                return int(e[2].get('t0'))
    except Exception:
        pass
    return None


def _marker_event(player, participant, rec, e, t0, stale, server_events):
    """One M* event -> agentmarker's rules (the ai_marker trigger). Only with
    the participant's current player (live, form); a beacon's marker events
    are recorded in the stream only."""
    from aidetection import agentmarker
    phase = MARKER_PHASES[e[1]]
    data = dict(type=agentmarker.MSG_TYPE, phase=phase,
                event_id=str(e[2])[:40] if len(e) > 2 else '',
                marker=e[3] if len(e) > 3 else '',
                ms=(e[4] if len(e) > 4 else e[0]),
                t=(t0 + int(e[0])) if t0 is not None else None,
                page_index=(rec or {}).get('pi'))
    if stale:
        agentmarker.log_stale(participant, data)
        return None
    reply = agentmarker.apply(player, data)
    body = next(iter(reply.values()), None) if isinstance(reply, dict) else None
    if not isinstance(body, dict):
        return None
    action = body.get('action')
    if phase == 'shown' or action in ('warned', 'disqualified', 'stuck'):
        log = _read(participant).get(agentmarker.LOG_FIELD) or []
        mode = (log[-1] or {}).get('mode') if log else None
        server_events.append(_t_event(e[0], 'ai_marker', mode or 'record', action))
    return dict(trig='ai_marker', action=action, event_id=body.get('event_id'),
                phase=phase, count=body.get('count'), max=body.get('max'))


def evaluate(player, participant, rec, new, rx, stale):
    """Run the triggers on the NEW events of one load. `player` is the
    participant's current player (None for a beacon: a beacon from the page
    they are on may still act, through the participant). Returns the acts for
    the live reply: [{trig, action, ...}]. Never raises."""
    acts, server_events = [], []
    try:
        config = (player if player is not None else participant).session.config
        lv = levels(config)
        phase = phase_of(participant)
        from core import livechannel
        current = None
        try:
            current = int(participant._index_in_pages)
        except Exception:
            pass
        try:
            rnd = int(player.round_number) if player is not None else None
        except Exception:
            rnd = None
        t0 = _load_t0(rec)
        for e in new:
            kind = e[1]
            if kind in MARKER_PHASES:
                if lv['ai_marker'] != 'off' and player is not None:
                    act = _marker_event(player, participant, rec, e, t0, stale, server_events)
                    if act:
                        acts.append(act)
                continue
            if kind != 'D' or len(e) < 5:
                continue
            k = e[4]
            if k == 'b':
                server_events.append(_t_event(e[0], 'side_panel', 'record', 'recorded'))
                continue
            if k != 'h' or lv['tab'] == 'off':
                continue
            event_id = str(e[2])[:40]
            client_count = e[5] if len(e) > 5 else None
            if len(e) > 6 and e[6] == 'm':
                server_events.append(_t_event(e[0], 'tab', lv['tab'], 'modal_open'))
                continue
            eff, legacy = tab_effective(participant, config, phase)
            target = participant
            if stale:
                if legacy:
                    log_stale(target, event_id, int(time.time() * 1000), rec.get('pi'), current)
                action = 'stale'
            elif legacy:
                action = apply_tab_loss(target, config, event_id, client_count, eff,
                                        'outro' if phase == 'outro' else 'eject', rnd, current)
            else:
                action = 'recorded'
            server_events.append(_t_event(e[0], 'tab', eff, action))
            if action == 'disqualified':
                acts.append(dict(trig='tab', action='disqualified'))
    except Exception:
        pass
    if server_events and rec is not None:
        try:
            from aidetection import screenrec
            screenrec.append_server_events(participant, rec.get('load'), server_events)
        except Exception:
            pass
    return acts
