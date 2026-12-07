"""THE SCREEN RECORDER'S STREAM (aidetection/screenrec.py, 2026-12-07): what
reaches `participant.screen_log`, by which channel, and what is refused.

Boots oTree in-process in PRODUCTION mode (aidetection_test.py's harness) and
drives real pages: GET/POST through oTree's ASGI app, the page's own live
websocket for the browser's batches, the beacon route.

  A  config: the key, the fields, the recorder off = nothing at all
  B  live: batches stored once per (load, seq), acknowledged, sorted by t;
     a client cannot inject a server 'T' event
  C  stale page index: recorded under the tab's own index, never answered
  D  caps: events per load, characters per participant (stub + counter)
  E  form channel: the batches riding a REJECTED quiz submit are stored
     (oTree drops live messages after the POST; a wrong quiz re-renders)
  F  beacon: an existing participant, a page reached, a running recorder only
  G  the `before` pages: recorder without a socket on Prolific (form channel)
  H  size: a normal page is well under 1 kB

Run:  python scripts/tests/screenrec_stream_test.py       (no server needed)
Exit 0 = all checks passed.
"""
import json
import os
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)

import aidetection_test as base  # noqa: E402  (boots oTree in-process)
from aidetection_test import (DESKTOP, check, js_vars, path_of, page_name_of,  # noqa: E402
                              payload_for, pv, section, send, session, socket_url, walk_to)

import settings  # noqa: E402
from aidetection import config as dcfg, screenrec  # noqa: E402

ot = base.ot
# every key that runs the recorder off. Since iteration 4 that includes the
# behaviour capture (telemetry_behaviour_capture): the input tracer that
# records it reads its window half from this stream, so the recorder runs on
# the welcome and the quiz page under it alone (screenrec.runs_on).
# (the input tracer runs the recorder too, screenrec.runs_on: off as well;
# input_tracer is on in the Prolific profile since 2026-12-07)
OFF = dict(screen_recorder=False, tab_monitor=False, telemetry_focus_trace=False,
           ai_agent_marker='off', telemetry_behaviour_capture=False, input_tracer=False)


def batch(jv, seq, ev, **over):
    sr = jv.get('SCREENREC') or {}
    m = dict(type='screenrec', pi=sr.get('pi'), load=sr.get('load'), pg=sr.get('pg'), seq=seq, ev=ev)
    m.update(over)
    return m


def rec_of(code, load):
    for key, rec in (pv(code).get('screen_log') or {}).items():
        if isinstance(rec, dict) and rec.get('load') == load:
            return key, rec
    return None, None


def test_config(client):
    section('A. config and fields; recorder off = nothing')
    d = dcfg.flat_defaults()
    check(d.get('screen_recorder') is False, 'screen_recorder ships False in the defaults')
    for f in ('screen_log', 'screen_tab_count', 'screen_side_panel_count', 'screen_right_exits',
              'screen_viewport_shrinks', 'screen_side_panel'):
        check(f in settings.PARTICIPANT_FIELDS, f'PARTICIPANT_FIELDS carries {f}')
    s, codes = session(1, **OFF)
    resp, seen = walk_to(client, codes[0], 'instructing')
    for page, html in seen:
        check('SCREENREC' not in js_vars(html) and 'aidetection/screenrec.js' not in html,
              f'OFF: {page} has no SCREENREC config and no screenrec.js')
    url = socket_url(resp.text)
    r = send(client, url, dict(type='screenrec', pi=1, load='x1', seq=1, ev=[[1, 'B']]), timeout=0.8)
    check(r is None and 'screen_log' not in pv(codes[0]), 'OFF: a screenrec message is ignored, nothing stored')


