"""AI DETECTION, iteration 1 (aidetection/, ported from the Experts study
2026-12-06): every module OFF by default, and each one doing its job when on.

Boots oTree in-process (otree_inprocess) in PRODUCTION mode and drives real
pages: GET/POST through oTree's ASGI app, and the page's own live websocket
for the messages the browser scripts send.

  A  config: every switch ships OFF; preset() refuses a typo; the boot check
     refuses an unknown page name; -9 is in EXIT_CODES / EXIT_CODE_META.
  B  OFF (a plain prolific session): no page carries the note, the line, a
     script or the watcher config; an 'agent_marker' and a 'pagewatch' message
     are ignored; the beacon stores nothing; no aidetection field is written;
     AISelfReport is skipped. (Absence paired with C-H's presence.)
  C  AI notice: the hidden note on every page incl. the entry pages, the
     agreement line on TabMonitorAgree, the 'allow' wording, values escaped;
     ai_notice_mode='allow' is a TESTER SWITCH (prelaunch problem + waiver).
  D  warn: count, dedup, stale page index logged and ignored, a reload of an
     open showing is not a new warning, the 2nd distinct showing removes:
     exit -9, every later request lands on Ended with its own sentence and the
     bot-return code link.
  E  exclude: the first showing removes. record: counts, never removes.
     stuck: that page runs record-only, a showing there is not counted.
  F  outro is record-only whatever the mode; the endings are outside the
     default page subset.
  G  page watch (since iteration 4 derived from the input tracer; the old
     page's messages are kept one release): the tracer script is on every
     page; an old live snapshot is stored; the old beacon stores; a beacon for
     a page not yet reached is refused.
  H  AI self-report: shown before Results, required, stored on outro.Player.

Run:  python scripts/tests/aidetection_test.py       (no server needed)
Exit 0 = all checks passed.
"""
import json
import os
import re
import sys
import threading
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402

from otree_inprocess import boot, path_of, page_name_of  # noqa: E402

ot = boot(production=True)          # MUST come before any app import

import settings  # noqa: E402
from aidetection import config as dcfg  # noqa: E402
from aidetection import agentmarker, aiselfreport  # noqa: E402
from quiz_answers import CORRECT as QUIZ_CORRECT  # noqa: E402
from main_contract import task_page_submits  # noqa: E402

_failures = []
_SOCKET_RE = re.compile(r'id="otree-live"[^>]*data-socket-url="([^"]+)"')
_JSVARS_RE = re.compile(r'var js_vars = (\{.*?\});</script>', re.S)
DESKTOP = {'user-agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')}
FIELDS = ('agent_marker_count', 'agent_marker_log', 'agent_marker_disqualified', 'page_watch', 'page_trace')


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def payload_for(page, extra=None):
    p = {
        'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                    'participant_id_url': '', 'telemetry_welcome': ''},
        'ConfirmProlificID': {'participant_id_external': 'AIDETECT01'},
        'TabMonitorAgree': {},
        'quiz': dict(QUIZ_CORRECT, telemetry_quiz=''),
        'Feedback': {'feedback': ''},
        'AISelfReport': {'ai_self_report': 'no'},
    }.get(page) or task_page_submits().get(page, {})
    return {**p, **(extra or {})}


def session(n=1, **fields):
    """A prolific session without the DOT-BI gate (not under test here)."""
    s = ot.create_session('prolific', num_participants=n,
                          modified_session_config_fields={'bot_detection': False, **fields})
    return s, ot.participant_codes(s)


def walk_to(client, code, target, max_steps=60, start=None):
    resp = start or client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    seen = []
    for _ in range(max_steps):
        page = page_name_of(path_of(resp))
        if page is None or resp.status_code >= 500:
            return resp, seen
        seen.append((page, resp.text))
        if page == target or page in ('Results', 'Ended', 'NeutralReturn'):
            return resp, seen
        resp = client.post(path_of(resp), data=payload_for(page), allow_redirects=True, headers=DESKTOP)
    return resp, seen


def js_vars(html):
    m = _JSVARS_RE.search(html or '')
    try:
        return json.loads(m.group(1)) if m else {}
    except ValueError:
        return {}


