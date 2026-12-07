#!/usr/bin/env python3
"""THE INPUT TRACER'S DERIVED COLUMNS vs WHAT THE OLD RECORDERS WROTE.

The input tracer (aidetection/inputtrace.py + _static/aidetection/inputtrace.js,
AI detection iteration 4, 2026-12-07) replaced three browser recorders:
pagewatch.js (participant.page_watch), pagetrace.js (participant.page_trace)
and telemetry_capture.js (telemetry_welcome / telemetry_quiz, which feed the
bot_* columns of scripts/format_session_data.py). Their outputs are now
DERIVED on the server from one stream, and every key must come out what the
old script wrote on the same input (Julian, 7 Dec: keep every existing column
as a derived output; prove it like iteration 3's equivalence suite).

HOW
---
`inputtrace_equivalence_fixture.json` was recorded by
`inputtrace_harness.py`: ONE harness page in real Chromium running the three
OLD scripts (frozen copies, scripts/tests/legacy_inputtrace/, as of e57f947)
and the NEW pair side by side, under Playwright's paused fake clock (all
scripts read the same time), driven by two scenarios (a person: path, clicks,
typing, paste, slider, select, blur, hidden tab, right-edge exit, re-entry,
teleport, scroll, resize, a foreign node, idle, a submit click; an agent:
values set by script with and without events, untrusted clicks, a decoy tick,
requestSubmit). For each scenario it holds what the five scripts wrote into
the form at the submit: the old page watch snapshot, the old page trace, the
old telemetry blob, and the new screen + input streams.

This test feeds the NEW streams to the production derivations and compares
with the OLD outputs, key by key, plus the bot_* columns
(format_session_data.derive_telemetry) of old and new blob. The fixture is
FROZEN ON PURPOSE (re-record it only when the old scripts' behaviour is what
changed, never to make this pass). inputtrace_browser_check.py re-runs the
harness live against the current JavaScript.

KNOWN DIFFERENCES, deliberate: the transport fields `seq` (the old count of
serialisations vs the number of batches) and `rx` (added by the server; the
old snapshot as stored carried the channel it came by). Section C pins the
derivation rules the fixture's scenarios do not reach (caps, the submit by
form.submit(), the decoy).

Prove it is not vacuous: INPUTTRACE_EQ_PERTURB=1 perturbs the derivation (the
page trace's input-jump filter lets the decoy in, the key-times cap is 1) and
the run must go red.

Run: python scripts/tests/inputtrace_legacy_equivalence_test.py   (no server)
Exit 0 = all checks passed.
"""
import json
import os
import sys

_TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS)
from _repo import REPO_ROOT  # noqa: E402,F401

from aidetection import inputtrace as it  # noqa: E402
from inputtrace_harness import events  # noqa: E402

sys.path.insert(0, os.path.join(REPO_ROOT, 'scripts'))
import format_session_data as fsd  # noqa: E402

FAILURES = []
PERTURB = os.environ.get('INPUTTRACE_EQ_PERTURB') == '1'
FIXTURE = os.path.join(_TESTS, 'inputtrace_equivalence_fixture.json')
TRANSPORT_ONLY = ('seq',)


def check(cond, msg, detail=None):
    print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
    if not cond:
        if detail:
            print(f'         {detail}')
        FAILURES.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def diff(a, b, path=''):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a:
                out.append(f'{path}.{k}: only NEW')
            elif k not in b:
                out.append(f'{path}.{k}: only OLD')
            else:
                out += diff(a[k], b[k], f'{path}.{k}')
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff(x, y, f'{path}[{i}]')
    elif a != b or type(a) is not type(b):
        out.append(f'{path}: old={json.dumps(a)[:120]} new={json.dumps(b)[:120]}')
    return out


def perturb():
    """Undo two rules of the derivation; the comparison must go red."""
    orig_jumps = it._jumps
    it._jumps = lambda ev, trace_rules: orig_jumps(ev, False)
    it.KEY_TIMES_MAX = 1


