"""THE INPUT TRACER'S STREAM (aidetection/inputtrace.py, AI detection
iteration 4, 2026-12-07): where it runs, what reaches `participant.input_log`
by which channel, and the old columns DERIVED from it on the server.

Boots oTree in-process in PRODUCTION mode (aidetection_test.py's harness) and
drives real pages: GET/POST through oTree's ASGI app, the page's own live
websocket for the browser's batches, the beacon route.

  A  config: the key, the field, the compat aliases; everything off = no
     INPUTTRACE, no script, an inputtrace message ignored, nothing stored
  B  the Prolific profile (telemetry_behaviour_capture only): the tracer on
     the welcome and the quiz page ONLY, welcome keeps NO live socket; the
     welcome POST's stream derives telemetry_welcome (Player + participant),
     the quiz's accepted POST telemetry_quiz; the bot_* columns read them
  C  one release of compatibility: an old cached page's posted
     telemetry_welcome blob is kept when no stream came; no JavaScript at all
     = blank ("not measured")
  D  every page (input_tracer + page_watch + page_trace, the lab's keys):
     live batches stored once per (load, seq) and acknowledged; page_watch and
     page_trace entries derived for the load, the screen half following the
     screen recorder's batches; a `before` page has its socket
  E  form channel on a REJECTED quiz submit; beacon for a reached page only;
     a stale tab recorded under its own index, unanswered
  F  caps: events per load, characters per participant (stub + counter)
  G  old cached page watch / page trace messages and beacons still stored

Run:  python scripts/tests/inputtrace_stream_test.py       (no server needed)
Exit 0 = all checks passed.
"""
import json
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)

import aidetection_test as base  # noqa: E402  (boots oTree in-process)
from aidetection_test import (DESKTOP, check, js_vars, path_of, page_name_of,  # noqa: E402
                              payload_for, pv, section, send, session, socket_url, walk_to)

import settings  # noqa: E402
from aidetection import config as dcfg, inputtrace  # noqa: E402
from inputtrace_harness import events  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(_TESTS_DIR)))
import format_session_data as fsd  # noqa: E402

ot = base.ot
OFF = dict(input_tracer=False, page_watch=False, page_trace=False,
           telemetry_behaviour_capture=False)
EVERY = dict(input_tracer=True, page_watch=True, page_trace=True)
with open(os.path.join(_TESTS_DIR, 'inputtrace_equivalence_fixture.json'), encoding='utf-8') as _fh:
    FIXTURE = json.load(_fh)


def batch(jv, seq, ev, **over):
    it = jv.get('INPUTTRACE') or {}
    m = dict(type='inputtrace', pi=it.get('pi'), load=it.get('load'), pg=it.get('pg'), seq=seq, ev=ev)
    m.update(over)
    return m


def rec_of(code, load, field='input_log'):
    for key, rec in (pv(code).get(field) or {}).items():
        if isinstance(rec, dict) and rec.get('load') == load:
            return key, rec
    return None, None


def final_for(jv, ev, name='INPUTTRACE'):
    c = jv.get(name) or {}
    return json.dumps({'load': c.get('load'), 'pi': c.get('pi'), 'pg': c.get('pg'), 'b': [[1, ev]]})


def player_field(app, code, field):
    """A Player column of the participant's row in `app` (round 1), read in a
    fresh session (aidetection2_test.before_row's pattern)."""
    from otree.database import DBSession
    from otree.models import Participant
    mod = __import__(app)
    db = DBSession()
    try:
        part = db.query(Participant).filter_by(code=code).one()
        row = db.query(mod.Player).filter_by(participant_id=part.id, round_number=1).one()
        return row.field_maybe_none(field)
    finally:
        db.close()