def socket_url(html):
    m = _SOCKET_RE.search(html or '')
    return m.group(1).replace('&amp;', '&') if m else None


def send(client, url, msg, timeout=3.0):
    """Send one live message on a fresh socket; the reply payload or None."""
    with client.websocket_connect(url) as ws:
        ws.send_json(msg)
        got = []
        t = threading.Thread(target=lambda: got.append(ws.receive_json()), daemon=True)
        t.start()
        t.join(timeout)
    reply = got[0] if got else None
    return reply.get('live_method_payload', reply) if isinstance(reply, dict) else reply


def am(html):
    """The AI-panel marker trigger's page config: SCREENREC.trig.ai_marker
    (the screen recorder, 2026-12-07; it replaced js_vars.AGENT_MARKER), with
    the page index added. {} when the trigger does not run on the page."""
    sr = js_vars(html).get('SCREENREC') or {}
    out = dict((sr.get('trig') or {}).get('ai_marker') or {})
    if out:
        out['page_index'] = sr.get('pi')
    return out


def pv(code):
    return ot.participant_vars(code)


def marker(event_id, phase='shown', idx=None, m='claude_icon'):
    return {'type': 'agent_marker', 'event_id': event_id, 'phase': phase, 'marker': m,
            'ms': 100, 't': 1, 'page_index': idx}


def test_config():
    section('A. the settings block: everything OFF, typos refused, -9 declared')
    d = dcfg.flat_defaults()
    check(d['ai_agent_marker'] == 'off' and d['ai_notice'] is False and d['ai_self_report'] is False
          and d['page_watch'] is False, f'every module ships OFF ({d})')
    check(all(settings.SESSION_CONFIG_DEFAULTS.get(k) == v for k, v in d.items()),
          'SESSION_CONFIG_DEFAULTS carries every key of the block')
    check(all(f in settings.PARTICIPANT_FIELDS for f in dcfg.PARTICIPANT_FIELDS),
          'PARTICIPANT_FIELDS carries every aidetection field')
    check(settings.EXIT_CODES.get('agent_marker') == -9
          and settings.EXIT_CODE_META['agent_marker']['kind'] == 'premature',
          'exit code -9 agent_marker exists and is declared premature')
    check(not ({-7, -8} & set(settings.EXIT_CODES.values())), '-7 / -8 stay unassigned')
    try:
        dcfg.preset(ai_agent_markr='warn')
        check(False, 'preset() refuses an unknown key')
    except KeyError:
        check(True, 'preset() refuses an unknown key')
    try:
        dcfg.check_page_subsets([dict(name='x', app_sequence=['outro'], ai_agent_marker_pages=['Nope'])], REPO_ROOT)
        check(False, 'the boot check refuses an unknown page name')
    except ValueError as e:
        check('Nope' in str(e), f'the boot check refuses an unknown page name ({e})')
    check(dcfg.check_page_subsets(settings.SESSION_CONFIGS, REPO_ROOT) is True,
          'the shipped configs pass the boot check')


def test_off(client):
    section('B. OFF: nothing renders, nothing is handled, nothing is written')
    s, codes = session(1, tab_monitor=True)
    code = codes[0]
    resp, seen = walk_to(client, code, 'instructing')
    pages = [p for p, _ in seen]
    check(pages[-1] == 'instructing', f'walked to instructing ({pages})')
    for page, html in seen:
        # the input tracer runs on EVERY page of the shipped Prolific profile
        # (input_tracer, 2026-12-07: record-only, nothing visible), so it is
        # expected on every page this walk reaches
        tracer_ok = 'aidetection/inputtrace.js' in html
        check('ai_notice_note' not in html and 'ai_notice_visible' not in html
              and tracer_ok and not am(html),
              f'OFF: {page} carries no note, line, script or watcher config '
              f'(the input tracer on every page: the profile\'s, invisible)')
    url = socket_url(resp.text)
    check(url is not None, 'the monitored page has its live socket (the channel exists)')
    reply = send(client, url, marker('off-1'))
    check(reply is None, f'an agent_marker message is ignored when off (reply {reply})')
    send(client, url, {'type': 'pagewatch', 'snap': {'page': f'intro/instructing#9', 'dur': 1}}, timeout=1)
    r = client.post('/pagewatch_beacon', data=json.dumps({'pc': code, 'snap': {'page': 'before/welcome#1', 'dur': 1}}))
    check(r.status_code in (404, 405), f'the old page-watch beacon route is gone (HTTP {r.status_code})')
    time.sleep(0.3)
    v = pv(code)
    check(not any(f in v for f in FIELDS),
          f'no aidetection field was written ({[f for f in FIELDS if f in v]})')
    resp, seen = walk_to(client, code, 'Results', start=client.get(path_of(resp), headers=DESKTOP))
    pages = [p for p, _ in seen]
    check(pages[-1] == 'Results' and 'AISelfReport' not in pages,
          f'OFF: the walk reaches Results without AISelfReport ({pages})')
    check(not am(resp.text), 'OFF: Results carries no watcher config')


