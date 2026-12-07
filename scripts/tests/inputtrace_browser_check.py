#!/usr/bin/env python3
"""THE INPUT TRACER IN A REAL BROWSER (aidetection/inputtrace.py +
_static/aidetection/inputtrace.js, AI detection iteration 4, 2026-12-07).

  1 EQUIVALENCE, LIVE: inputtrace_harness.py runs the three OLD recorders
    (frozen copies, scripts/tests/legacy_inputtrace/) and the new pair on one
    page under a paused fake clock, drives a person-like and an agent-like
    scenario, and the server's derivations of the new streams must equal
    what the old scripts wrote: the telemetry blob and its bot_* columns,
    the page trace, every page watch section. (The in-process
    inputtrace_legacy_equivalence_test.py replays a recorded copy of this.)
  2 THE LAB, real prodserver, real Chromium, real input: the tracer on every
    page with its live socket (batches acknowledged); input_log holds an
    entry for every page met, and so do page_watch and page_trace IN THE
    EXPORT (/api/export_wide; never stored in participant.vars since
    2026-12-07); the quiz's real clicks, path and keys reach page_watch and
    telemetry_quiz; a person is not input_suspect; nothing visible; no
    foreign node noted on the template's own pages.
  3 PROLIFIC (the shipped profile, input_tracer on since 2026-12-07): the
    tracer on EVERY page met, the `before` pages without a socket (their
    stream rides the POST); input_log has every page; telemetry_welcome /
    telemetry_quiz derived; no page_watch / page_trace (their keys are off).
  4 NO JAVASCRIPT: welcome submits, telemetry_welcome stays blank.

Run (needs Playwright, requests and oTree):
    python scripts/tests/inputtrace_browser_check.py
Exit 0 = all checks passed.
"""
import json
import os
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

from playwright.sync_api import sync_playwright  # noqa: E402

from aidetection import inputtrace as it  # noqa: E402
from aidetection2_browser_check import DESKTOP_UA, SUBMIT, wait, where  # noqa: E402
from inputtrace_harness import events, run_scenarios  # noqa: E402
from inputtrace_legacy_equivalence_test import diff  # noqa: E402
from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import (Server, _failures, api_session, check as _check,  # noqa: E402
                              exported_participant, participant_codes, participant_vars, section)

sys.path.insert(0, os.path.dirname(_TESTS_DIR))
import format_session_data as fsd  # noqa: E402


def check(cond, msg, detail=None):
    if not cond and detail:
        print(f'         {detail}')
    return _check(cond, msg)


def pvars(server, sess, code, names):
    return participant_vars(server, sess, names).get(code) or {}


def test_equivalence():
    section('1. equivalence, live: the old recorders vs the derivations, same input, same clock')
    res = run_scenarios()
    for name, rec in sorted(res.items()):
        ev, sev = events(rec['inputtrace']), events(rec['screenrec'])
        check(rec.get('stopped') == 1 and len(ev) > 20, f'1 {name}: the page submitted once with a real stream ({len(ev)} events)')
        blob = it.telemetry_blob(ev, sev, 'quiz')
        d = diff(rec['telemetry'], blob)
        check(not d and list(blob) == list(rec['telemetry']),
              f'1 {name}: telemetry blob equal, key order too', d[:5])
        check(fsd.derive_telemetry(rec['telemetry']) == fsd.derive_telemetry(json.dumps(blob)),
              f'1 {name}: bot_quiz_* columns equal')
        page = rec['pagewatch']['page']
        d = [x for x in diff({**rec['pagetrace'], 'rx': 'form'}, it.page_trace_entry(ev, sev, page, ['form'], [1]))
             if not x.startswith('.seq:')]
        check(not d, f'1 {name}: page trace equal but for seq', d[:5])
        pw = it.page_watch_entry(ev, sev, page, ['form'], [1])
        for sec in ('hb', 'path', 'clk', 'der', 'win', 'focus', 'pres', 'inj'):
            d = diff(rec['pagewatch'][sec], pw[sec])
            check(not d, f'1 {name}: page_watch.{sec} equal', d[:5])


def real_quiz(page):
    """Answer the quiz like a person: a mouse path, a real click on each
    answer, a key, a real click on Next."""
    page.mouse.move(640, 200)
    for i in range(10):
        page.mouse.move(640 - i * 20, 200 + i * 15)
        time.sleep(0.02)
    for n, v in CORRECT.items():
        loc = page.locator(f'input[name="{n}"][value="{v}"]')
        if loc.count():
            loc.first.check()
        else:
            page.locator(f'[name="{n}"]').first.fill(str(v))
        time.sleep(0.15)
    page.keyboard.press('Tab')
    time.sleep(0.3)
    with page.expect_navigation(timeout=30000):
        page.locator('input.next-button, button.next-button').first.click()


