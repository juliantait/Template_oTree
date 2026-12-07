"""AI DETECTION, iteration 2 (aidetection/, 2026-12-07): the eight modules
added on top of iteration 1, each OFF by default (the attestation buttons
excepted: 'hidden' by default) and each doing its job when on.

Boots oTree in-process in PRODUCTION mode (the iteration-1 suite's harness,
scripts/tests/aidetection_test.py) and drives real pages: GET/POST through
oTree's ASGI app, the page's own live websocket for browser messages.

  A  config: the new keys and their defaults; the tick-page boot check.
  B  OFF (a plain prolific session): the `before` pages carry no live socket,
     no trace script, no tick; no new field is written; DOT-BI one try; the
     welcome decoy follows bot_detection; the tab monitor still ejects.
     Attestation 'hidden' by default: the decision buttons still read "Next"
     and carry the attestation only in aria-label / data-attest.
  C  attestation 'visible' / 'off'.
  D  DOT-BI retry: a wrong 1st answer re-shows a NEW variant with the "last
     try" line, logged; a right 2nd passes; two wrong ones on an armed
     session are the -5 bot return.
  E  AI tick: required on the agreement page, stored on before.Player.ai_agree;
     the fallback page when no agreement page is shown; ai_notice_shown.
  F  per-page trace + page-watch POST channel: the `before` pages get the
     live socket and the script; a live trace on a `before` page is stored;
     the final trace / snapshot riding a POST is stored (incl. one over the
     beacon limit); the trace beacon stores.
  G  welcome decoy split: the decoy alone (bot_detection off), armed and
     disarmed.
  H  tab_record_only: the monitor tells the browser it does not eject; focus
     losses past the maximum are recorded in tab_observed_*, nobody removed,
     flag 'observed'.
  I  pre-agreement marker watch: the `before` pages carry the socket and a
     record-only watcher; a showing there is logged 'pre_agreement', never
     counted, never removes.

Run:  python scripts/tests/aidetection2_test.py       (no server needed)
Exit 0 = all checks passed.
"""
import json
import os
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)

import aidetection_test as base  # noqa: E402  (boots oTree in-process)
from aidetection_test import (DESKTOP, check, js_vars, marker, path_of, page_name_of,  # noqa: E402
                              payload_for, pv, section, send, session, socket_url, walk_to)

import settings  # noqa: E402
from aidetection import config as dcfg  # noqa: E402
from aidetection import aitick, attest, dotbi_retry  # noqa: E402
from core import dot_bi  # noqa: E402
from _repo import REPO_ROOT  # noqa: E402

ot = base.ot
NEW_FIELDS = ('page_trace', 'ai_notice_shown', 'bot_dotbi_variant', 'bot_dotbi_log',
              'tab_observed_count', 'tab_observed_log')
BEFORE = ('startpage', 'welcome', 'ConfirmProlificID', 'TabMonitorAgree', 'DotBiGate')


def before_row(code):
    from otree.database import DBSession
    from otree.models import Participant
    import before
    db = DBSession()
    try:
        part = db.query(Participant).filter_by(code=code).one()
        row = db.query(before.Player).filter_by(participant_id=part.id).one()
        return {f: row.field_maybe_none(f) for f in ('ai_agree', 'honeypot_welcome')}
    finally:
        db.close()


def page_index(resp):
    return int(path_of(resp).rstrip('/').split('/')[-1])