def test_notice(client):
    section('C. AI notice: hidden note everywhere, the agreement line, allow mode, escaping')
    s, codes = session(2, ai_notice=True, ai_notice_real_hosts='"><b>x', ai_notice_verify_url='https://e.example/ai?a=1&b=2')
    resp, seen = walk_to(client, codes[0], 'instructing')
    for page, html in seen:
        check('id="ai_notice_note"' in html, f'ON: the hidden note is on {page}')
    agree = dict(seen).get('TabMonitorAgree', '')
    check('id="ai_notice_visible"' in agree and 'I will not use AI assistance' in agree,
          'ON: the agreement page lists the AI statement')
    check(not any('id="ai_notice_visible"' in h for p, h in seen if p != 'TabMonitorAgree'),
          'the visible line is on the agreement page only')
    note = dict(seen)['welcome']
    check('&quot;&gt;&lt;b&gt;x' in note and '"><b>x' not in note, 'the real-hosts value is escaped')
    check('https://e.example/ai?a=1&amp;b=2' in note, 'the verify URL is in the note, escaped')
    check('class="ai-notice-sr"' in note and 'aria-hidden' not in note.split('ai_notice_note')[1][:200],
          'the note is visually hidden, not aria-hidden')
    s2, codes2 = session(1, ai_notice=True, ai_notice_mode='allow')
    resp, seen = walk_to(client, codes2[0], 'TabMonitorAgree')
    html = dict(seen)['TabMonitorAgree']
    check('researcher-run test session' in html and 'I will not use AI assistance' not in html,
          'allow mode: the line and the note say AI may complete it')

    allow_cfg = dict(settings.SESSION_CONFIGS[0], name='ai_allow_probe', ai_notice_mode='allow')
    settings.SESSION_CONFIGS.append(allow_cfg)
    try:
        os.environ.pop('ALLOW_AI_NOTICE_ALLOW', None)
        probs = [p for p in settings._tester_switch_problems() if 'ai_notice_mode' in p[0]]
        check(len(probs) == 1 and 'ai_allow_probe' in probs[0][0],
              f"ai_notice_mode='allow' is a pre-launch problem ({probs})")
        os.environ['ALLOW_AI_NOTICE_ALLOW'] = '1'
        probs = [p for p in settings._tester_switch_problems() if 'ai_notice_mode' in p[0]]
        lines = [w for w in settings._tester_waiver_lines() if 'ALLOW_AI_NOTICE_ALLOW' in w]
        check(not probs and len(lines) == 1, f'the waiver turns it into a printed waiver ({lines})')
    finally:
        os.environ.pop('ALLOW_AI_NOTICE_ALLOW', None)
        settings.SESSION_CONFIGS.remove(allow_cfg)
    check(not [p for p in settings._tester_switch_problems() if 'ai_notice_mode' in p[0]],
          'the shipped configs carry no allow mode')