def walk(page, until, on_page=None, max_steps=40):
    met = []
    for _ in range(max_steps):
        page.wait_for_load_state('networkidle')
        app, name, idx = where(page)
        if name is None:
            return met
        if not met or met[-1] != (app, name, idx):
            met.append((app, name, idx))
        if name == until:
            return met
        if on_page and on_page(name):
            continue
        if name == 'welcome':
            page.mouse.move(400, 300)
            page.mouse.move(420, 320, steps=5)
            if page.locator('input[name=consent][value=True]').count():
                page.locator('input[name=consent][value=True]').check()
        if name == 'ConfirmProlificID':
            page.locator('[name=participant_id_external]').fill('INPUTTRACE01')
        time.sleep(0.3)
        with page.expect_navigation(timeout=30000):
            page.evaluate(SUBMIT)
    return met


def test_lab(browser, server):
    section('2. the lab: the tracer on every page, live, derived columns for every page met')
    sess = api_session(server, 'lab', 1)
    code = participant_codes(server, sess)[0]
    page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    acked = {}

    def on_page(name):
        if name == 'instructing' and 'instructing' not in acked:
            page.mouse.move(300, 300)
            page.mouse.move(500, 400, steps=8)
            acked['instructing'] = wait(lambda: page.evaluate(
                '() => !!window.__inputtrace && window.__inputtrace.pending().length === 0'), timeout=10)
            acked['socket'] = page.evaluate("() => typeof window.liveSend === 'function'")
            return False
        if name == 'quiz':
            real_quiz(page)
            return True
        return False
    met = walk(page, 'GameStart', on_page)
    names = [n for _, n, _ in met]
    check('quiz' in names and names[-1] == 'GameStart', f'2 walked through the quiz to the task ({names})')
    check(acked.get('instructing') and acked.get('socket'),
          f'2 instructing: the live socket acknowledged every batch ({acked})')
    time.sleep(2.5)
    v = pvars(server, sess, code, ['input_log', 'page_watch', 'page_trace', 'telemetry_quiz',
                                    'telemetry_welcome', 'screen_log', 'input_suspect',
                                    'input_teleports', 'input_untrusted'])
    check(v.get('input_log') and not v.get('page_watch') and not v.get('page_trace'),
          '2 participant.vars holds the stream, never page_watch / page_trace')
    check(v.get('input_suspect') == '' and v.get('input_untrusted') == 0,
          f'2 a person (real Chromium input) is not input_suspect, no untrusted click '
          f'({ {k: v.get(k) for k in ("input_suspect", "input_untrusted", "input_teleports")} })')
    ex = exported_participant(server, sess, code, ['page_watch', 'page_trace'])
    # the old scripts' keys: the app name in the URL ('Introduction/quiz#7');
    # input_log's: the app ('intro/quiz#7')
    keys = [f'{a}/{n}#{i}' for a, n, i in met[:-1]]
    il, pw, pt = v.get('input_log') or {}, ex.get('page_watch') or {}, ex.get('page_trace') or {}
    il_urls = sorted(it.url_key(k) for k in il)
    check(all(k in il_urls for k in keys) and all(k in pw for k in keys) and all(k in pt for k in keys),
          f'2 input_log, and page_watch / page_trace IN THE EXPORT: an entry for every page met, '
          f'the export\'s under the old URL keys ({keys}; {sorted(il)}; {sorted(pw)})')
    qk = [k for k in keys if '/quiz#' in k][0]
    q = pw.get(qk) or {}
    downs = [c for c in (q.get('clk') or {}).get('e', []) if c.get('k') == 'd']
    check(len(downs) >= len(CORRECT) and all(c.get('tr') for c in downs) and q['path']['p']
          and q['hb']['n']['k'] >= 1 and q['hb']['sub'] and q['hb']['sub']['k'] == 'd',
          f'2 quiz page_watch: trusted presses, a path, keys and the submit press '
          f'({len(downs)} downs, {len(q["path"]["p"])} samples, sub {q["hb"]["sub"]})')
    check(q.get('win', {}).get('init', {}).get('iw') == 1280 and q.get('pres', {}).get('ints'),
          f'2 quiz page_watch: the window half from the screen recorder (win init, presence)')
    tq = json.loads(v.get('telemetry_quiz') or '{}')
    check(tq.get('page') == 'quiz' and tq.get('mouse_move_count', 0) > 0 and tq.get('click_count', 0) >= len(CORRECT)
          and tq.get('keydown_count', 0) >= 1 and list(tq)[:3] == ['page', 't_start_epoch_ms', 'mouse_move_count'],
          f'2 telemetry_quiz: the old blob, from the real input ({ {k: tq.get(k) for k in ("mouse_move_count", "click_count", "keydown_count", "time_on_page_ms")} })')
    check(json.loads(v.get('telemetry_welcome') or '{}').get('page') == 'welcome', '2 telemetry_welcome derived')
    j = [e for r in (v.get('screen_log') or {}).values() for e in r.get('ev', []) if e[1] == 'J']
    check(not j, f'2 no foreign node noted on the template\'s own pages (periodic scan) ({j[:2]})')
    check(not errors, f'2 no page errors ({errors[:3]})')
    page.close()