def test_live(client):
    section('B. live: stored once per (load, seq), acknowledged, sorted')
    s, codes = session(1, **dict(OFF, screen_recorder=True))
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    jv = js_vars(resp.text)
    sr = jv.get('SCREENREC') or {}
    check(sr.get('v') == 1 and isinstance(sr.get('pi'), int) and sr.get('load') and sr.get('thr') == 4000,
          f'the page carries SCREENREC (pi, load, threshold) ({ {k: sr.get(k) for k in ("pi", "load", "thr")} })')
    check('aidetection/screenrec.js' in resp.text, 'and loads screenrec.js')
    url = socket_url(resp.text)
    r1 = send(client, url, batch(jv, 1, [[0, 'L', {'iw': 1280, 'ow': 1280}], [900, 'B'], [1500, 'F']]))
    r2 = send(client, url, batch(jv, 2, [[2000, 'H'], [1800, 'O', 'r', 1279, 300], [2600, 'V']]))
    r3 = send(client, url, batch(jv, 1, [[0, 'L', {}], [900, 'B'], [1500, 'F']]))
    check(r1 and r1.get('type') == 'screenrec' and r1.get('ack') == 1 and r2 and r2.get('ack') == 2,
          f'each batch is acknowledged ({r1}, {r2})')
    check(r3 and r3.get('ack') == 1, 'a resent batch is acknowledged again')
    key, rec = rec_of(code, sr.get('load'))
    kinds = [e[1] for e in (rec or {}).get('ev', [])]
    check(rec is not None and key == f'intro/instructing#{sr["pi"]}', f'one record, keyed app/Page#index ({key})')
    check(kinds == ['L', 'B', 'F', 'O', 'H', 'V'], f'stored once, sorted by t ({kinds})')
    check(rec.get('rx') == ['live'] and rec.get('sq') == [1, 2] and rec.get('page') == 'instructing'
          and rec.get('app') == 'intro', f'record metadata ({ {k: rec.get(k) for k in ("rx", "sq", "page", "app")} })')
    send(client, url, batch(jv, 3, [[3000, 'T', 'tab', 'remove', 'disqualified', 1], [3100, 'F']]))
    _, rec = rec_of(code, sr.get('load'))
    check(not any(e[1] == 'T' for e in rec['ev']) and rec['ev'][-1][1] == 'F',
          'a client cannot inject a server T event (the rest of the batch is kept)')
    send(client, url, batch(jv, 4, 'nonsense'))
    send(client, url, batch(jv, 5, [['x', 'B'], [1, ''], [2, 'TOOLONG'], [True, 'B'], [4000, 'F']]))
    _, rec = rec_of(code, sr.get('load'))
    check(rec['ev'][-1] == [4000, 'F'] and len(rec['ev']) == 8, f'malformed events are dropped ({len(rec["ev"])})')


def test_stale(client):
    section('C. a stale tab: recorded under its own index, never answered')
    s, codes = session(1, **dict(OFF, screen_recorder=True))
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    jv = js_vars(resp.text)
    pi = jv['SCREENREC']['pi']
    r = send(client, socket_url(resp.text), batch(jv, 1, [[10, 'H']], pi=pi - 1, load='stale-load',
                                                  pg=f'before/welcome#{pi - 1}'), timeout=0.8)
    key, rec = rec_of(code, 'stale-load')
    check(r is None, 'no reply to a stale tab (oTree would deliver it to the current one)')
    check(rec is not None and rec.get('pi') == pi - 1 and key == f'before/welcome#{pi - 1}',
          f'its events are kept, keyed by the tab it came from ({key})')


def test_caps(client):
    section('D. caps')
    s, codes = session(1, **dict(OFF, screen_recorder=True))
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    jv = js_vars(resp.text)
    url = socket_url(resp.text)
    send(client, url, batch(jv, 1, [[i, 'B'] for i in range(500)]))
    _, rec = rec_of(code, jv['SCREENREC']['load'])
    check(len(rec['ev']) == screenrec.EV_MAX, f'{screenrec.EV_MAX} events per load ({len(rec["ev"])})')
    for n in range(40):
        send(client, url, batch(jv, 1, [[i, 'J', {'cls': 'x' * 400}] for i in range(300)],
                                load=f'big{n}'), timeout=0.6)
    v = pv(code)
    raw = len(json.dumps(v.get('screen_log'), separators=(',', ':')))
    drops = (v.get('participant_extra') or {}).get('screen_log_dropped')
    check(raw <= screenrec.TOTAL_MAX + 2000 and drops,
          f'the participant cap holds ({raw} chars) and drops are counted ({drops})')


def test_form(client):
    section('E. form channel: a rejected quiz submit keeps its stream')
    s, codes = session(1, **dict(OFF, screen_recorder=True))
    code = codes[0]
    resp, _ = walk_to(client, code, 'quiz')
    jv = js_vars(resp.text)
    sr = jv['SCREENREC']
    wrong = {k: ('zzz' if not str(v).startswith('t') else v) for k, v in payload_for('quiz').items()}
    final = json.dumps({'load': sr['load'], 'pi': sr['pi'], 'pg': sr['pg'],
                        'b': [[1, [[0, 'L', {}], [700, 'B'], [900, 'F']]], [2, [[1500, 'X', 'submit']]]]})
    r = client.post(path_of(resp), data=dict(wrong, screenrec_final=final), allow_redirects=True, headers=DESKTOP)
    key, rec = rec_of(code, sr['load'])
    check(page_name_of(path_of(r)) == 'quiz', f'the wrong quiz is re-shown ({page_name_of(path_of(r))})')
    check(rec is not None and rec.get('rx') == ['form'] and [e[1] for e in rec['ev']] == ['L', 'B', 'F', 'X'],
          f'the batches that rode the POST are stored ({rec and rec.get("rx")})')
    sr2 = js_vars(r.text).get('SCREENREC') or {}
    check(sr2.get('load') and sr2.get('load') != sr['load'], 'the re-shown page is a NEW load (its own id)')
    bad = json.dumps({'load': 'other', 'pi': sr['pi'] + 5, 'b': [[1, [[0, 'B']]]]})
    client.post(path_of(r), data=dict(wrong, screenrec_final=bad), allow_redirects=True, headers=DESKTOP)
    check(rec_of(code, 'other')[1] is None, 'a POSTed stream naming another page index is refused')