def test_warn_only(client):
    section("D0. warn (2026-12-07): warns at every showing, NEVER removes")
    s, codes = session(1, tab_monitor=True, ai_agent_marker='warn')
    resp, _ = walk_to(client, codes[0], 'instructing')
    jv = am(resp.text)
    check(jv.get('level') == 'warn' and jv.get('ui') is True, f'warn: the overlay may show ({jv.get("level")})')
    url = socket_url(resp.text)
    acts = []
    for i in range(3):
        r = send(client, url, marker(f'wo-{i}', idx=jv.get('page_index')))
        acts.append(r and r.get('action'))
        send(client, url, marker(f'wo-{i}', phase='cleared', idx=jv.get('page_index')))
    v = pv(codes[0])
    check(acts == ['warned'] * 3 and v.get('exit_code') == 0 and not v.get('agent_marker_disqualified'),
          f"3 showings past the max of 2: warned each time, nobody removed ({acts}, exit {v.get('exit_code')})")


def test_warn(client):
    section("D. remove: warnings counted once per showing, the 2nd removes (-9) (was 'warn' before 2026-12-07)")
    s, codes = session(1, tab_monitor=True, ai_agent_marker='remove')
    code = codes[0]
    resp, seen = walk_to(client, code, 'instructing')
    for page, html in seen[:-1]:
        e = am(html)
        check(e.get('level') == 'record' and e.get('ui') is False,
              f'remove: on the entry page {page} the trigger is UNARMED (record, no overlay)')
    jv = am(resp.text)
    check(jv.get('level') == 'remove' and jv.get('max') == 2 and jv.get('count') == 0
          and jv.get('open') is False and jv.get('title') == agentmarker.TITLE,
          f'the monitored page carries the watcher config ({jv})')
    check('aidetection/screenrec.js' in resp.text and 'global/js/blockov.js' in resp.text,
          'the watcher script and the overlay it uses are on the page')
    idx = jv.get('page_index')
    url = socket_url(resp.text)
    r = send(client, url, marker('w-1', idx=idx))
    check(r and r.get('action') == 'warned' and r.get('count') == 1, f'1st showing: warned, count 1 ({r})')
    r = send(client, url, marker('w-1', idx=idx))
    check(r and r.get('action') == 'dup' and r.get('count') == 1, f'a resend is a dup, not counted ({r})')
    r = send(client, url, marker("w-stale", idx=(idx or 0) + 5), timeout=1)
    check(r is None, 'a stale page index gets no reply')
    from otree.database import DBSession  # noqa: F401
    v = pv(code)
    stale = ((v.get('participant_extra') or {}).get('agent_marker_stale') or [])
    check(any(e.get('event_id') == 'w-stale' for e in stale),
          f'the stale message is logged in participant_extra ({stale})')
    check(int(v.get('agent_marker_count') or 0) == 1, 'the stale message was not counted')
    # a reload while the panel stays open: the same showing
    resp = client.get(path_of(resp), headers=DESKTOP)
    jv = am(resp.text)
    check(jv.get('open') is True and jv.get('count') == 1, f'after a reload the showing is still open ({jv})')
    r = send(client, url, marker('w-2', idx=idx))
    check(r and r.get('action') == 'recorded' and r.get('count') == 1,
          f'a showing re-reported after a reload is not a new warning ({r})')
    r = send(client, url, marker('w-2', phase='cleared', idx=idx))
    check(r and r.get('action') == 'recorded', f'cleared is recorded ({r})')
    check(pv(code).get('exit_code') == 0, 'still in the study after one warning')
    r = send(client, url, marker('w-3', idx=idx))
    check(r and r.get('action') == 'disqualified' and r.get('count') == 2,
          f'the 2nd distinct showing removes ({r})')
    v = pv(code)
    check(v.get('exit_code') == -9 and v.get('agent_marker_disqualified') is True,
          f'exit code -9, agent_marker_disqualified (exit {v.get("exit_code")})')
    log = v.get('agent_marker_log') or []
    check([e['counted'] for e in log if e['phase'] == 'shown'] == [True, False, True]
          and all(e['page'] == 'instructing' and e['app'] == 'intro' for e in log),
          f'the log names the page and which showings counted ({[(e["phase"], e["counted"]) for e in log]})')
    resp = client.get(path_of(resp), headers=DESKTOP)
    page = page_name_of(path_of(resp))
    check(page == 'Ended', f'the reload lands on Ended (got {page})')
    check('We detected an AI assistant reading the study page' in resp.text,
          'Ended says why, in its own sentence')
    code_val = settings.SESSION_CONFIG_DEFAULTS['prolific_bot_return_code']
    check(f'cc={code_val}' in resp.text, f'the completion link carries the bot-return code ({code_val})')
    check(not am(resp.text), 'no watcher on the ending')
    r = send(client, socket_url(resp.text) or url, marker('w-4', idx=idx), timeout=1)
    check(int(pv(code).get('agent_marker_count') or 0) == 2, 'nothing is counted after removal')


