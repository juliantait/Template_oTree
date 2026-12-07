"""STALE TABS IN THE TAB MONITOR over real HTTP and the real live socket
(core/participant_tab_monitor.drop_stale, common._monitor_js_vars,
_static/global/js/tab_monitor.js; .claude/decisions/screening_and_integrity.md,
"A stale tab's focus loss is not counted").

oTree routes a live message by page CLASS NAME only, so a tab left open on an
earlier page of the same class reaches the participant's current row. The
monitor now tells such a tab apart by the page index it was rendered at.

  A  a monitored page carries its page index in TAB_MONITOR_CONFIG, equal to
     the participant's current index;
  B  the ejecting phase: a focus loss naming ANOTHER index is not counted and
     is logged in participant_extra['tab_monitor_stale']; one naming the
     current index counts; one with NO index (an old cached script) counts;
  C  a stale report can never disqualify, however many arrive;
  D  the record-only outro: a stale report is not recorded in the outro count
     either, the current one is;
  E  the stale-tab log is capped and keeps its first entry.

The browser half (tab_monitor.js really sends page_index) is
scripts/tests/tab_monitor_stale_browser_check.py.

Run: python scripts/tests/tab_monitor_stale_test.py     (no server needed)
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

from main_contract import task_page_submits  # noqa: E402
from quiz_answers import CORRECT  # noqa: E402
from core import participant_tab_monitor as ptm  # noqa: E402

_failures = []
_SOCKET_RE = re.compile(r'id="otree-live"[^>]*data-socket-url="([^"]+)"')
_JSVARS_RE = re.compile(r'var js_vars = (\{.*?\});\s*</script>', re.S)
DESKTOP = {'user-agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')}
OUTRO_PAGES = {'Feedback', 'Demographics', 'Results', 'Ended'}


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def payload_for(page):
    return {
        'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                    'participant_id_url': ''},
        'quiz': dict(CORRECT),
        **task_page_submits(),
    }.get(page, {})


def walk_to(client, code, stop, max_steps=80):
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    for _ in range(max_steps):
        page = page_name_of(path_of(resp))
        if page is None or stop(page):
            return resp
        resp = client.post(path_of(resp), data=payload_for(page), allow_redirects=True, headers=DESKTOP)
    return resp


def socket_url(html):
    m = _SOCKET_RE.search(html or '')
    return m.group(1).replace('&amp;', '&') if m else None


def js_vars_of(html):
    m = _JSVARS_RE.search(html or '')
    return json.loads(m.group(1)) if m else {}


def index_of(code):
    from otree.database import DBSession
    from otree.models import Participant
    s = DBSession()
    try:
        return s.query(Participant).filter_by(code=code).one()._index_in_pages
    finally:
        s.close()


def send(client, url, msgs):
    with client.websocket_connect(url) as ws:
        for m in msgs:
            ws.send_json(m)
        time.sleep(0.4)


def counts(code):
    v = ot.participant_vars(code)
    return (int(v.get('tab_monitor_focus_loss_count') or 0),
            int(v.get('tab_monitor_focus_loss_count_outro') or 0),
            list((v.get('participant_extra') or {}).get('tab_monitor_stale') or []),
            v)


def focus(eid, index=None, with_index=True):
    m = {'type': 'focus_loss', 'event_id': eid, 'count': 1, 'timestamp': 1}
    if with_index:
        m['page_index'] = index
    return m


def main_test():
    client = ot.client()
    # recruitment 'prolific': this suite tests the ENFORCING counter, and a lab
    # session never enforces since 2026-12-07 (aidetection/triggers.py lab cap: the
    # lab tab monitor records only, in tab_observed_*).
    sess = ot.create_session('test', num_participants=3, modified_session_config_fields={
        'tab_monitor': True, 'tab_monitor_max_violations': 3, 'recruitment': 'prolific'})
    codes = ot.participant_codes(sess)

    section('A. the page carries its own index')
    resp = walk_to(client, codes[0], lambda p: p == 'instructing')
    cfg = js_vars_of(resp.text).get('SCREENREC') or {}
    now = index_of(codes[0])
    check(cfg.get('pi') == now, f'SCREENREC.pi {cfg.get("pi")} == current index {now} (the screen recorder, 2026-12-07)')
    url = socket_url(resp.text)

    section('B. ejecting phase: stale not counted (logged), current and index-less counted')
    send(client, url, [focus('s1', now - 1)])
    c, _, stale, _ = counts(codes[0])
    check(c == 0, f'a report naming another index is NOT counted (count {c})')
    check(len(stale) == 1 and stale[0].get('sent_index') == now - 1 and stale[0].get('current_index') == now,
          f'and it is logged in participant_extra.tab_monitor_stale ({stale})')
    check(stale and stale[0].get('page') == 'instructing', 'the log names the SERVER\'s current page')
    send(client, url, [focus('c1', now)])
    c, _, stale, _ = counts(codes[0])
    check(c == 1 and len(stale) == 1, f'a report naming the current index counts (count {c})')
    send(client, url, [focus('n1', with_index=False)])
    c, _, _, _ = counts(codes[0])
    check(c == 2, f'a report with no index (old cached script) counts as before (count {c})')
    # the screen recorder's own message: a hidden-tab departure (D, k 'h') in a
    # batch from a stale tab is logged, never counted; from this page it counts
    send(client, url, [{'type': 'screenrec', 'pi': now - 1, 'load': 'stale-L', 'seq': 1,
                        'ev': [[4100, 'D', 'sd1', 4000, 'h', 3]]}])
    c, _, stale, _ = counts(codes[0])
    check(c == 2 and len(stale) == 2 and stale[-1].get('event_id') == 'sd1',
          f'a stream D event from a stale tab: logged, not counted (count {c}, logged {len(stale)})')
    send(client, url, [{'type': 'screenrec', 'pi': now, 'load': cfg.get('load'), 'seq': 1,
                        'ev': [[4100, 'D', 'cd1', 4000, 'h', 3]]}])
    c, _, _, v = counts(codes[0])
    check(c == 3 and v.get('tab_monitor_disqualified') is True,
          f'a stream D event from this page counts (count {c}; the 3rd removes, threshold 3)')

    section('C. stale reports can never disqualify')
    resp = walk_to(client, codes[1], lambda p: p == 'instructing')
    now1 = index_of(codes[1])
    url1 = socket_url(resp.text)
    send(client, url1, [focus(f'st{i}', now1 - 2) for i in range(6)])
    c, _, stale, v = counts(codes[1])
    check(c == 0 and not v.get('tab_monitor_disqualified') and v.get('exit_code') == 0,
          f'six stale reports over a threshold of 3: count {c}, not disqualified, exit {v.get("exit_code")}')
    check(len(stale) == 6, f'all six logged ({len(stale)})')

    section('D. record-only outro: a stale report is not recorded either')
    resp = walk_to(client, codes[2], lambda p: p in OUTRO_PAGES)
    page = page_name_of(path_of(resp))
    now2 = index_of(codes[2])
    url2 = socket_url(resp.text)
    check(page in OUTRO_PAGES and url2 is not None, f'on an outro page with a live socket ({page})')
    cfg2 = js_vars_of(resp.text).get('SCREENREC') or {}
    check(cfg2.get('pi') == now2 and ((cfg2.get('trig') or {}).get('tab') or {}).get('ui') is False,
          f'the outro page carries its index too, record-only ({cfg2.get("pi")}, {cfg2.get("trig")})')
    send(client, url2, [focus('os1', now2 - 1)])
    _, co, stale, _ = counts(codes[2])
    check(co == 0 and len(stale) == 1, f'stale: outro count {co}, logged {len(stale)}')
    send(client, url2, [focus('oc1', now2)])
    _, co, _, _ = counts(codes[2])
    check(co == 1, f'current: recorded in the outro count ({co})')

    section('E. the log is capped and keeps its first entry')
    import types
    # extra_set mutates the participant_extra dict in place, so a plain
    # namespace with a vars dict stands in for the participant here.
    part = types.SimpleNamespace(vars={'participant_extra': {'seed': 1}}, _index_in_pages=9,
                                 _current_page_name='X')
    P = types.SimpleNamespace(participant=part)
    for i in range(ptm._STALE_MAX + 7):
        ptm.drop_stale(P, focus(f'cap{i}', 1))
    log = part.vars['participant_extra'][ptm.STALE_LOG_KEY]
    check(len(log) == ptm._STALE_MAX, f'capped at {ptm._STALE_MAX} ({len(log)})')
    check(log[0]['event_id'] == 'cap0' and log[-1]['event_id'] == f'cap{ptm._STALE_MAX + 6}',
          'the first entry is kept, the newest are kept')
    check(ptm.drop_stale(P, {'type': 'other', 'page_index': 1}) is False,
          'only focus_loss messages are dropped (other types pass through)')


if __name__ == '__main__':
    main_test()
    print()
    if _failures:
        print(f'FAILED: {len(_failures)} check(s)')
        for f in _failures:
            print('  -', f)
        sys.exit(1)
    print('ALL CHECKS PASSED')
