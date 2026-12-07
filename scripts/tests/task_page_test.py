"""MONITORED BY DEFAULT — the page bases really ARM their subclasses (B1).

This file began as the TaskPage test (J2: a task page silently unarmed for
the tab monitor is found in the data, not in a test). The same reasoning now
covers EVERY page after the agreement screen
(participant_tab_monitor.MonitoredPage / OutroMonitoredPage — the 2026-08-13
inversion), so this file proves the
generalised structure:

  1. every page of intro, main and outro IS a MonitoredPage subclass, and the
     bindings ARE the shared implementations (identity, not lookalikes) — the
     ejecting pair on intro/main, the record-only pair on outro;
  2. a FRESH subclass — the next study's page, written with zero wiring — is
     armed by subclassing alone, and the boot-time checker REFUSES a page
     that dodged the rule;
  3. end-to-end through oTree over real HTTP: the QUIZ page (the page the
     whole inversion existed to protect) and a task page both carry the
     monitor config and script; a page before the agreement carries the
     script (shipped via the bundle) but NO config, so it is inert; the
     inherited live_method counts a violation server-side;
  4. THE PHASE ASYMMETRY: the outro handler records into its OWN column
     (tab_monitor_focus_loss_count_outro) and never disqualifies, however many arrive;
     the Results dispatcher serves both message types on one channel;
  5. the documented opt-out (`monitored = False`) disarms all the Python-side
     wiring in one stroke — and an explicit live_method override still works,
     while mere omission still inherits (the original gotcha).

Run: python scripts/tests/task_page_test.py     (boots oTree in-process; no server)
"""
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402  (also puts REPO_ROOT on sys.path)

from otree_inprocess import boot, path_of, page_name_of
import bot_walker

ot = boot(production=True)          # MUST come before any app import

from core import common
from core import participant_tab_monitor


def _jv(html):
    import json as _json
    import re as _re
    m = _re.search(r'var js_vars = (\{.*?\});\s*</script>', html or '', _re.S)
    try:
        return _json.loads(m.group(1)) if m else {}
    except ValueError:
        return {}
import main
import intro
import outro

_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


DESKTOP = {'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                          'AppleWebKit/537.36 (KHTML, like Gecko) '
                          'Chrome/126.0.0.0 Safari/537.36')}


def payload_for(page, quiz_answers):
    return {
        'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                    'participant_id_url': ''},
        'ConfirmProlificID': {'participant_id_external': ''},
        'instructing': {},
        'quiz': dict(quiz_answers),
        'TabMonitorAgree': {},
    }.get(page, {})


