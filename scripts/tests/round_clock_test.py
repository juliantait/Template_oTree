"""THE SERVER-SIDE ROUND CLOCK over real HTTP and the real live socket
(core/page_clock.py, main.GameStart; .claude/decisions/task_and_treatments.md,
"The server-side round clock").

Boots oTree in-process (otree_inprocess) and drives real pages: GET/POST
through oTree's ASGI app and the page's own live websocket. Time is
simulated by moving the stored start back in main.Player.round_clock_json,
never by sleeping 2 minutes.

  U  the pure logic (first message wins, the second-serve fallback, server
     time-outs, the submit grace, an early time-out claim not believed);
  A  a first serve stamps NO start (the clock waits for the page to be shown)
     and renders the full time; the start message stamps it once;
  B  a reload continues the clock (js_vars state 'running', the time used,
     resumed, the server-rendered time left), counts the reload, and an
     in-time submit stores the value with round_clock_timed_out 0;
  C  reopened after the time ran out: closed on the server as a time-out at
     that serve (state 'over'), and the submitted slider is NOT stored (empty,
     paid 0) with round_clock_timed_out 1;
  D  the fallback: a reload with no start message takes the FIRST serve;
  E  a late submit with no reload (a blocked countdown) is closed at submit;
     an on-page time-out (flag 1 at the limit) keeps the value placed in time;
     a time-out claim with time left is not believed;
  F  a stale tab (another page index) cannot start the clock;
  G  the monitor still works through the wrapped live_method and js_vars;
  H  untimed (round_time_limit_s = 0): no countdown, no hidden field, no
     script, nothing stored; a session frozen before the key is timed by
     the shipped default;
  N  the no-JS submit (hidden field empty, nothing ever sent) still passes.

Run: python scripts/tests/round_clock_test.py     (no server needed)
Exit 0 = all checks passed.
"""
import json
import os
import re
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

from otree_inprocess import boot, path_of, page_name_of  # noqa: E402

ot = boot(production=True)          # MUST come before any app import

from core import common, page_clock as pc  # noqa: E402
import main  # noqa: E402

_failures = []
_SOCKET_RE = re.compile(r'id="otree-live"[^>]*data-socket-url="([^"]+)"')
_JSVARS_RE = re.compile(r'var js_vars = (\{.*?\});\s*</script>', re.S)


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def payload_for(page, quiz_answers):
    return {
        'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                    'participant_id_url': ''},
        'ConfirmProlificID': {'participant_id_external': 'PROLIFICTEST01'},
        'instructing': {},
        'quiz': dict(quiz_answers),
        'TabMonitorAgree': {},
    }.get(page, {})


def to_game(client, code, quiz, max_steps=60):
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True)
    for _ in range(max_steps):
        page = page_name_of(path_of(resp))
        if page == 'GameStart' or page is None:
            return resp
        resp = client.post(path_of(resp), data=payload_for(page, quiz), allow_redirects=True)
    return resp


def js_vars_of(html):
    m = _JSVARS_RE.search(html or '')
    return json.loads(m.group(1)) if m else {}


def socket_url(html):
    m = _SOCKET_RE.search(html or '')
    return m.group(1).replace('&amp;', '&') if m else None


def ws_send(client, url, msgs):
    with client.websocket_connect(url) as ws:
        for m in msgs:
            ws.send_json(m)
        time.sleep(0.3)


def row(code, rnd=1):
    from otree.database import DBSession
    from otree.models import Participant
    s = DBSession()
    try:
        part = s.query(Participant).filter_by(code=code).one()
        pl = s.query(main.Player).filter_by(participant_id=part.id, round_number=rnd).one()
        out = {c: pl.field_maybe_none(c) for c in (
            'round_clock_json', 'round_clock_reloads', 'round_clock_timed_out',
            'slider_payoff_points', 'round_payoff')}
        out['vars'] = dict(part.vars)
        return out
    finally:
        s.close()


def state(code, rnd=1):
    raw = row(code, rnd)['round_clock_json']
    return (json.loads(raw)['pages'].get('GameStart') or {}) if raw else {}