def test_config():
    section('A. the new keys: OFF by default (attestation: hidden), boot check')
    d = dcfg.flat_defaults()
    off = {k: d[k] for k in ('ai_agent_marker_pre_agreement', 'ai_notice_tick', 'page_trace',
                             'dotbi_retry', 'tab_record_only')}
    check(not any(off.values()), f'the new switches ship OFF ({off})')
    check(d['welcome_decoy'] is None and d['welcome_decoy_armed'] is None,
          'welcome_decoy / _armed ship None (= follow bot_detection / _armed)')
    check(d['ai_attest_buttons'] == 'hidden' and d['attest_pages'] == 'all',
          f"attestation ships 'hidden' on every page ({d['ai_attest_buttons']}, {d['attest_pages']})")
    check(d['ai_notice_visible_pages'] == ['TabMonitorAgree'] and d['ai_notice_fallback_pages'] == ['ConfirmProlificID'],
          'tick pages: agreement, fallback the ID page')
    check(tuple(dcfg.TICK_PAGES) == tuple(aitick.TICK_PAGES), 'the two copies of TICK_PAGES agree')
    check(all(f in settings.PARTICIPANT_FIELDS for f in NEW_FIELDS), 'PARTICIPANT_FIELDS carries the new fields')
    try:
        dcfg.check_page_subsets([dict(name='x', app_sequence=['before'], ai_notice_visible_pages=['welcome'])], REPO_ROOT)
        check(False, 'the boot check refuses a tick page that does not place the tick')
    except ValueError as e:
        check('ai_notice_visible_pages' in str(e), f'the boot check refuses a non-tick page ({e})')
    try:
        dcfg.check_page_subsets([dict(name='x', app_sequence=['outro'], attest_pages=['Nope'])], REPO_ROOT)
        check(False, 'attest_pages is boot-checked')
    except ValueError as e:
        check('attest_pages' in str(e), 'attest_pages is boot-checked')
    check(any(t['key'] == 'tab_record_only' and t['launch_value'] is False for t in settings.TESTER_SWITCHES),
          'tab_record_only is a tester switch (a real launch with it on fails the pre-launch check)')
    check(dcfg.RECORD_ALL.get('page_trace') is True and dcfg.RECORD_ALL.get('ai_agent_marker_pre_agreement') is True
          and dcfg.AGENT_TEST.get('ai_notice_tick') is True, 'presets carry the new recorders')


def _hidden_attest_ok(html, kind):
    a = 'Next' + attest.SUFFIX[kind]
    return (f'value="Next" class="next-button"' in html and f'aria-label="{a}"' in html
            and f'data-attest="{a}"' in html and f'value="{a}"' not in html)


def test_off(client):
    section('B. OFF: the `before` pages unchanged; nothing new written; attestation hidden')
    s, codes = session(1, tab_monitor=True, bot_detection=True)
    code = codes[0]
    resp, seen = walk_to(client, code, 'DotBiGate')
    pages = [p for p, _ in seen]
    check(pages[-1] == 'DotBiGate', f'walked to DotBiGate ({pages})')
    for page, html in seen:
        check('otree-live' not in html and 'id="liveform"' not in html,
              f'OFF: {page} opens no live socket')
        # the input tracer runs on EVERY page of the shipped Prolific profile
        # (input_tracer, 2026-12-07; record-only, invisible), the `before`
        # pages included, without a live socket (checked just above)
        check('aidetection/inputtrace.js' in html and 'name="ai_agree"' not in html,
              f'OFF: {page} carries the input tracer (the profile\'s, every page) and no tick')
    welcome = dict(seen)['welcome']
    check('honeypot_welcome' in welcome, 'the welcome decoy follows bot_detection (placed)')
    html = resp.text
    check('This is a new image' not in html, 'DOT-BI: no retry line')
    var = dot_bi.choose_variant(code)
    check(var in html, f'DOT-BI shows the template variant ({var})')
    wrong = str(dot_bi.ANSWERS[var] + 1)
    r = client.post(path_of(resp), data={'bot_dotbi_answer': wrong, 'bot_dotbi_ms': '900', 'bot_dotbi_js': '1'},
                    allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) == 'NeutralReturn' and pv(code).get('exit_code') == -5,
          f'one wrong DOT-BI answer is the -5 return, as before ({page_name_of(path_of(r))})')
    v = pv(code)
    check(not any(f in v for f in NEW_FIELDS), f'no iteration-2 field written ({[f for f in NEW_FIELDS if f in v]})')

    s, codes = session(1, tab_monitor=True, pilot_feedback=True)
    resp, seen = walk_to(client, codes[0], 'quiz')
    jv = ((js_vars(dict(seen)['instructing']).get('SCREENREC') or {}).get('trig') or {}).get('tab') or {}
    check(jv.get('ui') is True and jv.get('level') == 'remove',
          f'the tab monitor still ejects on intro ({jv})')
    check(_hidden_attest_ok(resp.text, 'answer'), 'quiz Next: reads "Next", attestation in aria-label / data-attest')
    first_seen = dict(seen)
    resp, seen = walk_to(client, codes[0], 'GameStart', start=client.post(path_of(resp), data=payload_for('quiz'),
                                                                           allow_redirects=True, headers=DESKTOP))
    check(page_name_of(path_of(resp)) == 'GameStart' and _hidden_attest_ok(resp.text, 'decision'),
          'game Next: reads "Next", decision attestation hidden')
    check('instructing' in first_seen and 'data-attest' not in first_seen['instructing'],
          'instructions page: no attestation (not a decision)')
    resp, seen = walk_to(client, codes[0], 'Results', start=resp)
    fb = dict(seen).get('Feedback')
    check(fb is not None and _hidden_attest_ok(fb, 'answer'), 'Feedback Next: attestation hidden')
    check('data-attest' not in resp.text, 'Results: no attestation')