def test_config(client):
    section('A. config, field, aliases; everything off = nothing')
    d = dcfg.flat_defaults()
    check(d.get('input_tracer') is False and d.get('page_watch') is False and d.get('page_trace') is False,
          'input_tracer ships False; page_watch / page_trace stay as (False) compat aliases')
    check(dcfg.RECORD_ALL.get('input_tracer') is True and dcfg.LAB_RECORD.get('input_tracer') is True,
          'RECORD_ALL / LAB_RECORD (the lab) run the tracer on every page')
    check('input_log' in settings.PARTICIPANT_FIELDS, 'PARTICIPANT_FIELDS carries input_log')
    check(inputtrace.scope({'page_watch': True}) == 'all' and inputtrace.scope({'page_trace': True}) == 'all'
          and inputtrace.scope({'telemetry_behaviour_capture': True}) == 'telemetry'
          and inputtrace.scope({}) == '', 'the old keys switch the tracer on (aliases); a frozen config reads off')
    s, codes = session(1, **OFF)
    resp, seen = walk_to(client, codes[0], 'quiz')
    for page, html in seen:
        check('INPUTTRACE' not in js_vars(html) and 'aidetection/inputtrace.js' not in html,
              f'OFF: {page} has no INPUTTRACE config and no inputtrace.js')
    url = socket_url(resp.text)
    r = send(client, url, dict(type='inputtrace', pi=1, load='x1', seq=1, ev=[[1, 'k', '', 1]]), timeout=0.8)
    rb = client.post('/inputtrace_beacon', data=json.dumps({'pc': codes[0], 'load': 'x2', 'pi': 1,
                                                            'b': [[1, [[1, 'k', '', 1]]]]}))
    check(r is None and rb.status_code == 204 and 'input_log' not in pv(codes[0]),
          'OFF: an inputtrace message and a beacon are ignored, nothing stored')


def test_prolific(client):
    section('B. Prolific (telemetry only): welcome + quiz only; telemetry derived')
    s, codes = session(1, **dict(OFF, telemetry_behaviour_capture=True))
    code = codes[0]
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    jv = js_vars(resp.text)
    it = jv.get('INPUTTRACE') or {}
    check(page_name_of(path_of(resp)) == 'welcome' and it.get('load') == (jv.get('SCREENREC') or {}).get('load')
          and 'aidetection/inputtrace.js' in resp.text,
          'welcome carries INPUTTRACE (the screen recorder\'s load id) and loads inputtrace.js')
    check(resp.text.index('aidetection/screenrec.js') < resp.text.index('aidetection/inputtrace.js'),
          'inputtrace.js loads after screenrec.js (its clock, load id and transport)')
    check(socket_url(resp.text) is None, 'and NO live socket (Enter in a field keeps submitting)')
    check('telemetry_capture.js' not in resp.text and 'name="telemetry_welcome"' not in resp.text,
          'the old capture script and its hidden input are gone')
    human = FIXTURE['human']
    ev, sev = events(human['inputtrace']), events(human['screenrec'])
    client.post(path_of(resp), data=dict(payload_for('welcome'),
                                         inputtrace_final=final_for(jv, ev),
                                         screenrec_final=final_for(jv, sev, 'SCREENREC')),
                allow_redirects=True, headers=DESKTOP)
    v = pv(code)
    want = inputtrace.telemetry_blob(ev, sev, 'welcome')
    got = v.get('telemetry_welcome') or ''
    check(got and json.loads(got) == want, f'participant.telemetry_welcome derived from the stream ({len(got)} chars)')
    check(player_field('before', code, 'telemetry_welcome') == got, 'before.Player.telemetry_welcome holds the same blob')
    old = dict(human['telemetry'], page='welcome')
    check(fsd.derive_telemetry(got) == fsd.derive_telemetry(old) and fsd.derive_telemetry(got)['paste_detected'],
          'its bot_welcome_* columns equal the old capture\'s on the same input')
    resp, seen = walk_to(client, code, 'quiz')
    names = [p for p, _ in seen]
    on = [p for p, h in seen if 'aidetection/inputtrace.js' in h]
    check(on == ['quiz'] and 'instructing' in names,
          f'between welcome and the quiz only the quiz runs the tracer ({on} of {names})')
    jq = js_vars(resp.text)
    agent = FIXTURE['agent']
    aev, asev = events(agent['inputtrace']), events(agent['screenrec'])
    r = client.post(path_of(resp), data=dict(payload_for('quiz'), inputtrace_final=final_for(jq, aev),
                                             screenrec_final=final_for(jq, asev, 'SCREENREC')),
                    allow_redirects=True, headers=DESKTOP)
    got = pv(code).get('telemetry_quiz') or ''
    check(page_name_of(path_of(r)) != 'quiz' and got and json.loads(got) == agent['telemetry'],
          'the accepted quiz POST derives telemetry_quiz: the old capture\'s exact blob on that input')
    check(player_field('intro', code, 'telemetry_quiz') == got, 'intro.Player.telemetry_quiz holds the same blob')