def test_prolific(browser, server):
    section('3. Prolific (the shipped profile): the tracer on every page, `before` pages without a socket')
    sess = api_session(server, 'prolific', 1, bot_detection=False)
    code = participant_codes(server, sess)[0]
    page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    page.wait_for_load_state('networkidle')
    check(where(page)[1] == 'welcome' and page.evaluate('() => !!window.__inputtrace')
          and page.evaluate("() => typeof window.liveSend !== 'function'"),
          '3 welcome runs the tracer with no live socket')
    seen, sockets = {}, {}

    def on_page(name):
        seen[name] = page.evaluate('() => !!window.__inputtrace')
        sockets[name] = page.evaluate("() => typeof window.liveSend === 'function'")
        if name == 'quiz':
            real_quiz(page)
            return True
        return False
    met = walk(page, 'GameStart', on_page)
    names = [n for _, n, _ in met]
    check(all(seen.get(n) for n in names if n != 'GameStart') and len(seen) >= 4,
          f'3 the tracer runs on every page met ({seen})')
    check(not sockets.get('ConfirmProlificID') and not sockets.get('TabMonitorAgree')
          and 'ConfirmProlificID' in sockets and sockets.get('instructing'),
          f'3 the `before` pages run it without a live socket; the monitored pages have theirs ({sockets})')
    v = pvars(server, sess, code, ['input_log', 'page_watch', 'page_trace', 'telemetry_quiz', 'telemetry_welcome'])
    tw = json.loads(v.get('telemetry_welcome') or '{}')
    tq = json.loads(v.get('telemetry_quiz') or '{}')
    check(tw.get('page') == 'welcome' and tw.get('mouse_move_count', 0) > 0 and tw.get('t_start_epoch_ms'),
          f'3 telemetry_welcome derived from the stream that rode the POST ({tw.get("mouse_move_count")} moves)')
    check(tq.get('page') == 'quiz' and tq.get('click_count', 0) >= len(CORRECT), '3 telemetry_quiz derived')
    il = v.get('input_log') or {}
    # met carries the app's URL name ('Introduction'); input_log the app ('intro'):
    # compare page#index
    want = {f'{n}#{i}' for _, n, i in met[:-1]}
    check(want <= {k.split('/', 1)[-1].split('@')[0] for k in il}
          and any(w.startswith('ConfirmProlificID#') for w in want),
          f'3 input_log: every page met, the `before` pages included ({sorted(il)}; walk {names})')
    ex = exported_participant(server, sess, code, ['page_watch', 'page_trace', 'input_log'])
    check(not v.get('page_watch') and not v.get('page_trace') and ex.get('input_log')
          and ex.get('page_watch') == '' and ex.get('page_trace') == '',
          '3 no page_watch / page_trace, stored or exported (their keys are off); the stream exports')
    check(not errors, f'3 no page errors ({errors[:3]})')
    page.close()


def test_nojs(browser, server):
    section('4. no JavaScript: welcome submits, the blob stays blank')
    sess = api_session(server, 'prolific', 1, bot_detection=False)
    code = participant_codes(server, sess)[0]
    ctx = browser.new_context(java_script_enabled=False, user_agent=DESKTOP_UA)
    page = ctx.new_page()
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    if page.locator('input[name=consent][value=True]').count():
        page.locator('input[name=consent][value=True]').check()
    with page.expect_navigation(timeout=30000):
        page.locator('#form [type=submit], #form button').first.click()
    v = pvars(server, sess, code, ['telemetry_welcome', 'input_log'])
    check(where(page)[1] not in (None, 'welcome') and v.get('telemetry_welcome') == '' and not v.get('input_log'),
          f'4 advanced to {where(page)[1]}; telemetry_welcome blank, no stream ({v})')
    ctx.close()


def main():
    test_equivalence()
    server = Server()
    try:
        server.start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=['--no-sandbox'])
            try:
                for fn in (test_lab, test_prolific, test_nojs):
                    try:
                        fn(browser, server)
                    except Exception as e:  # noqa: BLE001
                        import traceback
                        traceback.print_exc()
                        check(False, f'{fn.__name__} raised {type(e).__name__}: {e}')
            finally:
                browser.close()
    finally:
        server.destroy()
    section('SUMMARY')
    if _failures:
        print(f'  {len(_failures)} CHECK(S) FAILED:')
        for f in _failures:
            print(f'    - {f}')
        sys.exit(1)
    print('  ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