def test_attest_modes(client):
    section('C. attestation visible / off')
    s, codes = session(1, tab_monitor=True, ai_attest_buttons='visible')
    resp, _ = walk_to(client, codes[0], 'quiz')
    a = 'Next' + attest.SUFFIX['answer']
    check(f'value="{a}"' in resp.text and f'data-attest="{a}"' in resp.text and 'aria-label' not in
          resp.text.split('next-button')[0][-400:], 'visible: the button text carries the attestation')
    s, codes = session(1, tab_monitor=True, ai_attest_buttons='off')
    resp, _ = walk_to(client, codes[0], 'quiz')
    check('data-attest' not in resp.text and f'aria-label="{a}"' not in resp.text, 'off: plain Next')
    s, codes = session(1, tab_monitor=True, attest_pages=['GameStart'])
    resp, _ = walk_to(client, codes[0], 'quiz')
    check('data-attest' not in resp.text, 'attest_pages narrows it (quiz outside the subset)')


def _dotbi_post(client, resp, answer):
    return client.post(path_of(resp), data={'bot_dotbi_answer': answer, 'bot_dotbi_ms': '1200', 'bot_dotbi_js': '1'},
                       allow_redirects=True, headers=DESKTOP)


def test_dotbi_retry(client):
    section('D. DOT-BI retry: a fresh variant after a wrong 1st answer; logged')
    s, codes = session(2, tab_monitor=True, bot_detection=True, dotbi_retry=True)
    code = codes[0]
    resp, _ = walk_to(client, code, 'DotBiGate')
    v1 = dotbi_retry.variant_for_try(code, 1)
    v2 = dotbi_retry.variant_for_try(code, 2)
    check(v1 == dot_bi.choose_variant(code) and v1 in resp.text and v1 != v2,
          f'try 1 shows the template variant ({v1}), try 2 differs ({v2})')
    r = _dotbi_post(client, resp, str(dot_bi.ANSWERS[v1] + 1))
    check(page_name_of(path_of(r)) == 'DotBiGate' and dotbi_retry.RETRY_MESSAGE in r.text,
          'a wrong 1st answer re-shows the page with the message')
    check(v2 in r.text and v1 not in r.text and 'This is a new image, and your last try.' in r.text,
          'the re-shown page has the NEW variant and the last-try line')
    r = _dotbi_post(client, r, str(dot_bi.ANSWERS[v2]))
    v = pv(code)
    log = v.get('bot_dotbi_log') or []
    check(page_name_of(path_of(r)) != 'NeutralReturn' and v.get('bot_dotbi_passed') is True
          and v.get('exit_code') == 0, f'a right 2nd answer passes ({page_name_of(path_of(r))})')
    check([(e['t'], e['variant'], e['correct']) for e in log] == [(1, v1, False), (2, v2, True)]
          and v.get('bot_dotbi_attempts') == 2 and v.get('bot_dotbi_variant') == v2,
          f'both tries logged ({log})')
    code = codes[1]
    resp, _ = walk_to(client, code, 'DotBiGate')
    w1, w2 = dotbi_retry.variant_for_try(code, 1), dotbi_retry.variant_for_try(code, 2)
    r = _dotbi_post(client, resp, str(dot_bi.ANSWERS[w1] + 1))
    r = _dotbi_post(client, r, str(dot_bi.ANSWERS[w2] + 1))
    v = pv(code)
    check(page_name_of(path_of(r)) == 'NeutralReturn' and v.get('exit_code') == -5
          and v.get('bot_dotbi_passed') is False and len(v.get('bot_dotbi_log') or []) == 2,
          f'two wrong answers (armed): the -5 return, both logged ({page_name_of(path_of(r))})')
    s, codes = session(1, tab_monitor=True, bot_detection=True, dotbi_retry=True)
    resp, _ = walk_to(client, codes[0], 'DotBiGate')
    r = _dotbi_post(client, resp, str(dot_bi.ANSWERS[dotbi_retry.variant_for_try(codes[0], 1)]))
    v = pv(codes[0])
    check(v.get('bot_dotbi_passed') is True and v.get('bot_dotbi_attempts') == 1
          and len(v.get('bot_dotbi_log') or []) == 1, 'a right 1st answer passes in one try, logged once')