def shift(code, seconds, rnd=1, keys=('start', 'served')):
    """Move the stored start (and first serve) `seconds` into the past."""
    from otree.database import DBSession
    from otree.models import Participant
    s = DBSession()
    try:
        part = s.query(Participant).filter_by(code=code).one()
        pl = s.query(main.Player).filter_by(participant_id=part.id, round_number=rnd).one()
        d = json.loads(pl.round_clock_json)
        st = d['pages']['GameStart']
        for k in keys:
            if st.get(k) is not None:
                st[k] = st[k] - seconds
        pl.round_clock_json = json.dumps(d)
        s.commit()
    finally:
        s.close()


def wait_for(pred, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return True
        except Exception:
            pass
        time.sleep(0.05)
    return False


def submit(client, resp, slider, flag=''):
    return client.post(path_of(resp), data={'slider_payoff_points': slider, 'client_ms': '',
                                            'round_clock_timed_out': flag},
                       allow_redirects=True)


def unit():
    section('U. the pure logic')
    st = pc.new_page_state(120)
    check(pc.note_serve(st, now=1000) is False and st['start'] is None,
          'first serve: not a reload, NO start stamped')
    check(pc.apply_start(st, {}, now=1003) and st['start'] == 1003 and st['src'] == 'client',
          'the start message stamps the start (src client)')
    check(not pc.apply_start(st, {}, now=1050) and st['start'] == 1003,
          'a second start is ignored (first wins)')
    s = pc.status(st, 120, now=1063)
    check(s['state'] == 'running' and abs(s['elapsed'] - 60) < 1e-6, f'60 s used ({s})')
    check(pc.note_serve(st, now=1064) and st['reloads'] == 1, 'second serve = reload')
    check(not pc.close_if_expired(st, 120, now=1100), 'not expired at 97 s: still open')
    check(pc.close_if_expired(st, 120, now=1200) and st['end'] == 1123 and st['server_timeout'] == 1,
          'expired: closed at start + limit, server_timeout')
    check(pc.finish_state(st, 120, False, now=1300) == (1, 1), 'submit after a server close: time-out')

    st = pc.new_page_state(120)
    pc.note_serve(st, now=2000)
    pc.note_serve(st, now=2040)
    check(st['start'] == 2000 and st['src'] == 'served',
          'FALLBACK: a reload without a start message takes the first serve')

    st = pc.new_page_state(120)
    pc.note_serve(st, now=0)
    pc.apply_start(st, {}, now=10)
    check(pc.finish_state(dict(st), 120, True, now=10 + 121) == (1, 0),
          'on-page time-out (flag at the limit, within the grace): time-out, not a server one')
    check(pc.finish_state(dict(st), 120, False, now=10 + 120 + pc.GRACE_S + 1) == (1, 1),
          'submit beyond limit + grace: closed by the server at submit')
    early = dict(st)
    check(pc.finish_state(early, 120, True, now=10 + 30) == (0, 0)
          and early['events'][-1]['ev'] == 'early_claim',
          'a time-out claim with 90 s left is not believed (early_claim logged)')
    st = pc.new_page_state(120)
    pc.note_serve(st, now=0)
    check(pc.finish_state(st, 120, False, now=500) == (0, 0) and st['secs'] is None,
          'never started (no JS): untimed, never a time-out')


def main_test():
    from quiz_answers import CORRECT
    quiz = dict(CORRECT)
    unit()
    sess = ot.create_session('test', num_participants=8,
                             modified_session_config_fields={'tab_monitor': True,
                                                             'tab_monitor_max_violations': 9})
    codes = ot.participant_codes(sess)
    limit = int(common.cfg(sess.config, 'round_time_limit_s'))
    check(limit == 120, f'the shipped default is 120 s ({limit})')

    section('A. first serve: no start until the page is shown; the start stamps once')
    c = ot.client()
    resp = to_game(c, codes[0], quiz)
    html = resp.text
    jv = js_vars_of(html).get('page_clock') or {}
    check(page_name_of(path_of(resp)) == 'GameStart', 'reached the task page')
    check(jv.get('on') is True and jv.get('state') == 'fresh' and jv.get('limit') == 120,
          f'js_vars.page_clock: on, fresh, limit 120 ({jv})')
    check(jv.get('noteMs') == 5000, f'the reload note closes after 5 s by default ({jv.get("noteMs")})')
    st = state(codes[0])
    check(st.get('serves') == 1 and st.get('served') and st.get('start') is None,
          f'the serve is counted and NO start is stamped by serving ({st})')
    check('round-topbar"' in html and 'Round 1 of 3' in html, 'the top bar names the round')
    check('id="round-timer-clock">2:00<' in html, 'the countdown is server-rendered at the full 2:00')
    check('Time left' in html, 'the timer is labelled "Time left"')
    check('page_clock.js' in html and 'id="round_clock_timed_out"' in html,
          'the clock script and its hidden time-out field are on the page')
    visible = re.sub(r'<[^>]+>', ' ', re.sub(r'<script.*?</script>|<!--.*?-->', ' ', html, flags=re.S)).lower()
    check('time left' in visible and 'runs out' not in visible and 'time-out' not in visible
          and 'time out' not in visible,
          'no "what happens if time runs out" warning on the round (visible text)')
    url = socket_url(html)
    check(bool(url), 'the page has a live socket')
    ws_send(c, url, [{'type': 'page_clock', 'ev': 'start', 'page_index': jv.get('pageIndex'),
                      'clock_start': time.time(), 'load_to_clock': 420}])
    check(wait_for(lambda: state(codes[0]).get('start') is not None), 'the start message stamps the start')
    st = state(codes[0])
    check(st.get('src') == 'client' and st.get('load_to_clock') == 420,
          f'src client, the load-to-clock time recorded ({st.get("src")}, {st.get("load_to_clock")})')
    first = st['start']
    ws_send(c, url, [{'type': 'page_clock', 'ev': 'start', 'page_index': jv.get('pageIndex')}])
    check(state(codes[0]).get('start') == first, 'a second start message changes nothing')

    section('B. a reload continues the clock and shows the note; an in-time submit')
    shift(codes[0], 30)
    resp = c.get(path_of(resp))
    jv = js_vars_of(resp.text).get('page_clock') or {}
    check(jv.get('state') == 'running' and jv.get('resumed') is True
          and 29.5 <= (jv.get('elapsed') or 0) <= 32,
          f'reload: running, resumed, ~30 s used ({jv.get("state")}, {jv.get("elapsed")})')
    check(jv.get('noteText') == 'You already opened this round. The clock kept running.',
          f'the note text ({jv.get("noteText")!r})')
    check(re.search(r'id="round-timer-clock">1:(29|30)<', resp.text) is not None,
          'the reloaded page renders the time LEFT (1:30), not a fresh 2:00')
    r = row(codes[0])
    check(r['round_clock_reloads'] == 1, f'round_clock_reloads = 1 ({r["round_clock_reloads"]})')
    resp = submit(c, resp, '40')
    r = row(codes[0])
    check(page_name_of(path_of(resp)) == 'payoff', 'the in-time submit moved on')
    check(r['round_clock_timed_out'] == 0 and r['slider_payoff_points'] == 40,
          f'in time: timed_out 0, the value stored ({r["round_clock_timed_out"]}, {r["slider_payoff_points"]})')
    st = state(codes[0])
    check(st.get('end') and 29 <= (st.get('secs') or 0) <= 40, f'end and secs recorded ({st.get("secs")})')

    section('C. reopened after the time ran out: a server time-out, the value not stored')
    c2 = ot.client()
    resp = to_game(c2, codes[1], quiz)
    jv = js_vars_of(resp.text)['page_clock']
    ws_send(c2, socket_url(resp.text), [{'type': 'page_clock', 'ev': 'start', 'page_index': jv['pageIndex']}])
    wait_for(lambda: state(codes[1]).get('start') is not None)
    shift(codes[1], 200)
    resp = c2.get(f'/InitializeParticipant/{codes[1]}', allow_redirects=True)   # the link again
    jv = js_vars_of(resp.text).get('page_clock') or {}
    check(page_name_of(path_of(resp)) == 'GameStart', 'the reopened link lands on the same round')
    check(jv.get('state') == 'over' and jv.get('timedOut') is True and jv.get('resumed') is True,
          f'js_vars: over, timed out, resumed ({jv})')
    check(jv.get('noteTimedOut') == ' The time ran out while the page was closed.', 'the time-out sentence')
    check('id="round-timer-clock">0:00<' in resp.text, 'the countdown renders 0:00')
    st = state(codes[1])
    check(st.get('server_timeout') == 1 and st.get('timed_out') == 1
          and abs(st['end'] - (st['start'] + 120)) < 0.01,
          'closed on the server AT THIS SERVE, at start + limit')
    check(any(e.get('ev') == 'server_timeout' for e in st.get('events', [])), 'server_timeout logged')
    resp = submit(c2, resp, '77')
    r = row(codes[1])
    check(r['round_clock_timed_out'] == 1, 'stored as a time-out (round_clock_timed_out 1)')
    check(r['slider_payoff_points'] is None and float(r['round_payoff']) == 0,
          f'the value posted after the time is NOT stored (slider {r["slider_payoff_points"]}, '
          f'payoff {r["round_payoff"]})')

    section('D. the fallback: a reload with no start message takes the first serve')
    c3 = ot.client()
    resp = to_game(c3, codes[2], quiz)
    shift(codes[2], 50, keys=('served',))
    resp = c3.get(path_of(resp))
    jv = js_vars_of(resp.text)['page_clock']
    st = state(codes[2])
    check(st.get('src') == 'served' and st.get('start') == st.get('served'),
          f'start = the first serve, src served ({st.get("src")})')
    check(jv.get('state') == 'running' and 49.5 <= (jv.get('elapsed') or 0) <= 52 and jv.get('resumed'),
          f'the clock continues from the first serve: ~50 s used ({jv.get("elapsed")})')
    ws_send(c3, socket_url(resp.text), [{'type': 'page_clock', 'ev': 'start', 'page_index': jv['pageIndex']}])
    time.sleep(0.2)
    check(state(codes[2]).get('src') == 'served', 'a late start message does not restart it')

    section('E. enforcement at submit')
    c4 = ot.client()
    resp = to_game(c4, codes[3], quiz)
    jv = js_vars_of(resp.text)['page_clock']
    ws_send(c4, socket_url(resp.text), [{'type': 'page_clock', 'ev': 'start', 'page_index': jv['pageIndex']}])
    wait_for(lambda: state(codes[3]).get('start') is not None)
    shift(codes[3], 130)
    resp = submit(c4, resp, '66')
    r = row(codes[3])
    st = state(codes[3])
    check(r['round_clock_timed_out'] == 1 and st.get('server_timeout') == 1 and r['slider_payoff_points'] is None,
          'a submit 130 s after the start with no reload: closed by the server, value not stored')
    # round 2 of the same participant: an on-page time-out
    resp = c4.post(path_of(resp), data={}, allow_redirects=True)       # payoff -> round 2
    check(page_name_of(path_of(resp)) == 'GameStart' and 'Round 2 of 3' in resp.text, 'round 2')
    jv = js_vars_of(resp.text)['page_clock']
    ws_send(c4, socket_url(resp.text), [{'type': 'page_clock', 'ev': 'start', 'page_index': jv['pageIndex']}])
    wait_for(lambda: state(codes[3], 2).get('start') is not None)
    shift(codes[3], 121, rnd=2)
    resp = submit(c4, resp, '55', flag='1')
    r = row(codes[3], 2)
    st = state(codes[3], 2)
    check(r['round_clock_timed_out'] == 1 and st.get('server_timeout') == 0 and r['slider_payoff_points'] == 55,
          'on-page time-out (flag at the limit): a time-out, the value placed in time counts')
    resp = c4.post(path_of(resp), data={}, allow_redirects=True)       # payoff -> round 3
    jv = js_vars_of(resp.text)['page_clock']
    ws_send(c4, socket_url(resp.text), [{'type': 'page_clock', 'ev': 'start', 'page_index': jv['pageIndex']}])
    wait_for(lambda: state(codes[3], 3).get('start') is not None)
    resp = submit(c4, resp, '12', flag='1')
    r = row(codes[3], 3)
    st = state(codes[3], 3)
    check(r['round_clock_timed_out'] == 0 and r['slider_payoff_points'] == 12
          and any(e.get('ev') == 'early_claim' for e in st.get('events', [])),
          'a time-out claim with time left is not believed (in time, early_claim logged)')

    section('F. a stale tab cannot start the clock')
    c5 = ot.client()
    resp = to_game(c5, codes[4], quiz)
    jv = js_vars_of(resp.text)['page_clock']
    ws_send(c5, socket_url(resp.text), [{'type': 'page_clock', 'ev': 'start',
                                         'page_index': int(jv['pageIndex']) - 2}])
    check(wait_for(lambda: any(e.get('ev') == 'stale' for e in state(codes[4]).get('events', []))),
          'a start from another page index is logged as stale')
    check(state(codes[4]).get('start') is None, '...and stamps nothing')

    section('G. the tab monitor still works through the wrapped bindings')
    _sr = js_vars_of(resp.text).get('SCREENREC') or {}
    check(bool(_sr), 'js_vars still carries the monitor config (spread; the screen recorder since 2026-12-07)')
    # The 'test' config is a LAB session: since 2026-12-07 a lab loss is
    # recorded in tab_observed_count (the trigger engine's lab cap), not in the
    # removal counter. What is under test is that the message is DELEGATED.
    ws_send(c5, socket_url(resp.text), [{'type': 'screenrec', 'pi': _sr.get('pi'), 'load': _sr.get('load'),
                                          'seq': 1, 'ev': [[4100, 'D', 'clock-e1', 4000, 'h', 1]]}])
    check(wait_for(lambda: int(row(codes[4])['vars'].get('tab_observed_count') or 0) == 1),
          'a tab loss on the timed page is still counted (delegated)')

    section('N. the no-JS submit: nothing sent, the hidden field empty')
    resp = submit(c5, resp, '')
    r = row(codes[4])
    check(resp.status_code == 200 and page_name_of(path_of(resp)) == 'payoff',
          'the no-JS submit moves on, no 500')
    check(r['round_clock_timed_out'] == 0 and r['slider_payoff_points'] is None,
          'never started: not a time-out; the empty slider stored empty')

    section('H. untimed, and a session frozen before the key')
    off = ot.create_session('test', num_participants=1,
                            modified_session_config_fields={'round_time_limit_s': 0})
    c6 = ot.client()
    code6 = ot.participant_codes(off)[0]
    resp = to_game(c6, code6, quiz)
    jv = js_vars_of(resp.text).get('page_clock') or {}
    check(jv == {'on': False}, f'js_vars.page_clock is off ({jv})')
    check('Round 1 of 3' in resp.text and 'round-timer' not in resp.text
          and 'page_clock.js' not in resp.text and 'round_clock_timed_out' not in resp.text,
          'untimed: the round label only; no countdown, no script, no hidden field')
    resp = c6.get(path_of(resp))
    resp = submit(c6, resp, '33')
    r = row(code6)
    check(r['round_clock_json'] is None and r['round_clock_timed_out'] is None and r['slider_payoff_points'] == 33,
          'untimed: nothing stored by the clock; the answer stored as usual')

    frozen = ot.create_session('test', num_participants=1)
    removed = ot.strip_config_keys(frozen, ['round_time_limit_s', 'round_clock_note_s'])
    check(sorted(removed) == ['round_clock_note_s', 'round_time_limit_s'], 'simulated a frozen config')
    c7 = ot.client()
    resp = to_game(c7, ot.participant_codes(frozen)[0], quiz)
    jv = js_vars_of(resp.text).get('page_clock') or {}
    check(resp.status_code == 200 and jv.get('on') and jv.get('limit') == 120 and jv.get('noteMs') == 5000,
          'a frozen session gets the shipped defaults through common.cfg (no 500)')

    print()
    if _failures:
        print(f'FAILED: {len(_failures)} check(s)')
        for f in _failures:
            print('  -', f)
        sys.exit(1)
    print('ALL CHECKS PASSED')


if __name__ == '__main__':
    main_test()
