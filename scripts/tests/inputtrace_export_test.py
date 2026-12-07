#!/usr/bin/env python3
"""page_watch / page_trace BUILT AT EXPORT (aidetection/inputtrace.py,
iteration 4b, 2026-12-07, Julian: stop storing them during the study).

Iteration 4 (5a4b66f) wrote both columns into participant.vars as every batch
arrived. Since 4b nothing stores them: oTree's wide export rows
(otree.export.get_rows_for_wide_csv, the one source of /ExportWide,
/api/export_wide and Download data) get them built from input_log +
screen_log (inputtrace.install_export_derivation). The analyst must see
EXACTLY what iteration 4 stored.

  A  EQUIVALENCE: inputtrace_export_fixture.json holds a real lab
     participant recorded on 5a4b66f (real prodserver, real Chromium,
     instructions + a real quiz + the task page; recorder:
     inputtrace_export_fixture_record.py) with the streams AND the copies
     iteration 4 stored. Built from those streams, page_watch and page_trace
     are byte for byte (key order included) what it stored.
  B  THE EXPORT: that participant's streams in a lab session's row; the wide
     export rows and Download data's SENSITIVE table carry the stored copies'
     exact values in participant.page_watch / participant.page_trace.
  C  an old session's row that STORED copies keeps them (never rebuilt);
     a session with the keys off exports them blank even with streams; a
     participant with no stream exports them blank.
  D  LIVE: a lab participant's batches over the real socket and the POST:
     input_log grows, participant.vars never gets page_watch / page_trace,
     the export has an entry for every page met.
  E  the wrapper is installed once and never breaks an empty export.

Run:  python scripts/tests/inputtrace_export_test.py       (no server needed)
Exit 0 = all checks passed.
"""
import json
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)

import aidetection_test as base  # noqa: E402  (boots oTree in-process)
from aidetection_test import (DESKTOP, check, js_vars, path_of, payload_for, pv,  # noqa: E402
                              section, send, socket_url, walk_to)

from aidetection import inputtrace  # noqa: E402
from inputtrace_harness import events  # noqa: E402

ot = base.ot
with open(os.path.join(_TESTS_DIR, 'inputtrace_export_fixture.json'), encoding='utf-8') as _fh:
    FX = json.load(_fh)
with open(os.path.join(_TESTS_DIR, 'inputtrace_equivalence_fixture.json'), encoding='utf-8') as _fh:
    HARNESS = json.load(_fh)
FIELDS = ('page_watch', 'page_trace')


def dumps(x):
    return json.dumps(x, separators=(',', ':'))


def lab_session(n=1, **fields):
    s = ot.create_session('lab', num_participants=n, modified_session_config_fields=fields)
    return s, ot.participant_codes(s)


def set_vars(code, **values):
    from otree.database import DBSession
    from otree.models import Participant
    db = DBSession()
    try:
        p = db.query(Participant).filter_by(code=code).one()
        for k, v in values.items():
            p.vars[k] = v
        p._vars.changed()
        db.commit()
    finally:
        db.close()


def export_rows(session_code=None):
    """oTree's wide export rows (the function /ExportWide and /api/export_wide
    call), read the way Download data reads them (no autoflush, rolled back)."""
    from otree import export
    from otree.database import db
    sess = db._db
    try:
        with sess.no_autoflush:
            return export.get_rows_for_wide_csv(session_code)
    finally:
        sess.rollback()


def row_of(rows, code):
    head = rows[0]
    for row in rows[1:]:
        if row[head.index('participant.code')] == code:
            return dict(zip(head, row))
    return None


def test_equivalence():
    section('A. built from the streams = what iteration 4 stored (a real lab participant)')
    check(FX.get('recorded_on', '').startswith('5a4b66f') and FX['config'] == 'lab'
          and len(FX['input_log']) >= 5 and FX['page_watch'] and FX['page_trace'],
          f'the fixture: a lab participant on 5a4b66f, {len(FX["input_log"])} page loads '
          f'({[w[1] for w in FX["walk"]]})')
    for f in FIELDS:
        built = inputtrace.build_export_field(f, FX['input_log'], FX['screen_log'])
        check(dumps(built) == dumps(FX[f]),
              f'{f}: built at export == stored by iteration 4, byte for byte, key order included '
              f'({len(dumps(built or {}))} chars, {sorted(built or {})})')


def test_export():
    section('B. the export rows and Download data carry the stored values')
    s, codes = lab_session(1)
    code = codes[0]
    set_vars(code, input_log=FX['input_log'], screen_log=FX['screen_log'])
    v = pv(code)
    check('page_watch' not in v and 'page_trace' not in v and v.get('input_log'),
          'the participant holds the streams only (no stored copy)')
    row = row_of(export_rows(s.code), code)
    for f in FIELDS:
        check(row is not None and dumps(row[f'participant.{f}']) == dumps(FX[f]),
              f'wide export participant.{f} == what iteration 4 stored')
    from core import data_download
    parts = data_download._read_export()
    table = next(p['table'] for p in parts if p['kind'] == 'SENSITIVE')
    drow = row_of(table, code)
    for f in FIELDS:
        check(drow is not None and dumps(drow[f'participant.{f}']) == dumps(FX[f]),
              f'Download data SENSITIVE participant.{f} == what iteration 4 stored')
    import csv
    import io
    buf = io.StringIO()
    from otree import export
    export.export_wide(buf, session_code=s.code)
    csv_rows = list(csv.reader(io.StringIO(buf.getvalue())))
    crow = row_of(csv_rows, code)
    check(crow is not None and crow['participant.page_watch'] == str(FX['page_watch'])
          and crow['participant.page_trace'] == str(FX['page_trace']),
          'the /ExportWide CSV (export_wide) writes the same cell oTree wrote for a stored dict')