def test_tick(client):
    section('E. AI tick: required on the agreement page; fallback; ai_notice_shown')
    s, codes = session(1, tab_monitor=True, ai_notice=True, ai_notice_tick=True)
    code = codes[0]
    resp, seen = walk_to(client, code, 'TabMonitorAgree')
    html = resp.text
    check('name="ai_agree"' in html and 'type="checkbox"' in html, 'the agreement page carries the tick')
    check(html.count('I will not use AI assistance') == 1, 'the plain statement is replaced, not doubled')
    check(not any('name="ai_agree"' in h for p, h in seen if p != 'TabMonitorAgree'),
          'no other page carries it (ConfirmProlificID is only the fallback)')
    r = client.post(path_of(resp), data={}, allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) == 'TabMonitorAgree' and aitick.ERROR in r.text,
          'a submit without the tick is refused')
    r = client.post(path_of(resp), data={'ai_agree': 'True'}, allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) == 'instructing', f'with the tick it moves on ({page_name_of(path_of(r))})')
    check(before_row(code)['ai_agree'] is True, 'stored on before.Player.ai_agree')
    check(pv(code).get('ai_notice_shown') is True, 'participant.ai_notice_shown is True')

    s, codes = session(1, tab_monitor=False, ai_notice=True, ai_notice_tick=True)
    resp, seen = walk_to(client, codes[0], 'ConfirmProlificID')
    check('name="ai_agree"' in resp.text, 'no agreement page (tab_monitor off): the tick falls back to the ID page')
    r = client.post(path_of(resp), data={'participant_id_external': 'TICK01'}, allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) == 'ConfirmProlificID' and aitick.ERROR in r.text, 'required there too')
    r = client.post(path_of(resp), data={'participant_id_external': 'TICK01', 'ai_agree': 'on'},
                    allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) != 'ConfirmProlificID' and before_row(codes[0])['ai_agree'] is True,
          f'ticked: moves on, stored ({page_name_of(path_of(r))})')

    s, codes = session(1, tab_monitor=True, ai_notice=True, ai_notice_tick=True, ai_notice_mode='allow')
    resp, _ = walk_to(client, codes[0], 'TabMonitorAgree')
    check('name="ai_agree"' not in resp.text and 'researcher-run test session' in resp.text,
          "allow mode keeps the plain line, no tick")


def _final(jv, ev, pi=None):
    it = jv.get('INPUTTRACE') or {}
    return json.dumps({'load': it.get('load'), 'pi': it.get('pi') if pi is None else pi,
                       'pg': it.get('pg'), 'b': [[1, ev]]})


def _built(code, field='page_trace'):
    """What the export shows in participant.<field>: built from the two
    streams (page_watch / page_trace are no longer stored, 2026-12-07)."""
    from aidetection import inputtrace
    v = pv(code)
    return inputtrace.build_export_field(field, v.get('input_log') or {}, v.get('screen_log') or {}) or {}