def test_beacon(client):
    section('F. beacon')
    s, codes = session(1, **dict(OFF, screen_recorder=True))
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    sr = js_vars(resp.text)['SCREENREC']

    def beacon(**body):
        return client.post('/screenrec_beacon', data=json.dumps(body))

    r = beacon(pc=code, load='bc1', pi=sr['pi'], pg=sr['pg'], b=[[1, [[5, 'H']]]])
    check(r.status_code == 204 and (rec_of(code, 'bc1')[1] or {}).get('rx') == ['beacon'],
          'a beacon of a reached page is stored')
    beacon(pc=code, load='bc2', pi=sr['pi'] + 3, pg='x', b=[[1, [[5, 'H']]]])
    check(rec_of(code, 'bc2')[1] is None, 'a page not reached yet is refused')
    r = beacon(pc='nobody00', load='bc3', pi=1, b=[[1, [[5, 'H']]]])
    check(r.status_code == 204, 'an unknown participant: 204, nothing stored, no error')
    s2, codes2 = session(1, **OFF)
    resp2, _ = walk_to(client, codes2[0], 'instructing')
    beacon(pc=codes2[0], load='bc4', pi=2, b=[[1, [[5, 'H']]]])
    check('screen_log' not in pv(codes2[0]), 'recorder off: a beacon is not stored')
    r = client.post('/screenrec_beacon', data='x' * 70000)
    check(r.status_code == 204, 'an oversized beacon: 204, ignored')


def test_before(client):
    section('G. the `before` pages: recorded without a socket (form channel)')
    s, codes = session(1, **dict(OFF, screen_recorder=True))
    code = codes[0]
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    sr = js_vars(resp.text).get('SCREENREC') or {}
    check(page_name_of(path_of(resp)) == 'welcome' and sr.get('pi') is not None
          and 'aidetection/screenrec.js' in resp.text, 'welcome carries SCREENREC and the script')
    check(socket_url(resp.text) is None, 'and NO live socket (Prolific `before` pages keep none)')
    check('DEVICE_UA_RULES' in js_vars(resp.text), "welcome keeps its own js_vars (merged, not replaced)")
    final = json.dumps({'load': sr['load'], 'pi': sr['pi'], 'pg': sr['pg'],
                        'b': [[1, [[0, 'L', {}], [300, 'X', 'submit']]]]})
    client.post(path_of(resp), data=dict(payload_for('welcome'), screenrec_final=final),
                allow_redirects=True, headers=DESKTOP)
    key, rec = rec_of(code, sr['load'])
    check(rec is not None and key == f'before/welcome#{sr["pi"]}' and rec['rx'] == ['form'],
          f'its stream rode the POST ({key})')


def test_size(client):
    section('H. size')
    s, codes = session(1, **dict(OFF, screen_recorder=True))
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    jv = js_vars(resp.text)
    ev = [[0, 'L', {'iw': 1280, 'ih': 720, 'ow': 1280, 'oh': 800, 'sx': 0, 'sy': 0, 'sw': 1280,
                    'sh': 800, 'al': 0, 'at': 0, 'dpr': 1, 'vis': True, 'foc': True, 'hov': True,
                    't0': 1796636551512}],
          [2182, 'B'], [4398, 'F'], [5100, 'O', 'r', 1279, 300], [5300, 'I'], [9000, 'X', 'submit']]
    send(client, socket_url(resp.text), batch(jv, 1, ev))
    _, rec = rec_of(code, jv['SCREENREC']['load'])
    n = len(json.dumps(rec, separators=(',', ':')))
    check(n < 1000, f'a normal page record is under 1 kB ({n} chars)')


def main():
    client = ot.client()
    for fn in (test_config, test_live, test_stale, test_caps, test_form, test_beacon,
               test_before, test_size):
        try:
            fn(client)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(False, f'{fn.__name__} raised {type(e).__name__}: {e}')
    fails = base._failures
    print('\n=== SUMMARY ===')
    if fails:
        print(f'{len(fails)} FAILED')
        for f in fails:
            print(f'  - {f}')
        sys.exit(1)
    print('all checks passed')


if __name__ == '__main__':
    main()