def test_stored_and_off():
    section('C. a stored copy wins; keys off = blank; no stream = blank')
    s, codes = lab_session(3)
    stored = {'Introduction/quiz#7': {'v': 5, 'page': 'Introduction/quiz#7', 'stored': True}}
    set_vars(codes[0], input_log=FX['input_log'], screen_log=FX['screen_log'],
             page_watch=stored, page_trace=stored)
    set_vars(codes[1], input_log=FX['input_log'], screen_log=FX['screen_log'])
    rows = export_rows(s.code)
    r0, r1, r2 = (row_of(rows, c) for c in codes)
    check(r0['participant.page_watch'] == stored and r0['participant.page_trace'] == stored,
          'a session run on iteration 4 (copies stored): the stored copies are exported, not rebuilt')
    check(dumps(r1['participant.page_watch']) == dumps(FX['page_watch']),
          'its neighbour without copies gets them built (the paired presence)')
    check(r2['participant.page_watch'] == '' and r2['participant.page_trace'] == '',
          'a participant with no stream (no JavaScript): blank, as before')
    s2, codes2 = lab_session(1, page_watch=False, page_trace=False)
    set_vars(codes2[0], input_log=FX['input_log'], screen_log=FX['screen_log'])
    r = row_of(export_rows(s2.code), codes2[0])
    check(r['participant.page_watch'] == '' and r['participant.page_trace'] == ''
          and r['participant.input_log'],
          'keys off (input_tracer alone, e.g. Prolific): no page_watch / page_trace, the stream exports')


def test_live(client):
    section('D. live: nothing stored during the study, the export has every page')
    s, codes = lab_session(1)
    code = codes[0]
    resp, seen = walk_to(client, code, 'instructing')
    jv = js_vars(resp.text)
    human = HARNESS['human']
    ev, sev = events(human['inputtrace']), events(human['screenrec'])
    r = send(client, socket_url(resp.text), dict(type='inputtrace', pi=jv['INPUTTRACE']['pi'],
                                                 load=jv['INPUTTRACE']['load'], pg=jv['INPUTTRACE']['pg'],
                                                 seq=1, ev=ev))
    send(client, socket_url(resp.text), dict(type='screenrec', pi=jv['SCREENREC']['pi'],
                                             load=jv['SCREENREC']['load'], pg=jv['SCREENREC']['pg'],
                                             seq=1, ev=sev))
    v = pv(code)
    names = [p for p, _ in seen]
    check(r and r.get('ack') == 1 and v.get('input_log') and len(v['input_log']) >= 1,
          f'batches acknowledged and stored in input_log ({sorted(v.get("input_log") or {})})')
    check('page_watch' not in v and 'page_trace' not in v,
          f'participant.vars never gets page_watch / page_trace ({sorted(k for k in v if k.startswith("page_"))})')
    row = row_of(export_rows(s.code), code)
    pw, pt = row['participant.page_watch'], row['participant.page_trace']
    lk = inputtrace.url_key(f'intro/instructing#{jv["INPUTTRACE"]["pi"]}')
    check(isinstance(pw, dict) and lk in pw and pw[lk]['hb'] == human['pagewatch']['hb']
          and pw[lk]['focus'] == human['pagewatch']['focus'] and pw[lk]['win'] == human['pagewatch']['win'],
          f'the export\'s page_watch[{lk}]: input half and window half of that load')
    check(isinstance(pt, dict) and pt.get(lk, {}).get('fields') == human['pagetrace']['fields'],
          f'the export\'s page_trace[{lk}]: the per-field trace')
    keys_met = [k for k in pw]
    check(len(keys_met) == len(v['input_log']), f'one entry per stored page load ({keys_met}; walk {names})')


def test_wrapper():
    section('E. the wrapper')
    from otree import export
    check(getattr(export.get_rows_for_wide_csv, '_aidetection_export', False)
          and inputtrace.install_export_derivation() == 'already',
          'otree.export.get_rows_for_wide_csv is wrapped once (a second install is a no-op)')
    check(inputtrace.add_export_fields([[]]) == [[]] and inputtrace.add_export_fields([]) == [],
          'an empty export ([[]], no participants) passes through untouched')
    head = ['participant.code', 'participant.page_watch', 'participant.input_log', 'session.code']
    check(inputtrace.add_export_fields([head, ['p1', '', 'not-a-dict', 'nosuchsession']])[1][1] == '',
          'a row the derivation cannot read keeps oTree\'s value (never raises)')


def main():
    client = ot.client()
    for fn in (test_equivalence, test_export, test_stored_and_off, lambda: test_live(client), test_wrapper):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(False, f'{getattr(fn, "__name__", "test")} raised {type(e).__name__}: {e}')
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