def test_trace_and_post(client):
    section('F. per-page trace on every page (the input tracer); its POST and beacon channels; '
            'the old pages\' messages, inputs and beacons ignored')
    from aidetection import inputtrace
    s, codes = session(1, tab_monitor=True, page_trace=True, page_watch=True)
    code = codes[0]
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(resp)) == 'welcome', 'on welcome')
    check('aidetection/inputtrace.js' in resp.text and socket_url(resp.text) is not None,
          'a `before` page: trace script and a live socket while page_trace / page_watch are on')
    idx = page_index(resp)
    jv = js_vars(resp.text)
    send(client, socket_url(resp.text), {'type': 'pagetrace', 'trace': {
        'page': f'before/welcome#{idx}', 't_epoch': 7, 'dur': 5, 'seq': 1, 'fields': {}}}, timeout=1)
    send(client, socket_url(resp.text), {'type': 'pagewatch', 'snap': {
        'page': f'before/welcome#{idx}', 't_epoch': 7, 'dur': 5, 'seq': 1}}, timeout=1)
    time.sleep(0.3)
    v = pv(code)
    check('page_trace' not in v and 'page_watch' not in v and not v.get('input_log'),
          'an old page\'s live pagetrace / pagewatch snapshot is ignored (nothing stored)')
    # a stream over the beacon limit (60 000 characters) rides the POST
    ev = [[0, 'L', {'t0': 7}]] + [[i + 1, 'P', i, i] for i in range(4000)] + [[4900, 'X', 'submit']]
    check(len(json.dumps(ev)) > 60000, f'the stream is over the beacon limit ({len(json.dumps(ev))} chars)')
    data = dict(payload_for('welcome'), inputtrace_final=_final(jv, ev),
                pagetrace_final=json.dumps({'page': f'before/welcome#{idx}', 't_epoch': 7, 'dur': 900, 'seq': 9}))
    r = client.post(path_of(resp), data=data, allow_redirects=True, headers=DESKTOP)
    v = pv(code)
    t = _built(code).get(f'before/welcome#{idx}', {})
    check(t.get('rx') == 'form' and t.get('dur') == 4900 and 'page_trace' not in v,
          f'the stream rode the POST: the export\'s trace of welcome comes from it, the old '
          f'pagetrace_final is not read ({t.get("rx")}, dur {t.get("dur")})')
    resp, seen = walk_to(client, code, 'instructing', start=r)
    for page, html in seen:
        check('aidetection/inputtrace.js' in html, f'the trace script is on {page}')
    idx2 = page_index(resp)
    j2 = js_vars(resp.text)
    it2 = j2.get('INPUTTRACE') or {}
    cr = client.post('/inputtrace_beacon', data=json.dumps(
        {'pc': code, 'load': it2.get('load'), 'pi': idx2, 'pg': it2.get('pg'),
         'b': [[1, [[0, 'L', {'t0': 3}], [4, 'X', 'link']]]]}))
    old = client.post('/pagetrace_beacon', data=json.dumps(
        {'pc': code, 'trace': {'page': f'intro/instructing#{idx2}', 't_epoch': 3, 'dur': 4, 'seq': 1}}))
    time.sleep(0.2)
    check(cr.status_code == 204 and _built(code).get(f'Introduction/instructing#{idx2}', {}).get('rx') == 'beacon',
          'the tracer\'s beacon stores (the export\'s trace of that page came by beacon)')
    check(old.status_code in (404, 405), f'the old /pagetrace_beacon route is gone ({old.status_code})')
    r = client.post(path_of(resp), data={'inputtrace_final': _final(j2, [[0, 'L', {}]], pi=999)},
                    allow_redirects=True, headers=DESKTOP)
    check(not any(k.endswith('#999') for k in (pv(code).get('input_log') or {})),
          'a POSTed stream for another page index is refused')
    s, codes = session(1, tab_monitor=True, page_trace=False, page_watch=False)
    resp = client.get(f'/InitializeParticipant/{codes[0]}', allow_redirects=True, headers=DESKTOP)
    jv = js_vars(resp.text)
    client.post(path_of(resp), data=dict(payload_for('welcome'), inputtrace_final=_final(jv, ev[:5])),
                allow_redirects=True, headers=DESKTOP)
    v = pv(codes[0])
    cfg = dict(s.config)
    check(v.get('input_log') and 'page_trace' not in v
          and inputtrace.export_value('page_trace', None, v['input_log'], v.get('screen_log'), cfg) is None,
          'page_trace off: the stream is stored (input_tracer, the profile), no page_trace stored or exported')