def test_compat_and_nojs(client):
    section('C. an old cached page\'s posted blob (one release); no JavaScript = blank')
    s, codes = session(2, **dict(OFF, telemetry_behaviour_capture=True))
    old_blob = json.dumps(FIXTURE['human']['telemetry'])
    resp = client.get(f'/InitializeParticipant/{codes[0]}', allow_redirects=True, headers=DESKTOP)
    client.post(path_of(resp), data=dict(payload_for('welcome'), telemetry_welcome=old_blob),
                allow_redirects=True, headers=DESKTOP)
    check(pv(codes[0]).get('telemetry_welcome') == old_blob,
          'an old page (telemetry_capture.js, no stream) keeps its posted blob')
    resp = client.get(f'/InitializeParticipant/{codes[1]}', allow_redirects=True, headers=DESKTOP)
    r = client.post(path_of(resp), data=payload_for('welcome'), allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(r)) != 'welcome' and pv(codes[1]).get('telemetry_welcome') == ''
          and player_field('before', codes[1], 'telemetry_welcome') in ('', None),
          'no JavaScript: the page advances, telemetry_welcome stays blank ("not measured")')


def test_every_page(client):
    section('D. every page (the lab\'s keys): live, derived page_watch / page_trace')
    s, codes = session(1, **EVERY)
    code = codes[0]
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    check('INPUTTRACE' in js_vars(resp.text) and socket_url(resp.text) is not None,
          'a `before` page runs the tracer AND has its live socket (every-page scope)')
    resp, seen = walk_to(client, code, 'instructing')
    check(all('aidetection/inputtrace.js' in h for _, h in seen), f'every page met runs the tracer ({[p for p, _ in seen]})')
    jv = js_vars(resp.text)
    url = socket_url(resp.text)
    human = FIXTURE['human']
    ev, sev = events(human['inputtrace']), events(human['screenrec'])
    half = len(ev) // 2
    r1 = send(client, url, batch(jv, 1, ev[:half]))
    r2 = send(client, url, batch(jv, 2, ev[half:]))
    r3 = send(client, url, batch(jv, 1, ev[:half]))
    check(r1 and r1.get('type') == 'inputtrace' and r1.get('ack') == 1 and r2 and r2.get('ack') == 2
          and r3 and r3.get('ack') == 1, f'batches acknowledged, a resend too ({r1}, {r2}, {r3})')
    key, rec = rec_of(code, jv['INPUTTRACE']['load'])
    check(rec is not None and key == f'intro/instructing#{jv["INPUTTRACE"]["pi"]}' and len(rec['ev']) == len(ev)
          and rec['sq'] == [1, 2], f'stored once per (load, seq), keyed app/Page#index ({key}, {len(rec["ev"]) if rec else 0})')
    lk = inputtrace.url_key(key)
    check(lk == f'Introduction/instructing#{jv["INPUTTRACE"]["pi"]}',
          f'the derived entries keep the old scripts\' key (the app name in the URL: {lk})')
    pt = (pv(code).get('page_trace') or {}).get(lk)
    check(pt and pt['page'] == lk and pt['fields'] == human['pagetrace']['fields'] and pt['key_times'] == human['pagetrace']['key_times'],
          'page_trace[key] derived: the old per-field trace on that input')
    pw = (pv(code).get('page_watch') or {}).get(lk)
    check(pw and pw['hb'] == human['pagewatch']['hb'] and pw['der'] == human['pagewatch']['der']
          and pw['focus']['deps'] == [], 'page_watch[key] derived: the input half now, no window half yet')
    sm = dict(type='screenrec', pi=jv['SCREENREC']['pi'], load=jv['SCREENREC']['load'], pg=jv['SCREENREC']['pg'],
              seq=1, ev=sev)
    send(client, url, sm)
    pw = (pv(code).get('page_watch') or {}).get(lk)
    check(pw and pw['focus'] == human['pagewatch']['focus'] and pw['win'] == human['pagewatch']['win']
          and pw['pres'] == human['pagewatch']['pres'] and pw['inj'] == human['pagewatch']['inj'],
          'the screen recorder\'s batch fills the window half (focus, win, pres, inj) of the same entry')


