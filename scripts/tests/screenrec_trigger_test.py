#!/usr/bin/env python3
"""THE TRIGGER ENGINE (aidetection/triggers.py, 2026-12-07; Julian's decisions
of 7 Dec): levels, arming, phases, the lab cap, the side-panel trigger, the
hidden-tab-only tab violation, the AI-panel marker on the stream.

Real participants (in-process oTree), a stand-in player for the session
config, and the REAL live method a monitored page binds, fed screen-recorder
batches ({'type': 'screenrec', ...}): the same path every page uses.

  A  levels from config: off / record / warn / remove; old keys of a frozen
     session (tab_monitor, tab_record_only, 'exclude'); the lab cap
  B  arming x phase: effective tab level per page (before / eject / outro /
     opted-out), armed by the server's agreement stamp only
  C  the tab trigger: remove warns then removes at the max (-3); warn never
     removes; record never counts toward removal; unarmed = record
  D  ONLY A HIDDEN TAB is a tab violation: a visible-tab focus loss ('b')
     feeds the side-panel trigger, record-only, never the tab columns; a
     departure while the warning modal was open is not counted
  E  the lab: nothing armed, everything recorded, nothing shown, nobody removed
  F  the AI-panel marker on the stream: remove at the max (-9), warn never,
     'exclude' = remove max 1, before the agreement = pre_agreement record
  G  what the browser may SHOW (client_config): UI only where armed at
     warn / remove on an ejecting page

Prove it is not vacuous: SCREENREC_TRIG_NEUTER=1 removes the lab cap and the
hidden-only rule (counts 'b' as a tab loss), and the run must go red.

Run: python scripts/tests/screenrec_trigger_test.py   (no server)
Exit 0 = all checks passed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _repo import REPO_ROOT  # noqa: E402,F401

from otree_inprocess import boot  # noqa: E402

FAILURES = []


def check(cond, msg):
    print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
    if not cond:
        FAILURES.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


class FakePlayer:
    def __init__(self, participant, config):
        self.participant = participant
        self.session = type('S', (), dict(config=config))()
        self.id_in_group = 1
        self.round_number = 1


PRO = dict(recruitment='prolific', tab_monitor=True, tab_monitor_max_violations=2,
           screen_recorder=True)
LAB = dict(recruitment='lab', tab_monitor=True, tab_monitor_max_violations=2, screen_recorder=True)
PAGES = {'before': ('before', 'welcome'), 'eject': ('main', 'GameStart'),
         'intro': ('intro', 'instructing'), 'outro': ('outro', 'Demographics')}


def main():
    ot = boot()
    from core import common, participant_tab_monitor as ptm
    from aidetection import agentmarker, screenrec, triggers
    import aidetection.hooks as aidetection_hooks  # noqa: F401  (the live types)

    if os.environ.get('SCREENREC_TRIG_NEUTER') == '1':
        print('NEUTERED: no lab cap, a visible-tab loss counts as a tab loss')
        triggers.cap = lambda level, top: level
        _orig = triggers.evaluate

        def _neutered(player, participant, rec, new, rx, stale):
            new = [[*e[:4], 'h', *e[5:]] if (len(e) > 4 and e[1] == 'D' and e[4] == 'b') else e for e in new]
            return _orig(player, participant, rec, new, rx, stale)
        triggers.evaluate = _neutered

    session = ot.create_session('prolific', num_participants=40)
    pool = list(session.get_participants())

    def fresh(page='eject', config=PRO, agreed=True, index=20):
        p = pool.pop()
        p._current_app_name, p._current_page_name = PAGES[page]
        p._index_in_pages = index
        if agreed:
            common.stamp_stage(p, common.STAGE_TAB_MONITOR_AGREED)
        return p, FakePlayer(p, config)

    seqs = {}

    def feed(pl, ev, live=None):
        """One batch through the page's real live method; returns its acts."""
        part = pl.participant
        seqs[part.code] = seqs.get(part.code, 0) + 1
        msg = dict(type='screenrec', pi=int(part._index_in_pages), load=f'L-{part.code}',
                   seq=seqs[part.code], ev=ev)
        live = live or (ptm.outro_live_method if part._current_app_name == 'outro'
                        else ptm.monitored_live_method)
        reply = live(pl, msg)
        body = next(iter(reply.values())) if isinstance(reply, dict) and reply else {}
        return body.get('acts') or []

    def D(t, eid, k='h', n=1, *flags):
        return [t, 'D', eid, 4000, k, n, *flags]

    def tevents(part):
        rec = next(iter((dict(part.vars).get('screen_log') or {}).values()), {})
        return [e[2:5] for e in rec.get('ev', []) if e[1] == 'T']

    section('A. levels from config (old keys too), the lab cap')
    lv = triggers.levels
    check(lv(dict(tab_monitor=False))['tab'] == 'off', 'tab_monitor off -> off')
    check(lv(dict(tab_monitor=True))['tab'] == 'remove', 'tab_monitor on (old key) -> remove')
    check(lv(dict(tab_monitor=True, tab_record_only=True))['tab'] == 'record', 'tab_record_only -> record')
    check(lv(dict(tab_monitor=True, trigger_tab='warn'))['tab'] == 'warn', 'trigger_tab warn -> warn')
    check(lv(dict(LAB, trigger_tab='remove'))['tab'] == 'record', 'lab cap: remove -> record')
    check([lv(dict(ai_agent_marker=m))['ai_marker'] for m in ('off', 'record', 'warn', 'remove', 'exclude', 'bogus')]
          == ['off', 'record', 'warn', 'remove', 'remove', 'off'], "marker levels; 'exclude' = remove; junk = off")
    check(triggers.marker_max(dict(ai_agent_marker='exclude', ai_agent_marker_max_warnings=5)) == 1
          and triggers.marker_max(dict(ai_agent_marker='remove', ai_agent_marker_max_warnings=3)) == 3,
          "'exclude' = max 1; remove reads ai_agent_marker_max_warnings")
    check(lv(PRO)['side_panel'] == 'record' and lv(LAB)['side_panel'] == 'record',
          'the side-panel trigger is record-only everywhere')
    frozen = dict(recruitment='prolific', tab_monitor=True)      # a session frozen before screen_recorder
    check(screenrec.active(frozen) and not screenrec.active(dict(recruitment='prolific')),
          'a frozen config with only the old tab_monitor key still runs the recorder; nothing on = nothing')

    section('B. arming x phase: the effective tab level')
    rows = []
    for page in ('before', 'intro', 'eject', 'outro'):
        for agreed in (True, False):
            p, pl = fresh(page, PRO, agreed)
            rows.append((page, agreed, triggers.tab_effective(p, PRO, triggers.phase_of(p))))
    want = {('before', True): ('record', False), ('before', False): ('record', False),
            ('intro', True): ('remove', True), ('intro', False): ('record', True),
            ('eject', True): ('remove', True), ('eject', False): ('record', True),
            ('outro', True): ('record', True), ('outro', False): ('record', True)}
    for page, agreed, got in rows:
        check(got == want[(page, agreed)],
              f'{page}, agreed={agreed}: (level, writes legacy columns) = {want[(page, agreed)]} ({got})')
    p, pl = fresh('eject', LAB, agreed=True)
    check(triggers.tab_effective(p, LAB, 'eject') == ('record', True),
          'lab: even a stamped participant is not armed (record)')

    section('C. the tab trigger: remove / warn / record')
    p, pl = fresh('eject', PRO)
    a1 = feed(pl, [D(4100, 'r1', 'h', 1)])
    v = dict(p.vars)
    check(not a1 and v.get('tab_monitor_focus_loss_count') == 1 and v.get('tab_monitor_flag') == 'warned',
          f'remove: the 1st hidden loss warns (count 1, flag warned) ({a1})')
    a2 = feed(pl, [D(9100, 'r2', 'h', 2)])
    v = dict(p.vars)
    check(a2 == [{'trig': 'tab', 'action': 'disqualified'}] and v.get('tab_monitor_disqualified') is True
          and v.get('exit_code') == common.EXIT_CODES['tab_monitor'] == -3,
          f'remove: the 2nd removes, exit -3, the browser is told ({a2})')
    check(['tab', 'remove', 'disqualified'] in tevents(p), f'the decision is a T event in the stream ({tevents(p)})')
    a3 = feed(pl, [D(9100, 'r2', 'h', 2)])
    check(dict(p.vars).get('tab_monitor_focus_loss_count') == 2, 'a resent batch is not counted twice')

    p, pl = fresh('eject', dict(PRO, trigger_tab='warn'))
    for i in range(4):
        feed(pl, [D(5000 * (i + 1), f'w{i}', 'h', i + 1)])
    v = dict(p.vars)
    check(v.get('tab_monitor_focus_loss_count') == 4 and not v.get('tab_monitor_disqualified')
          and v.get('exit_code') == 0 and v.get('tab_monitor_flag') == 'warned',
          f"warn: 4 losses over a max of 2 are counted and warned, nobody removed ({v.get('tab_monitor_focus_loss_count')})")

    p, pl = fresh('eject', dict(PRO, tab_record_only=True))
    for i in range(3):
        feed(pl, [D(5000 * (i + 1), f'o{i}', 'h', i + 1)])
    v = dict(p.vars)
    check(v.get('tab_observed_count') == 3 and not v.get('tab_monitor_focus_loss_count')
          and v.get('tab_monitor_flag') == 'observed' and v.get('exit_code') == 0,
          'record (tab_record_only): observed, never the removal counter, nobody removed')
    p, pl = fresh('eject', PRO, agreed=False)
    for i in range(3):
        feed(pl, [D(5000 * (i + 1), f'u{i}', 'h', i + 1)])
    v = dict(p.vars)
    check(v.get('tab_observed_count') == 3 and v.get('exit_code') == 0,
          'unarmed (no agreement stamp): evaluated at record, the verdict columns filled, nobody removed')
    p, pl = fresh('outro', PRO)
    for i in range(3):
        feed(pl, [D(5000 * (i + 1), f'q{i}', 'h', i + 1)])
    v = dict(p.vars)
    check(v.get('tab_monitor_focus_loss_count_outro') == 3 and v.get('exit_code') == 0,
          'outro: its own counter, never removes')

    section('D. only a hidden tab is a tab violation; the side-panel trigger')
    p, pl = fresh('eject', PRO)
    acts = feed(pl, [[100, 'B'], D(4100, 'b1', 'b', 0), [4500, 'F'],
                     [5000, 'B'], D(9000, 'b2', 'b', 0), [9500, 'F']])
    v = dict(p.vars)
    check(not acts and not v.get('tab_monitor_focus_loss_count') and not v.get('tab_monitor_focus_event_ids')
          and v.get('exit_code') == 0,
          'two visible-tab focus losses past the threshold: NOT tab violations (nothing counted, nobody removed)')
    check(v.get('screen_side_panel_count') == 2 and tevents(p).count(['side_panel', 'record', 'recorded']) == 2,
          f"they feed the side-panel trigger, record-only ({v.get('screen_side_panel_count')}, {tevents(p)})")
    feed(pl, [D(12000, 'h1', 'h', 1)])
    check(dict(p.vars).get('tab_monitor_focus_loss_count') == 1 and dict(p.vars).get('screen_tab_count') == 1,
          'a hidden tab past the threshold is one (tab_monitor and screen_tab_count)')
    feed(pl, [D(18000, 'h2', 'h', 1, 'm')])
    check(dict(p.vars).get('tab_monitor_focus_loss_count') == 1 and ['tab', 'remove', 'modal_open'] in tevents(p),
          'a hidden departure while the warning modal was open is not counted (logged modal_open)')
    p, pl = fresh('before', PRO, agreed=False)
    feed(pl, [D(4100, 'bf1', 'h', 0)], live=aidetection_hooks.before_live)
    v = dict(p.vars)
    check(not v.get('tab_monitor_focus_loss_count') and not v.get('tab_observed_count')
          and v.get('screen_tab_count') == 1,
          'a hidden tab on a `before` page: no legacy column, but screen_tab_count (what would have fired)')

    section('E. the lab: nothing armed, everything recorded, nobody removed')
    p, pl = fresh('eject', dict(LAB, trigger_tab='remove', ai_agent_marker='exclude'))
    acts = []
    for i in range(4):
        acts += feed(pl, [D(5000 * (i + 1), f'l{i}', 'h', i + 1)])
    acts += feed(pl, [[0, 'L', {'t0': 1}], [100, 'MS', 'am-l1', 'claude_icon', 100]])
    v = dict(p.vars)
    check(v.get('tab_observed_count') == 4 and not v.get('tab_monitor_focus_loss_count')
          and v.get('exit_code') == 0 and not v.get('agent_marker_disqualified'),
          f'lab misconfigured (remove + exclude): 4 tab losses observed, a marker showing recorded, nobody removed ({acts})')
    check(all(a.get('action') != 'disqualified' for a in acts), 'no disqualify ever reaches the lab browser')
    cc = triggers.client_config(pl, 'eject')
    check(cc['tab']['ui'] is False and (cc.get('ai_marker') or {}).get('ui') is False,
          f"lab: the browser may show nothing ({cc['tab']}, {cc.get('ai_marker', {}).get('ui')})")

    section('F. the AI-panel marker on the stream')

    def showings(pl, n, prefix):
        out = []
        for i in range(n):
            out += feed(pl, [[0, 'L', {'t0': 1000}], [200 * i + 1, 'MS', f'{prefix}{i}', 'claude_icon', 5]])
            out += feed(pl, [[200 * i + 100, 'MC', f'{prefix}{i}', 'claude_icon', 50]])
        return [a['action'] for a in out if a.get('phase') == 'shown']

    p, pl = fresh('intro', dict(PRO, ai_agent_marker='remove'))
    got = showings(pl, 2, 'mr')
    v = dict(p.vars)
    check(got == ['warned', 'disqualified'] and v.get('exit_code') == -9 and v.get('agent_marker_disqualified'),
          f'remove: warned, then the 2nd showing removes (-9) ({got})')
    log = v.get('agent_marker_log') or []
    check(log and log[0].get('client_t') == 1001 and log[0].get('page') == 'instructing',
          f"the log keeps its old shape (client_t = load t0 + t, the server's page) ({log[:1]})")
    p, pl = fresh('intro', dict(PRO, ai_agent_marker='warn'))
    got = showings(pl, 3, 'mw')
    check(got == ['warned'] * 3 and dict(p.vars).get('exit_code') == 0,
          f'warn: warns every showing, never removes ({got})')
    p, pl = fresh('intro', dict(PRO, ai_agent_marker='exclude'))
    got = showings(pl, 1, 'mx')
    check(got == ['disqualified'] and dict(p.vars).get('exit_code') == -9, f"'exclude': the 1st removes ({got})")
    p, pl = fresh('before', dict(PRO, ai_agent_marker='exclude'), agreed=False)
    out = feed(pl, [[0, 'L', {'t0': 1}], [5, 'MS', 'mb1', 'claude_icon', 5]], live=aidetection_hooks.before_live)
    log = dict(p.vars).get('agent_marker_log') or []
    check(log and log[-1].get('mode') == 'pre_agreement' and not log[-1].get('counted')
          and dict(p.vars).get('exit_code') == 0,
          'before the agreement: evaluated unarmed (pre_agreement, not counted, never removes)')
    p, pl = fresh('intro', dict(PRO, ai_agent_marker='off'))
    feed(pl, [[0, 'L', {'t0': 1}], [5, 'MS', 'mo1', 'claude_icon', 5]])
    v = dict(p.vars)
    check(not v.get('agent_marker_log') and any(e[1] == 'MS' for r in (v.get('screen_log') or {}).values()
                                                for e in r['ev']),
          'off: not evaluated (no marker log), but the stream still records the showing')

    section('G. what the browser may show')
    for page, config, agreed, tab_ui, ai_ui in (
            ('eject', dict(PRO, ai_agent_marker='remove'), True, True, True),
            ('eject', dict(PRO, ai_agent_marker='warn', trigger_tab='warn'), True, True, True),
            ('eject', dict(PRO, ai_agent_marker='record', tab_record_only=True), True, False, False),
            ('eject', dict(PRO, ai_agent_marker='remove'), False, False, True),
            ('outro', dict(PRO, ai_agent_marker='remove'), True, False, False),
            ('before', dict(PRO, ai_agent_marker='remove'), False, False, False)):
        p, pl = fresh(page, config, agreed)
        cc = triggers.client_config(pl, 'eject' if page != 'outro' and page != 'before' else page)
        check(cc['tab']['ui'] is tab_ui and bool((cc.get('ai_marker') or {}).get('ui')) is ai_ui,
              f"{page}, agreed={agreed}, tab {triggers.levels(config)['tab']}, marker "
              f"{config['ai_agent_marker']}: tab UI {tab_ui}, marker UI {ai_ui} "
              f"({cc['tab']['ui']}, {(cc.get('ai_marker') or {}).get('ui')})")

    print('\n=== SUMMARY ===')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        sys.exit(1)
    print('ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