def test_decoy(client):
    section('G. welcome decoy split')
    s, codes = session(2, tab_monitor=True, bot_detection=False, welcome_decoy=True)
    resp = client.get(f'/InitializeParticipant/{codes[0]}', allow_redirects=True, headers=DESKTOP)
    check('honeypot_welcome' in resp.text, 'welcome_decoy=True places the decoy with bot_detection off')
    r = client.post(path_of(resp), data=dict(payload_for('welcome'), honeypot_welcome='on'),
                    allow_redirects=True, headers=DESKTOP)
    v = pv(codes[0])
    check(v.get('honeypot_welcome_failed') == 1 and v.get('exit_code') == -5
          and page_name_of(path_of(r)) == 'NeutralReturn',
          f'armed by default (follows bot_detection_armed): a tick is the -5 return ({page_name_of(path_of(r))})')
    s, codes = session(1, tab_monitor=True, bot_detection=False, welcome_decoy=True, welcome_decoy_armed=False)
    resp = client.get(f'/InitializeParticipant/{codes[0]}', allow_redirects=True, headers=DESKTOP)
    r = client.post(path_of(resp), data=dict(payload_for('welcome'), honeypot_welcome='on'),
                    allow_redirects=True, headers=DESKTOP)
    v = pv(codes[0])
    check(v.get('honeypot_welcome_failed') == 1 and v.get('exit_code') == 0 and v.get('bot_flag') == 'flag'
          and page_name_of(path_of(r)) == 'ConfirmProlificID', 'disarmed: recorded (flag), continues')
    s, codes = session(1, tab_monitor=True, bot_detection=True, welcome_decoy=False)
    resp, seen = walk_to(client, codes[0], 'DotBiGate')
    check('honeypot_welcome' not in dict(seen)['welcome'] and page_name_of(path_of(resp)) == 'DotBiGate',
          'welcome_decoy=False: no decoy, DOT-BI still shown')
    from aidetection import decoy

    class _P:   # a stand-in player for the predicate on a lab session
        session = type('S', (), {'config': dict(settings.SESSION_CONFIGS[0], recruitment='lab', welcome_decoy=True)})
    check(decoy.active(_P) is False, 'lab: welcome_decoy=True stays inert')


def test_tab_record_only(client):
    section('H. tab_record_only: recorded, never removed')
    s, codes = session(1, tab_monitor=True, tab_record_only=True)
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    sr = js_vars(resp.text).get('SCREENREC') or {}
    jv = (sr.get('trig') or {}).get('tab') or {}
    check(jv.get('ui') is False and jv.get('level') == 'record',
          f'the browser is told the page does not eject ({jv})')
    mx = int(jv.get('max') or 3)
    url = socket_url(resp.text)
    for i in range(mx + 1):
        send(client, url, {'type': 'screenrec', 'pi': sr.get('pi'), 'load': sr.get('load'), 'seq': i + 1,
                           'ev': [[5000 * (i + 1), 'D', f'f-{i}', 4000, 'h', i + 1]]}, timeout=0.7)
    v = pv(code)
    check(v.get('exit_code') == 0 and not v.get('tab_monitor_disqualified'),
          f'{mx + 1} focus losses: nobody removed (exit {v.get("exit_code")})')
    check(v.get('tab_observed_count') == mx + 1 and int(v.get('tab_monitor_focus_loss_count') or 0) == 0,
          f'counted in tab_observed_count, not the removal counter ({v.get("tab_observed_count")})')
    check(v.get('tab_monitor_flag') == 'observed' and str(v.get('tab_monitor_where')).startswith('task')
          and 'instructing' in str(v.get('tab_monitor_where')),
          f'flag observed, where names the page ({v.get("tab_monitor_flag")}, {v.get("tab_monitor_where")})')
    s, codes = session(1, tab_monitor=True)
    resp, _ = walk_to(client, codes[0], 'instructing')
    sr = js_vars(resp.text).get('SCREENREC') or {}
    jv = (sr.get('trig') or {}).get('tab') or {}
    url = socket_url(resp.text)
    for i in range(int(jv.get('max') or 3)):
        send(client, url, {'type': 'screenrec', 'pi': sr.get('pi'), 'load': sr.get('load'), 'seq': i + 1,
                           'ev': [[5000 * (i + 1), 'D', f'g-{i}', 4000, 'h', i + 1]]}, timeout=0.7)
    v = pv(codes[0])
    check(v.get('tab_monitor_disqualified') is True and 'tab_observed_count' not in v,
          'switch off: the same losses remove, as before (paired presence)')


