#!/usr/bin/env python3
"""THE TAB MONITOR'S LEGACY COLUMNS, OLD CORE vs WHAT PRODUCTION WRITES TODAY.

The screen recorder (aidetection/screenrec.py, 2026-12-07) replaced the tab
monitor's browser script and moved its counting core into the trigger engine
(aidetection/triggers.py). The tab monitor is the one integrity module that
REMOVES people, so every column it wrote must stay byte-for-byte what the old
code wrote on the same event sequence (Julian, 7 Dec: keep every existing
column as an output derived from the stream).

HOW
---
`FROZEN` below is a verbatim copy of the counting core as it was at fd656a2
(core/common.py `_apply_focus_loss` and the flag / where / detail /
missed-at-least helpers, aidetection/tabrecord.py, the stale-tab drop in
core/participant_tab_monitor.py), only re-pointed at local names. It is
FROZEN ON PURPOSE: do not "update" it to follow production. It is the
reference the production code is measured against.

Each SCENARIO is a config plus a sequence of focus losses (phase, page, event
id, the client's running count, the page index it was sent from). It runs
through the frozen core on one participant and through PRODUCTION on another
(the real live method a monitored page binds), and every legacy column must
come out equal. Production is fed two ways:

  * 'screenrec'   a `D` event (hidden tab, past the threshold) in a screen
                  recorder batch: the path every page uses now;
  * 'focus_loss'  the reserved old message, kept one release for a page still
                  open on the old cached tab_monitor.js (the shim).

THE ONE KNOWN DIFFERENCE, deliberate (fixed 2026-12-07): the old core compared
the client's running count with `focus_loss_count + focus_loss_count_outro`
only, so in the LAB / tab_record_only (where enforcing-page losses land in
`tab_observed_count`) the first outro loss reported a false
`tab_monitor_focus_losses_missed_at_least`. Production adds
`tab_observed_count` to the server total. Scenarios marked `observed_then_outro`
compare that one column against the FIXED expectation (0), everything else
against the frozen core.

Prove it is not vacuous: SCREENREC_EQ_PERTURB=1 makes the test perturb the
frozen threshold rule (>= becomes >), and the run must go red.

Run: python scripts/tests/screenrec_legacy_equivalence_test.py   (no server)
Exit 0 = all checks passed.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _repo import REPO_ROOT  # noqa: E402,F401

from otree_inprocess import boot  # noqa: E402

FAILURES = []
PERTURB = os.environ.get('SCREENREC_EQ_PERTURB') == '1'


def check(cond, msg, detail=None):
    print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
    if not cond:
        if detail:
            print(f'         {detail}')
        FAILURES.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


# =============================================================================
# FROZEN: the tab-monitor counting core as of fd656a2. DO NOT EDIT TO FOLLOW
# PRODUCTION. Local stand-ins: _cfg (common.cfg), _is_lab (labrecord.is_lab),
# _record_only (tabrecord.on), _extra_get / _extra_set.
# =============================================================================
class FROZEN:
    EXIT_TAB = -3
    DEFAULTS = dict(tab_monitor_max_violations=2)

    @staticmethod
    def _cfg(config, name):
        if name in config:
            return config[name]
        return FROZEN.DEFAULTS.get(name)

    @staticmethod
    def _is_lab(config):
        return str(config.get('recruitment') or '').strip().lower() == 'lab'

    @staticmethod
    def _record_only(config):
        return bool(config.get('tab_record_only')) or FROZEN._is_lab(config)

    @staticmethod
    def _extra_get(p, key):
        return (p.vars.get('participant_extra') or {}).get(key)

    @staticmethod
    def _extra_set(p, key, value):
        bucket = p.vars.get('participant_extra') or {}
        bucket[key] = value
        p.participant_extra = bucket

    @staticmethod
    def observed(pvars):
        try:
            return int(pvars.get('tab_observed_count') or 0) > 0
        except Exception:
            return False

    @staticmethod
    def derive_flag(pvars):
        if pvars.get('tab_monitor_disqualified'):
            return 'disqualified'
        if int(pvars.get('tab_monitor_focus_loss_count') or 0) > 0:
            return 'warned'
        if (int(pvars.get('tab_monitor_focus_loss_count_outro') or 0) > 0
                or FROZEN.observed(pvars)):
            return 'observed'
        return ''

    @staticmethod
    def derive_where(pvars, monitored=True):
        if not monitored:
            return 'not-monitored'
        task = (int(pvars.get('tab_monitor_focus_loss_count') or 0) > 0
                or FROZEN.observed(pvars))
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

    @staticmethod
    def refresh(p):
        p.tab_monitor_flag = FROZEN.derive_flag(p.vars)
        p.tab_monitor_where = FROZEN.derive_where(p.vars)

    @staticmethod
    def record_event(player, region):
        try:
            page = getattr(player.participant, '_current_page_name', None) or ''
            events = list(player.participant.vars.get('tab_monitor_focus_events') or [])
            events.append(dict(page=page, region=region, ts=int(time.time())))
            player.participant.tab_monitor_focus_events = events
        except Exception:
            pass

    @staticmethod
    def note_missed(player, data):
        try:
            client_count = data.get('count')
            if not isinstance(client_count, int) or isinstance(client_count, bool):
                return
            server_total = (int(player.participant.vars.get('tab_monitor_focus_loss_count') or 0)
                            + int(player.participant.vars.get('tab_monitor_focus_loss_count_outro') or 0))
            gap = client_count - server_total
            if gap <= 0:
                return
            previous = int(player.participant.vars.get(
                'tab_monitor_focus_losses_missed_at_least') or 0)
            player.participant.tab_monitor_focus_losses_missed_at_least = max(previous, gap)
        except Exception:
            pass

    @staticmethod
    def observe(player, data):
        try:
            part = player.participant
            part.tab_observed_count = int(part.vars.get('tab_observed_count') or 0) + 1
            log = list(part.vars.get('tab_observed_log') or [])
            log.append(dict(page=str(part._current_page_name or '')[:60],
                            app=str(part._current_app_name or '')[:20],
                            round=getattr(player, 'round_number', None),
                            page_index=int(part._index_in_pages),
                            ts=int(time.time())))
            if len(log) > 200:
                log = log[:1] + log[-199:]
            part.tab_observed_log = log
            FROZEN.refresh(part)
        except Exception:
            pass
        return None

    @staticmethod
    def apply(player, data, ejects):
        config = player.session.config
        if not config.get('tab_monitor'):
            return
        if not isinstance(data, dict) or data.get('type') != 'focus_loss':
            return
        event_id = data.get('event_id')
        seen = player.participant.vars.get('tab_monitor_focus_event_ids') or []
        if event_id in seen:
            return
        seen.append(event_id)
        player.participant.tab_monitor_focus_event_ids = seen
        if ejects and FROZEN._record_only(config):
            return FROZEN.observe(player, data)
        if not ejects:
            count = (player.participant.vars.get('tab_monitor_focus_loss_count_outro') or 0) + 1
            player.participant.tab_monitor_focus_loss_count_outro = count
            FROZEN.record_event(player, 'questionnaire')
            FROZEN.note_missed(player, data)
            FROZEN.refresh(player.participant)
            return
        count = (player.participant.vars.get('tab_monitor_focus_loss_count') or 0) + 1
        player.participant.tab_monitor_focus_loss_count = count
        FROZEN.record_event(player, 'task')
        FROZEN.note_missed(player, data)
        max_violations = int(FROZEN._cfg(config, 'tab_monitor_max_violations'))
        hit = (count > max_violations) if PERTURB else (count >= max_violations)
        if hit:
            player.participant.tab_monitor_disqualified = True
            player.participant.exit_code = FROZEN.EXIT_TAB
            FROZEN.refresh(player.participant)
            return {player.id_in_group: dict(action='disqualified')}
        FROZEN.refresh(player.participant)

    @staticmethod
    def drop_stale(player, data):
        try:
            if not isinstance(data, dict) or data.get('type') != 'focus_loss':
                return False
            sent = data.get('page_index')
            if sent is None or sent == '' or isinstance(sent, bool):
                return False
            try:
                sent = int(sent)
            except (TypeError, ValueError):
                return False
            now = int(player.participant._index_in_pages)
            if sent == now:
                return False
            part = player.participant
            log = list(FROZEN._extra_get(part, 'tab_monitor_stale') or [])
            log.append(dict(event_id=str(data.get('event_id') or '')[:40],
                            ts=data.get('timestamp'),
                            page=getattr(part, '_current_page_name', None) or '',
                            sent_index=data.get('page_index'),
                            current_index=now))
            if len(log) > 50:
                log = log[:1] + log[-49:]
            FROZEN._extra_set(part, 'tab_monitor_stale', log)
            return True
        except Exception:
            return False

    @staticmethod
    def live(player, data, ejects):
        if FROZEN.drop_stale(player, data):
            return None
        return FROZEN.apply(player, data, ejects)


# =============================================================================
# The scenarios
# =============================================================================
EJECT = ('main', 'GameStart')
EJECT_INTRO = ('intro', 'instructing')
OUTRO_D = ('outro', 'Demographics')
OUTRO_F = ('outro', 'Feedback')

PROLIFIC = dict(recruitment='prolific', tab_monitor=True, tab_monitor_max_violations=2)

# (name, config, steps, flags). A step: (page, event_id, client_count, sent_index_delta)
# sent_index_delta: 0 = this page, -1 = a stale tab one page back, None = no index.
SCENARIOS = [
    ('prolific: warn then remove at the 2nd', PROLIFIC,
     [(EJECT, 'e1', 1, 0), (EJECT, 'e1', 1, 0), (EJECT, 'e2', 2, 0)], ()),
    ('prolific max 3: task, outro, a gap, a lower client count', dict(PROLIFIC, tab_monitor_max_violations=3),
     [(EJECT_INTRO, 'a1', 1, 0), (EJECT, 'a2', 2, 0), (OUTRO_D, 'a3', 5, 0),
      (OUTRO_F, 'a4', 1, 0), (OUTRO_D, 'a5', None, 0)], ()),
    ('prolific: outro only, never removes, ids shared across phases', PROLIFIC,
     [(OUTRO_D, 'o1', 1, 0), (OUTRO_D, 'o2', 2, 0), (OUTRO_F, 'o3', 3, 0), (EJECT, 'o3', 4, 0)], ()),
    ('prolific: stale tabs are logged and not counted', PROLIFIC,
     [(EJECT, 's1', 1, -1), (EJECT, 's2', 1, 0), (EJECT, 's3', 2, None)], ()),
    ('prolific: odd client counts (bool, string, negative)', dict(PROLIFIC, tab_monitor_max_violations=9),
     [(EJECT, 'c1', True, 0), (EJECT, 'c2', '7', 0), (EJECT, 'c3', -4, 0), (EJECT, 'c4', 9, 0)], ()),
    ('tab_record_only: enforcing pages observed, then outro', dict(PROLIFIC, tab_record_only=True),
     [(EJECT, 'r1', 1, 0), (EJECT, 'r2', 2, 0), (EJECT_INTRO, 'r3', 3, 0), (OUTRO_D, 'r4', 4, 0)],
     ('observed_then_outro',)),
    ('lab: nothing armed, task observed, then outro', dict(recruitment='lab', tab_monitor=True),
     [(EJECT_INTRO, 'l1', 1, 0), (EJECT, 'l2', 2, 0), (EJECT, 'l3', 3, 0), (OUTRO_F, 'l4', 4, 0)],
     ('observed_then_outro',)),
    ('tab_monitor off: nothing written', dict(recruitment='prolific', tab_monitor=False),
     [(EJECT, 'f1', 1, 0), (OUTRO_D, 'f2', 2, 0)], ()),
]

LEGACY = ('tab_monitor_disqualified', 'tab_monitor_focus_loss_count',
          'tab_monitor_focus_loss_count_outro', 'tab_monitor_focus_event_ids',
          'tab_monitor_focus_losses_missed_at_least', 'tab_monitor_flag', 'tab_monitor_where',
          'tab_observed_count', 'exit_code')


class FakePlayer:
    def __init__(self, participant, config):
        self.participant = participant
        self.session = type('S', (), dict(config=config))()
        self.id_in_group = 1
        self.round_number = 1


def _no_ts(rows, keep):
    return [{k: (r or {}).get(k) for k in keep} for r in (rows or [])]


def snapshot(p):
    return snapshot_vars(dict(p.vars))


def snapshot_vars(v):
    out = {k: v.get(k) for k in LEGACY}
    out['tab_monitor_focus_events'] = _no_ts(v.get('tab_monitor_focus_events'), ('page', 'region'))
    out['tab_observed_log'] = _no_ts(v.get('tab_observed_log'), ('page', 'app', 'round', 'page_index'))
    extra = v.get('participant_extra') or {}
    out['tab_monitor_stale'] = _no_ts(extra.get('tab_monitor_stale'),
                                      ('event_id', 'page', 'sent_index', 'current_index'))
    return out


def place(p, page, index):
    p._current_app_name, p._current_page_name = page
    p._index_in_pages = index


def focus_loss_msg(step, index):
    page, eid, count, delta = step
    msg = dict(type='focus_loss', event_id=eid, count=count, timestamp=1, page='/x')
    if delta is not None:
        msg['page_index'] = index + delta
    return msg


def screenrec_msg(step, index, seq):
    page, eid, count, delta = step
    msg = dict(type='screenrec', load=f'L{index}{eid}', seq=seq,
               ev=[[4100, 'D', eid, 4000, 'h', count]])
    if delta is not None:
        msg['pi'] = index + delta
    return msg


def is_dq(reply):
    """Did the reply tell the browser to reload onto the ending?"""
    if not isinstance(reply, dict):
        return False
    for v in reply.values():
        if isinstance(v, dict) and (v.get('action') == 'disqualified'
                                    or any(isinstance(a, dict) and a.get('action') == 'disqualified'
                                           for a in (v.get('acts') or []))):
            return True
    return False


def main():
    ot = boot()
    from core import common, participant_tab_monitor as ptm

    feeds = ('focus_loss', 'screenrec')
    print(f'production feeds: {feeds}' + ('   (PERTURBED frozen rule)' if PERTURB else ''))

    session = ot.create_session('prolific', num_participants=2 * len(SCENARIOS) * len(feeds))
    parts = list(session.get_participants())

    for si, (name, config, steps, flags) in enumerate(SCENARIOS):
        for fi, feed in enumerate(feeds):
            section(f'{name}   [{feed}]')
            old_p = parts[2 * (si * len(feeds) + fi)]
            new_p = parts[2 * (si * len(feeds) + fi) + 1]
            # Prolific participants agreed on TabMonitorAgree (the stamp the
            # server arms on); a lab participant never sees that page.
            if not str(config.get('recruitment')) == 'lab':
                common.stamp_stage(new_p, common.STAGE_TAB_MONITOR_AGREED)
                common.stamp_stage(old_p, common.STAGE_TAB_MONITOR_AGREED)
            old_pl, new_pl = FakePlayer(old_p, config), FakePlayer(new_p, config)
            for n, step in enumerate(steps):
                index = 10 + n
                place(old_p, step[0], index)
                place(new_p, step[0], index)
                ejects = step[0][0] != 'outro'
                old_reply = FROZEN.live(old_pl, focus_loss_msg(step, index), ejects)
                live = ptm.monitored_live_method if ejects else ptm.outro_live_method
                if feed == 'focus_loss':
                    new_reply = live(new_pl, focus_loss_msg(step, index))
                else:
                    new_reply = live(new_pl, screenrec_msg(step, index, n + 1))
                check(is_dq(old_reply) == is_dq(new_reply),
                      f'step {n + 1} ({step[1]}): reply disqualifies = {is_dq(old_reply)}',
                      f'old {old_reply!r} new {new_reply!r}')
            old_s, new_s = snapshot(old_p), snapshot(new_p)
            for key in old_s:
                want = old_s[key]
                if key == 'tab_monitor_focus_losses_missed_at_least' and 'observed_then_outro' in flags:
                    check(not new_s[key], f'{key}: no false drop after record-only losses (the 2026-12-07 fix)',
                          f'got {new_s[key]!r}; the frozen core said {want!r}')
                    continue
                check(new_s[key] == want, f'{key} = {want!r}', f'production wrote {new_s[key]!r}')

    print('\n=== SUMMARY ===')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        sys.exit(1)
    print('ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