def test_modes(client):
    section('E. exclude removes at once; record never removes; stuck = this page record-only')
    s, codes = session(1, tab_monitor=True, ai_agent_marker='exclude')
    resp, _ = walk_to(client, codes[0], 'instructing')
    jv = am(resp.text)
    check(jv.get('level') == 'remove' and jv.get('max') == 1, f"exclude (alias): remove with max 1 ({jv})")
    r = send(client, socket_url(resp.text), marker('x-1', idx=jv.get('page_index')))
    check(r and r.get('action') == 'disqualified' and pv(codes[0]).get('exit_code') == -9,
          f'exclude: the first showing removes ({r})')

    s, codes = session(1, tab_monitor=True, ai_agent_marker='record')
    resp, _ = walk_to(client, codes[0], 'instructing')
    jv = am(resp.text)
    url, idx = socket_url(resp.text), jv.get('page_index')
    acts = []
    for i in range(3):
        r = send(client, url, marker(f'r-{i}', idx=idx))
        acts.append(r and r.get('action'))
        send(client, url, marker(f'r-{i}', phase='cleared', idx=idx))
    v = pv(codes[0])
    check(acts == ['recorded'] * 3 and v.get('agent_marker_count') == 3 and v.get('exit_code') == 0,
          f'record: 3 showings counted, nobody removed ({acts}, exit {v.get("exit_code")})')

    s, codes = session(1, tab_monitor=True, ai_agent_marker='warn', ai_agent_marker_max_warnings=3)
    resp, _ = walk_to(client, codes[0], 'instructing')
    jv = am(resp.text)
    url, idx = socket_url(resp.text), jv.get('page_index')
    send(client, url, marker('s-1', idx=idx))
    r = send(client, url, marker('s-1', phase='stuck', idx=idx))
    check(r and r.get('action') == 'stuck', f'stuck is acknowledged ({r})')
    resp = client.get(path_of(resp), headers=DESKTOP)
    check(am(resp.text).get('level') == 'record',
          'after stuck, THIS page renders the watcher record-only')
    r = send(client, url, marker('s-2', idx=idx))
    check(r and r.get('action') == 'recorded' and pv(codes[0]).get('agent_marker_count') == 1,
          f'a showing on the stuck page is not counted ({r})')
    resp, _ = walk_to(client, codes[0], 'quiz', start=client.post(path_of(resp), data={}, allow_redirects=True, headers=DESKTOP))
    check(am(resp.text).get('level') == 'warn',
          'the next page warns again')