def test_pre_agreement(client):
    section('I. pre-agreement marker watch on the `before` pages: record-only')
    s, codes = session(1, tab_monitor=True, ai_agent_marker='exclude', ai_agent_marker_pre_agreement=True)
    code = codes[0]
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    jv = base.am(resp.text)
    check(page_name_of(path_of(resp)) == 'welcome' and jv.get('level') == 'record' and jv.get('ui') is False
          and 'aidetection/screenrec.js' in resp.text and socket_url(resp.text),
          f'welcome: socket + watcher, record level ({jv.get("level")})')
    check('DEVICE_UA_RULES' in js_vars(resp.text), 'welcome keeps its own js_vars (DEVICE_UA_RULES merged, not replaced)')
    r = send(client, socket_url(resp.text), marker('p-1', idx=jv.get('page_index')))
    v = pv(code)
    log = v.get('agent_marker_log') or []
    check(r and r.get('action') == 'recorded' and v.get('exit_code') == 0
          and int(v.get('agent_marker_count') or 0) == 0,
          f'a showing on welcome (exclude mode!) is recorded, not counted, nobody removed ({r})')
    check(log and log[-1].get('mode') == 'pre_agreement' and log[-1].get('counted') is False
          and log[-1].get('page') == 'welcome', f'logged as pre_agreement ({log[-1:]})')
    resp, seen = walk_to(client, code, 'instructing', start=client.post(
        path_of(resp), data=payload_for('welcome'), allow_redirects=True, headers=DESKTOP))
    for page, html in seen[:-1]:
        check(socket_url(html) and base.am(html).get('level') == 'record',
              f'{page}: socket + record-only watcher')
    jv = base.am(resp.text)
    check(jv.get('level') == 'remove' and jv.get('max') == 1,
          "after the agreement the session level applies again ('exclude' = remove, max 1)")
    # pre_agreement OFF: no `before` socket (Enter in the ID field keeps
    # submitting), but the trigger is still evaluated there at 'record'
    # (decision 3 of 2026-12-07): the stream rides the page's POST.
    s, codes = session(1, tab_monitor=True, ai_agent_marker='warn')
    resp = client.get(f'/InitializeParticipant/{codes[0]}', allow_redirects=True, headers=DESKTOP)
    jv = base.am(resp.text)
    check(socket_url(resp.text) is None and jv.get('level') == 'record' and jv.get('ui') is False,
          'pre_agreement off: welcome has no socket; the watcher records unarmed, no overlay')
    sr = js_vars(resp.text).get('SCREENREC') or {}
    final = json.dumps({'load': sr.get('load'), 'pi': sr.get('pi'), 'pg': sr.get('pg'),
                        'b': [[1, [[0, 'L', {'t0': 1000}], [500, 'MS', 'am-x1', 'claude_icon', 500]]]]})
    client.post(path_of(resp), data=dict(payload_for('welcome'), screenrec_final=final),
                allow_redirects=True, headers=DESKTOP)
    log = pv(codes[0]).get('agent_marker_log') or []
    check(log and log[-1].get('mode') == 'pre_agreement' and log[-1].get('counted') is False
          and log[-1].get('client_t') == 1500 and pv(codes[0]).get('exit_code') == 0,
          f'a showing riding the welcome POST is evaluated unarmed: pre_agreement, not counted ({log[-1:]})')


def main():
    client = ot.client()
    test_config()
    for fn in (test_off, test_attest_modes, test_dotbi_retry, test_tick, test_trace_and_post,
               test_decoy, test_tab_record_only, test_pre_agreement):
        try:
            fn(client)
        except Exception as exc:            # a crash is a failure of that section, not the run
            import traceback
            traceback.print_exc()
            check(False, f'{fn.__name__} crashed: {type(exc).__name__}: {exc}')
    section('SUMMARY')
    if base._failures:
        print(f'  {len(base._failures)} CHECK(S) FAILED:')
        for f in base._failures:
            print(f'    - {f}')
        return 1
    print('  all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