def main_test():
    from quiz_answers import CORRECT   # one derivation, from the shipped items
    correct = dict(CORRECT)

    section('1. every post-agreement page inherits the wiring — identity, not copies')
    # The ejecting phase: intro's pages and the task pages.
    for cls in (intro.instructing, intro.quiz, main.GameStart, main.payoff):
        check(issubclass(cls, participant_tab_monitor.MonitoredPage),
              f'{cls.__module__}.{cls.__name__} subclasses MonitoredPage')
        # THE TIMED TASK PAGE (core/page_clock.TimedPage, 2026-12-03) wraps both
        # bindings: its live_method answers the clock's own message type and
        # DELEGATES everything else to the monitor's handler, and its js_vars
        # SPREAD the monitor's. So for GameStart we assert the wrapped inner IS
        # the shared implementation (and section 3 proves the delegation end to
        # end), not identity of the outer function.
        if cls is main.GameStart:
            check(getattr(cls.live_method, '_page_clock_inner', None) is participant_tab_monitor.monitored_live_method,
                  'GameStart.live_method DELEGATES to the monitored live method (clock wrapper)')
            check(getattr(cls.js_vars, '_page_clock_inner', None) is common.monitor_js_vars,
                  'GameStart.js_vars SPREADS common.monitor_js_vars (clock wrapper)')
            continue
        check(cls.live_method is participant_tab_monitor.monitored_live_method,
              f'{cls.__name__}.live_method IS participant_tab_monitor.monitored_live_method '
              f'(live channel, then the ejecting handler; one implementation)')
        # THE QUIZ IS THE ONE SANCTIONED EXCEPTION: it defines its OWN js_vars to
        # add the behaviour-capture TELEMETRY_CONFIG, and the four-pieces rule
        # says such a page must SPREAD common.monitor_js_vars rather than replace
        # it (participant_tab_monitor.py's gotcha). So for the quiz we assert the
        # SPREAD (below), not identity; every other page keeps the identity.
        if cls is intro.quiz:
            continue
        check(cls.js_vars is common.monitor_js_vars,
              f'{cls.__name__}.js_vars IS common.monitor_js_vars')
    # The quiz's own js_vars must still deliver the monitor config unchanged — a
    # page that overrode js_vars and forgot to spread it would silently lose its
    # monitoring. Prove it produces the same monitor config the base would (the
    # screen recorder's SCREENREC since 2026-12-07; its load id is fresh per
    # render, so it is compared without it).
    import types as _types
    _pl = _types.SimpleNamespace(session=_types.SimpleNamespace(
        config={'tab_monitor': True, 'tab_monitor_max_violations': 2,
                'tab_monitor_threshold_ms': 4000, 'tab_monitor_overlay_delay_ms': 400,
                'telemetry_behaviour_capture': True, 'screen_recorder': True,
                'recruitment': 'prolific'}),
        participant=_types.SimpleNamespace(vars={}, _vars={}, _index_in_pages=7,
                                           _current_app_name='intro', _current_page_name='quiz'),
        round_number=1)

    def _no_load(jv):
        sr = dict(jv.get('SCREENREC') or {})
        sr.pop('load', None)
        return sr
    _qv = intro.quiz.js_vars(_pl)
    check(_no_load(_qv) and _no_load(_qv) == _no_load(common.monitor_js_vars(_pl))
          and 'TELEMETRY_CONFIG' in _qv,
          'intro.quiz.js_vars SPREADS the monitor config (it adds TELEMETRY_CONFIG, '
          'never replaces the monitor payload)')
    check(issubclass(main.TaskPage, participant_tab_monitor.MonitoredPage),
          'TaskPage itself subclasses MonitoredPage (generalised, not duplicated)')
    for cls in (main.GameStart, main.payoff):
        check(cls.is_displayed is main.task_page_visible,
              f'{cls.__name__}.is_displayed IS task_page_visible')
    # The record-only phase: the outro pages.
    for cls in (outro.Ended, outro.Demographics, outro.Feedback):
        check(issubclass(cls, participant_tab_monitor.OutroMonitoredPage),
              f'outro.{cls.__name__} subclasses OutroMonitoredPage')
        check(cls.live_method is participant_tab_monitor.outro_live_method,
              f'{cls.__name__}.live_method IS the record-only handler')
        check(cls.js_vars is common.monitor_js_vars_outro,
              f'{cls.__name__}.js_vars IS the record-only js_vars '
              f'(ejects: false reaches the client)')
    # Results overrides the channel — legitimately, because it DELEGATES.
    check(outro.Results.live_method is not participant_tab_monitor.outro_live_method
          and outro.Results.live_method is not None,
          'Results carries its own live_method (the click+monitor dispatcher)'
          ' — delegation proven in section 4')

    section('2. a fresh subclass is armed by subclassing ALONE, and dodging fails the boot')
    class NextStudysPage(main.TaskPage):
        template_name = 'main/game.html'

    check(NextStudysPage.live_method is participant_tab_monitor.monitored_live_method
          and NextStudysPage.js_vars is common.monitor_js_vars
          and NextStudysPage.is_displayed is main.task_page_visible,
          'a subclass with an EMPTY body carries the full wiring — forgetting '
          'is structurally impossible')
    from otree.api import Page
    class Dodger(Page):
        pass
    try:
        participant_tab_monitor.assert_monitored_page_sequence('fake_app', [Dodger])
        check(False, 'the checker REFUSES a plain-Page dodger')
    except TypeError as exc:
        check('monitored' in str(exc),
              'the checker REFUSES a plain-Page dodger, naming the rule')
    for app, seq in (('intro', intro.page_sequence),
                     ('main', main.page_sequence),
                     ('outro', outro.page_sequence)):
        try:
            participant_tab_monitor.assert_monitored_page_sequence(app, seq)
            check(True, f'{app}.page_sequence passes the checker')
        except TypeError as exc:
            check(False, f'{app}.page_sequence passes the checker ({exc})')

    section('3. end-to-end: the bindings reach real served pages')
    sess = ot.create_session('prolific', num_participants=1)
    code = ot.participant_codes(sess)[0]
    client = ot.client()
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True,
                      headers=DESKTOP)
    # The consent page: BEFORE the agreement. The script ships (the bundle is
    # universal) but there is no monitor config, so it is inert by design.
    check(page_name_of(path_of(resp)) == 'welcome', 'entered on the consent page')
    _wj = _jv(resp.text).get('SCREENREC') or {}
    check('aidetection/screenrec.js' in resp.text and _wj,
          'the screen recorder runs on a pre-agreement page (it records everywhere)…')
    check(((_wj.get('trig') or {}).get('tab') or {}).get('ui') is False,
          '…but the tab trigger is NOT armed there: no overlay, no modal, by design')
    quiz_html = None
    for _ in range(30):
        page = page_name_of(path_of(resp))
        if page == 'quiz' and quiz_html is None:
            quiz_html = resp.text
        if page in (None, 'GameStart'):
            break
        # The DOT-BI gate (bucket A, armed on prolific) sits before intro; solve
        # it the server's way so the walk reaches the task page.
        data = (bot_walker.dotbi_payload(code) if page == 'DotBiGate'
                else payload_for(page, correct))
        resp = client.post(path_of(resp), data=data,
                           allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(resp)) == 'GameStart',
          'walked a prolific participant onto the task page')
    _qt = ((_jv(quiz_html or '').get('SCREENREC') or {}).get('trig') or {}).get('tab') or {}
    check(quiz_html is not None
          and 'aidetection/screenrec.js' in quiz_html
          and _qt.get('ui') is True and _qt.get('level') == 'remove',
          'THE QUIZ PAGE carries the monitor config, script and ejecting '
          'phase — the page the inversion existed to protect')
    html = resp.text
    _tt = ((_jv(html).get('SCREENREC') or {}).get('trig') or {}).get('tab') or {}
    check('aidetection/screenrec.js' in html and _tt,
          'the served task page carries the monitor config and script')
    check(_tt.get('max') == 2 and (_jv(html).get('SCREENREC') or {}).get('thr') == 4000,
          'the config in the page carries the configured thresholds '
          '(common.monitor_js_vars ran)')
    # The task page states the round in the ROUND TOP BAR since 2026-12-03
    # (round_topbar.html, with the server-side clock); the payoff page keeps the
    # progress strip. Both read task_template_vars' numbers.
    check('round-topbar"' in html and 'Round 1 of ' in html,
          'the round top bar rendered with the round of the total (task_template_vars '
          'delivered its numbers)')
    from otree.database import DBSession
    from otree.models import Participant
    from otree.common import get_models_module
    s = DBSession()
    try:
        p = s.query(Participant).filter_by(code=code).one()
        MainPlayer = get_models_module('main').Player
        pl = (s.query(MainPlayer)
              .filter(MainPlayer.participant_id == p.id,
                      MainPlayer.round_number == 1).one())
        main.GameStart.live_method(pl, {'type': 'focus_loss', 'event_id': 'e1'})
        s.commit()
        count = p.vars.get('tab_monitor_focus_loss_count')
        check(count == 1,
              f'the inherited live_method counts a violation server-side '
              f'(tab_monitor_focus_loss_count={count})')

        section('4. the phase asymmetry: outro records, never ejects')
        OutroPlayer = get_models_module('outro').Player
        opl = (s.query(OutroPlayer)
               .filter(OutroPlayer.participant_id == p.id).one())
        max_v = int(sess.config['tab_monitor_max_violations'])
        rets = []
        for i in range(max_v + 2):     # well past the ejection threshold
            rets.append(outro.Ended.live_method(
                opl, {'type': 'focus_loss', 'event_id': f'o{i}'}))
        s.commit()
        check(p.vars.get('tab_monitor_focus_loss_count_outro') == max_v + 2,
              f'outro violations land in their OWN column '
              f'(tab_monitor_focus_loss_count_outro={p.vars.get("tab_monitor_focus_loss_count_outro")})')
        check(p.vars.get('tab_monitor_focus_loss_count') == 1,
              'the ejecting-phase count is untouched by outro violations — '
              'an analyst can tell the phases apart')
        check(not p.vars.get('tab_monitor_disqualified')
              and p.vars.get('exit_code') != common.EXIT_CODES['tab_monitor'],
              f'{max_v + 2} outro violations (threshold {max_v}) disqualify '
              f'NOBODY and never touch the exit code')
        check(all(r is None for r in rets),
              'the record-only handler never broadcasts a disqualification')
        # The Results dispatcher: one channel, two message types.
        outro.Results.live_method(
            opl, {'type': 'focus_loss', 'event_id': 'r1'})
        s.commit()
        check(p.vars.get('tab_monitor_focus_loss_count_outro') == max_v + 3,
              'Results DELEGATES focus messages to the record-only handler '
              '(the one-live_method-per-page dispatcher)')
        outro.Results.live_method(opl, {'type': 'prolific_return_click'})
        s.commit()
        stamps = p.vars.get('stage_timestamps') or {}
        check(common.STAGE_PROLIFIC_RETURN_CLICKED in stamps,
              '…and still stamps the return click on the same channel')
        # The event-id dedup is SHARED across phases: a replayed id counts once.
        outro.Ended.live_method(opl, {'type': 'focus_loss', 'event_id': 'e1'})
        s.commit()
        check(p.vars.get('tab_monitor_focus_loss_count_outro') == max_v + 3,
              'an event id already counted in the ejecting phase cannot be '
              'counted again in the outro (shared dedup)')
        # The client is TOLD its phase: the outro's js_vars say ejects: false
        # (no overlay, no threatening modal — see tab_monitor.js), the
        # task's say true.
        check(outro.Ended.js_vars(opl)['SCREENREC']['trig']['tab']['ui'] is False,
              "an outro page's js_vars carry tab ui: false — the client shows "
              'no overlay and no warning modal in the record-only phase')
        check(main.GameStart.js_vars(pl)['SCREENREC']['trig']['tab']['ui'] is True,
              "…and a task page's carry ui: true")
    finally:
        s.close()

    section('5. the documented opt-out — one explicit switch, not omission')
    class OptedOut(participant_tab_monitor.MonitoredPage):
        monitored = False

    check(OptedOut.live_method is None,
          '`monitored = False` unbinds the live handler')
    check(OptedOut.js_vars is participant_tab_monitor.unmonitored_js_vars,
          '…and swaps js_vars for the empty builder — CALLABLE, never None '
          '(oTree calls js_vars at render, so None would be a 500)')
    class OwnFeature(participant_tab_monitor.MonitoredPage):
        monitored = False
        @staticmethod
        def live_method(player, data):
            return 'mine'
    check(OwnFeature.live_method is not None,
          'an opted-out page keeps its OWN (non-monitor) live feature')
    class Unmonitored(main.TaskPage):
        live_method = None
    check(Unmonitored.live_method is None,
          'an EXPLICIT live_method override still unbinds (the original escape)')
    class Forgot(main.TaskPage):
        pass
    check(Forgot.live_method is participant_tab_monitor.monitored_live_method,
          '…and mere omission does NOT unbind — it inherits, which is the '
          'gotcha the docstrings warn about')

    print(f'\n{"FAILED: " + str(len(_failures)) + " check(s)" if _failures else "ALL CHECKS PASSED"}')
    for f in _failures:
        print(f'  - {f}')
    sys.exit(1 if _failures else 0)


if __name__ == '__main__':
    main_test()