def test_form_beacon_stale(client):
    section('E. form channel on a rejected quiz; beacon; a stale tab')
    s, codes = session(1, **EVERY)
    code = codes[0]
    resp, _ = walk_to(client, code, 'quiz')
    jv = js_vars(resp.text)
    wrong = {k: ('zzz' if not str(v).startswith('t') else v) for k, v in payload_for('quiz').items()}
    ev = [[0, 'L', {'t0': 1}], [400, 'k', 'q1', 1], [900, 'SB', {'d': 880, 'k': 'd', 'via': 'click'}],
          [910, 'X', 'submit']]
    r = client.post(path_of(resp), data=dict(wrong, inputtrace_final=final_for(jv, ev)),
                    allow_redirects=True, headers=DESKTOP)
    key, rec = rec_of(code, jv['INPUTTRACE']['load'])
    check(page_name_of(path_of(r)) == 'quiz' and rec is not None and rec['rx'] == ['form']
          and [e[1] for e in rec['ev']] == ['L', 'k', 'SB', 'X'],
          f'the wrong quiz is re-shown and the stream that rode its POST is stored ({rec and rec.get("rx")})')
    j2 = js_vars(r.text)
    check(j2['INPUTTRACE']['load'] != jv['INPUTTRACE']['load'], 'the re-shown quiz is a new load')
    bad = json.dumps({'load': 'other', 'pi': j2['INPUTTRACE']['pi'] + 4, 'b': [[1, [[0, 'k', '', 1]]]]})
    client.post(path_of(r), data=dict(wrong, inputtrace_final=bad), allow_redirects=True, headers=DESKTOP)
    check(rec_of(code, 'other')[1] is None, 'a POSTed stream naming another page index is refused')
    pi = j2['INPUTTRACE']['pi']

    def beacon(**body):
        return client.post('/inputtrace_beacon', data=json.dumps(body))
    rb = beacon(pc=code, load='bc1', pi=pi, pg='intro/quiz', b=[[1, [[5, 'k', '', 1]]]])
    check(rb.status_code == 204 and (rec_of(code, 'bc1')[1] or {}).get('rx') == ['beacon'],
          'a beacon of a reached page is stored')
    beacon(pc=code, load='bc2', pi=pi + 3, b=[[1, [[5, 'k', '', 1]]]])
    check(rec_of(code, 'bc2')[1] is None, 'a page not reached yet is refused')
    check(client.post('/inputtrace_beacon', data='x' * 70000).status_code == 204, 'an oversized beacon: 204, ignored')
    r = send(client, socket_url(r.text), batch(j2, 1, [[10, 'k', '', 1]], pi=pi - 1, load='stale1',
                                               pg=f'intro/instructing#{pi - 1}'), timeout=0.8)
    key, rec = rec_of(code, 'stale1')
    check(r is None and rec is not None and rec['pi'] == pi - 1,
          f'a stale tab: recorded under its own index, no reply ({key})')


def test_caps(client):
    section('F. caps')
    s, codes = session(1, **dict(OFF, input_tracer=True))
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    jv = js_vars(resp.text)
    url = socket_url(resp.text)
    for i in range(7):
        send(client, url, batch(jv, i + 1, [[i * 1000 + j, 'P', j, j] for j in range(1000)]))
    _, rec = rec_of(code, jv['INPUTTRACE']['load'])
    check(rec and len(rec['ev']) == inputtrace.EV_MAX, f'{inputtrace.EV_MAX} events per load ({len(rec["ev"]) if rec else 0})')
    for n in range(12):
        send(client, url, batch(jv, 1, [[j, 'E', 'i', 'x' * 60, j, 't', 0] for j in range(5000)],
                                load=f'big{n}'), timeout=1.5)
    v = pv(code)
    raw = len(json.dumps(v.get('input_log'), separators=(',', ':')))
    drops = (v.get('participant_extra') or {}).get('input_log_dropped')
    check(raw <= inputtrace.TOTAL_MAX + 5000 and drops,
          f'the participant cap holds ({raw} chars) and drops are counted ({drops})')


def test_legacy(client):
    section('G. old cached page watch / page trace messages and beacons (one release)')
    s, codes = session(1, **EVERY)
    code = codes[0]
    resp, _ = walk_to(client, code, 'instructing')
    idx = int(path_of(resp).rstrip('/').split('/')[-1])
    send(client, socket_url(resp.text), {'type': 'pagetrace', 'trace': {
        'page': f'intro/instructing#{idx}', 't_epoch': 5, 'dur': 10, 'seq': 1}}, timeout=1)
    r = client.post('/pagetrace_beacon', data=json.dumps(
        {'pc': code, 'trace': {'page': 'before/welcome#1', 't_epoch': 3, 'dur': 50, 'seq': 4}}))
    pt = pv(code).get('page_trace') or {}
    check(r.status_code == 204 and pt.get(f'intro/instructing#{idx}', {}).get('rx') == 'live'
          and pt.get('before/welcome#1', {}).get('rx') == 'beacon',
          f'an old page trace live snapshot and beacon are stored ({sorted(pt)})')


def main():
    client = ot.client()
    for fn in (test_config, test_prolific, test_compat_and_nojs, test_every_page,
               test_form_beacon_stale, test_caps, test_legacy):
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