def test_outro(client):
    section('F. outro: record-only whatever the mode; the endings are outside the subset')
    s, codes = session(1, tab_monitor=True, ai_agent_marker='exclude', ai_self_report=True)
    resp, seen = walk_to(client, codes[0], 'AISelfReport')
    check(page_name_of(path_of(resp)) == 'AISelfReport', f'walked to AISelfReport ({[p for p, _ in seen][-3:]})')
    jv = am(resp.text)
    check(jv.get('level') == 'record', f'the outro page renders the watcher record-only ({jv.get("level")})')
    r = send(client, socket_url(resp.text), marker('o-1', idx=jv.get('page_index')))
    v = pv(codes[0])
    check(r and r.get('action') == 'recorded' and v.get('exit_code') == 0 and not v.get('agent_marker_disqualified'),
          f'a showing in the outro is recorded, never removes, even in exclude mode ({r})')
    check(agentmarker.page_on({}, 'Results') is False and agentmarker.page_on({}, 'Ended') is False
          and agentmarker.page_on({}, 'NeutralReturn') is False and agentmarker.page_on({}, 'quiz') is True,
          'the default subset leaves out exactly the endings')

    section('H. AI self-report: required, stored, then Results')
    r = client.post(path_of(resp), data={}, allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) == 'AISelfReport' and aiselfreport.REQUIRED_MESSAGE in r.text,
          'an empty submit is refused with the message')
    check(aiselfreport.PROMPT in resp.text and aiselfreport.NOTE in resp.text
          and all(f'value="{c}"' in resp.text for c, _ in aiselfreport.CHOICES),
          'the page shows the question, the payment note and all four answers')
    r = client.post(path_of(resp), data={'ai_self_report': 'yes_did'}, allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) == 'Results', f'an answer moves on to Results ({path_of(r)})')
    from otree.database import DBSession
    from otree.models import Participant
    import outro
    db = DBSession()
    try:
        part = db.query(Participant).filter_by(code=codes[0]).one()
        row = db.query(outro.Player).filter_by(participant_id=part.id).one()
        val = row.field_maybe_none('ai_self_report')
    finally:
        db.close()
    check(val == 'yes_did', f'stored on outro.Player.ai_self_report ({val!r})')
    check(not am(r.text), 'no watcher on Results (outside the subset)')


def test_pagewatch(client):
    section('G. page watch: the tracer on every page; an old page\'s live and beacon snapshots ignored; '
            'page_watch built at export only')
    from aidetection import inputtrace
    s, codes = session(1, tab_monitor=True, page_watch=True)
    code = codes[0]
    resp, seen = walk_to(client, code, 'instructing')
    check(all('aidetection/inputtrace.js' in h for _, h in seen), 'the input tracer is on every page met')
    idx = int(path_of(resp).rstrip('/').split('/')[-1])
    send(client, socket_url(resp.text), {'type': 'pagewatch', 'snap': {
        'page': f'intro/instructing#{idx}', 't_epoch': 5, 'dur': 10, 'seq': 1}}, timeout=1)
    r = client.post('/pagewatch_beacon', data=json.dumps(
        {'pc': code, 'snap': {'page': 'before/welcome#1', 't_epoch': 3, 'dur': 50, 'seq': 4}}))
    time.sleep(0.3)
    check(r.status_code in (404, 405) and 'page_watch' not in pv(code),
          f'the old live snapshot and beacon are not stored (route gone: {r.status_code})')
    it = js_vars(resp.text).get('INPUTTRACE') or {}
    rep_ = send(client, socket_url(resp.text), dict(type='inputtrace', pi=it.get('pi'), load=it.get('load'),
                                                    pg=it.get('pg'), seq=1,
                                                    ev=[[0, 'L', {'t0': 5}], [10, 'P', 3, 4]]))
    v = pv(code)
    pw = inputtrace.build_export_field('page_watch', v.get('input_log'), v.get('screen_log')) or {}
    check(rep_ and rep_.get('ack') == 1 and 'page_watch' not in v
          and pw.get(f'Introduction/instructing#{idx}', {}).get('rx') == 'live',
          f'the tracer\'s live batch is stored; page_watch is not, the export builds it ({sorted(pw)})')
    rb = client.post('/inputtrace_beacon', data=json.dumps(
        {'pc': code, 'load': 'ahead', 'pi': idx + 40, 'b': [[1, [[0, 'L', {}]]]]}))
    check(rb.status_code == 204 and not any(k.endswith(f'#{idx + 40}') for k in (pv(code).get('input_log') or {})),
          'a beacon for a page not yet reached is refused')


def main():
    client = ot.client()
    test_config()
    test_off(client)
    test_notice(client)
    test_warn_only(client)
    test_warn(client)
    test_modes(client)
    test_outro(client)
    test_pagewatch(client)
    section('SUMMARY')
    if _failures:
        print(f'  {len(_failures)} CHECK(S) FAILED:')
        for f in _failures:
            print(f'    - {f}')
        return 1
    print('  all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