def test_fixture():
    with open(FIXTURE, encoding='utf-8') as fh:
        fx = json.load(fh)
    check(set(fx) == {'human', 'agent'}, f'the fixture holds both scenarios ({sorted(fx)})')
    for name, rec in sorted(fx.items()):
        section(f'A/B. scenario {name!r}: old outputs vs derivations of the new stream')
        ev, sev = events(rec['inputtrace']), events(rec['screenrec'])
        check(len(ev) > 20 and len(sev) >= 2 and rec.get('stopped') == 1,
              f'{name}: the streams are non-trivial and the page submitted once '
              f'({len(ev)} input, {len(sev)} screen events)')
        page = rec['pagewatch']['page']
        # telemetry_quiz: the exact old JSON
        new_blob = it.telemetry_blob(ev, sev, 'quiz')
        d = diff(rec['telemetry'], new_blob)
        check(not d, f'{name}: telemetry blob equal key for key ({len(rec["telemetry"])} keys)', d[:6])
        new_json = json.dumps(new_blob, separators=(',', ':'), ensure_ascii=False)
        check(json.loads(new_json) == rec['telemetry'] and list(json.loads(new_json)) == list(rec['telemetry']),
              f'{name}: telemetry JSON round-trips with the old key order')
        old_bot, new_bot = fsd.derive_telemetry(rec['telemetry']), fsd.derive_telemetry(new_json)
        check(old_bot == new_bot and old_bot,
              f'{name}: every bot_quiz_* column equal ({sorted(k for k in old_bot)})', diff(old_bot, new_bot)[:4])
        # page_trace: the stored old snapshot carried rx (the server's)
        old_pt = {**rec['pagetrace'], 'rx': 'form'}
        new_pt = it.page_trace_entry(ev, sev, page, ['form'], [1])
        d = [x for x in diff(old_pt, new_pt) if not any(x.startswith('.' + k + ':') for k in TRANSPORT_ONLY)]
        check(not d, f'{name}: page_trace snapshot equal but for seq ({len(old_pt)} keys)', d[:6])
        for key in ('fields', 'zero_keydown_values', 'value_without_event', 'prefilled_unchanged',
                    'carried_unchanged', 'max_input_jump', 'key_times'):
            check(old_pt[key] == new_pt[key], f'{name}: page_trace.{key} = {json.dumps(old_pt[key])[:90]}')
        # page_watch: every section
        old_pw = {**rec['pagewatch'], 'rx': 'form'}
        new_pw = it.page_watch_entry(ev, sev, page, ['form'], [1])
        for sec in ('hb', 'path', 'clk', 'der', 'win', 'focus', 'pres', 'inj'):
            d = diff(old_pw[sec], new_pw[sec])
            check(not d, f'{name}: page_watch.{sec} equal', d[:6])
        d = [x for x in diff(old_pw, new_pw) if not any(x.startswith('.' + k + ':') for k in TRANSPORT_ONLY)]
        check(not d, f'{name}: page_watch snapshot equal but for seq ({len(old_pw)} keys)', d[:6])
        # the scenario reached what it is meant to reach (presence, so the
        # equalities above are not equalities of empties)
        if name == 'human':
            check(old_pw['der']['teleports'] >= 1 and old_pw['der']['reentry_jumps'] >= 1
                  and old_pw['focus']['deps'] and any(len(i) == 3 for i in old_pw['pres']['ints'])
                  and old_pw['win']['ch'] and old_pw['inj']['n'] and len(old_pw['clk']['e']) >= 6
                  and old_pw['hb']['idle'] and rec['telemetry']['paste_detected']
                  and rec['telemetry']['tab_hidden'] and rec['telemetry']['max_input_jump'] > 50,
                  'human: teleport, re-entry, departures, an edge exit, a resize, a foreign node, '
                  'clicks, idle gaps, a paste, a hidden tab and a >50-char jump are all in it')
        else:
            check(old_pt['value_without_event'] and old_pw['hb']['n']['v'] >= 1
                  and old_pw['hb']['n']['vnp'] >= 1 and rec['telemetry']['field_max_jump'].get('decoy_box')
                  and 'decoy_box' not in old_pt['field_max_jump'],
                  'agent: values set with no event, no pointer / key before a change, and the '
                  'decoy counted by the telemetry but not by the page trace are all in it')


def test_rules():
    section('C. rules the scenarios do not reach')
    # the submit by form.submit(): the old capture wrote only every 2 s, so
    # its blob could miss up to 2 s; the derivation cuts at the exit X itself
    ev = [[0, 'L', {'t0': 5}], [100, 'k', 'age', 1, 'age'], [2500, 'k', 'age', 1, 'age'],
          [2600, 'N', {'kd': 2, 'mm': 0}], [2600, 'X', 'script'], [2700, 'k', '', 1]]
    b = it.telemetry_blob(ev, [], 'quiz')
    check(b['key_times'] == [100, 2500] and b['time_on_page_ms'] == 2600 and b['keydown_count'] == 2,
          f'telemetry is cut at the page exit (X), whatever submitted it ({b["key_times"]}, {b["time_on_page_ms"]})')
    # caps: the old 400 key times, 500 hand-back events (+ the exact overflow)
    ev = [[0, 'L', {'t0': 1}]] + [[i + 1, 'k', 'f', 1, 'f'] for i in range(700)] + \
         [[800, 'N', {'kd': 700, 'hp': 700, 'hn': {'k': 700}}]]
    b = it.telemetry_blob(ev, [], 'quiz')
    pw = it.page_watch_entry(ev, [], 'intro/quiz#7')
    check(len(b['key_times']) == 400 and b['keydown_count'] == 700,
          f'key times capped at 400, the count exact ({len(b["key_times"])}, {b["keydown_count"]})')
    check(len(pw['hb']['e']) == 500 and pw['hb']['overflow'] == 200 and pw['hb']['n']['k'] == 700,
          f'hand-back events capped at 500 with the exact overflow ({len(pw["hb"]["e"])}, {pw["hb"]["overflow"]})')
    # the page trace's field filter vs the telemetry's
    ev = [[0, 'L', {}], [10, 'E', 'i', 'hp', 2, 'c', 1], [20, 'E', 'i', '', 9, '', 0],
          [30, 'E', 'i', 'age', 3, 't', 4]]
    check(it._jumps(ev, False) == (9, {'hp': 2, '': 9, 'age': 3}) and it._jumps(ev, True) == (3, {'age': 3}),
          'telemetry counts every input (decoy, unnamed), the page trace only named non-decoy fields')
    check(it._fields(ev) == {'age': {'keydowns': 0, 'inputs': 1, 'changes': 0, 'set_without_keydown': 1,
                                     'pointer_before_change': 0, 'no_pointer_before_change': 0}},
          'per-field counts: the decoy and unnamed controls are not fields; a value with no keydown is counted')
    # no JavaScript: nothing arrived, nothing derived
    check(it.telemetry_blob([], [], 'quiz')['key_times'] == [], 'an empty stream derives an empty blob')


def main():
    if PERTURB:
        print('*** INPUTTRACE_EQ_PERTURB=1: the derivation is perturbed, this run MUST fail ***')
        perturb()
    test_fixture()
    test_rules()
    section('SUMMARY')
    if FAILURES:
        print(f'  {len(FAILURES)} CHECK(S) FAILED:')
        for f in FAILURES:
            print(f'    - {f}')
        sys.exit(1)
    print('  ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
