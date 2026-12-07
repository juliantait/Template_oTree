#!/usr/bin/env python3
"""THE SCREEN RECORDER IN A REAL BROWSER (aidetection/screenrec.py +
_static/aidetection/screenrec.js, 2026-12-07): real prodserver on a throwaway
copy, real Chromium, real JavaScript, the page's real live socket.

  1 FOCUS TRACE FROM THE STREAM: departures on the task page (a window blur,
    a hidden tab, a blur inside the in-page click guard) reach the export by
    the old focus_trace.js rules (step 3 compared the two side by side:
    _ai/screenrec_logs/step3_*).
  2 PROLIFIC TAB TRIGGER, armed by "I agree": a hidden tab shorter than the
    threshold is not counted; past it, counted with the warning modal; a
    focus loss with the tab VISIBLE is not a violation (side-panel count
    instead); the 2nd hidden-tab violation removes and reloads onto Ended.
  3 THE LAB: a hidden tab past the threshold recorded with no UI built; a
    right-edge pointer exit; a viewport shrink with the outer window kept +
    a visible-tab focus loss = screen_side_panel 'suspect'; a Claude icon =
    an MS event, logged at 'record', no overlay.
  4 TRANSPORT: live batches acknowledged over the real socket; with the
    socket gone the POST carries them; a page left by navigation sends the
    beacon.
  5 NO JAVASCRIPT: the task page submits, the focus trace stays blank.

The tab is hidden by overriding document.hidden / visibilityState and firing
visibilitychange (headless Chromium pins visibility); a blur is a synthetic
window 'blur'. The recorder's code path is the same one a real event takes.

Run (needs Playwright, requests and oTree):
    python scripts/tests/screenrec_browser_check.py
Exit 0 = all checks passed.
"""
import csv
import io
import os
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

import requests  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from aidetection2_browser_check import DESKTOP_UA, FILL, SUBMIT, wait, where  # noqa: E402
from main_contract import task_page_submits  # noqa: E402
from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import (IBAN, REST_KEY, Server, _failures, api_session, check,  # noqa: E402
                              participant_codes, participant_vars, section)

HIDE = """() => {
  Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
  Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
  window.dispatchEvent(new Event('blur'));
  document.dispatchEvent(new Event('visibilitychange')); }"""
SHOW = """() => {
  Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
  Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'visible'});
  document.dispatchEvent(new Event('visibilitychange'));
  window.dispatchEvent(new Event('focus')); }"""
BLUR = "() => window.dispatchEvent(new Event('blur'))"
FOCUS = "() => window.dispatchEvent(new Event('focus'))"
GUARDED_BLUR = """() => { document.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
  window.dispatchEvent(new Event('blur')); window.dispatchEvent(new Event('focus'));
  document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true})); }"""


def pvars(server, sess, code, names):
    return participant_vars(server, sess, names).get(code) or {}


def export_row(server, sess, code):
    r = requests.get(server.base + '/api/export_wide', params={'session_code': sess},
                     headers={'otree-rest-key': REST_KEY}, timeout=60)
    r.raise_for_status()
    for row in csv.DictReader(io.StringIO(r.text)):
        if row.get('participant.code') == code:
            return row
    return {}


def fill_for(page, name):
    """Values for the page the walker is on (consent, ID, quiz, task, outro)."""
    if name == 'welcome':
        return {'consent': 'True'}
    if name == 'ConfirmProlificID':
        return {'participant_id_external': 'SCREENREC01'}
    if name == 'quiz':
        return dict(CORRECT, redoinstructions='0')
    if name == 'Demographics':
        return {}
    subs = task_page_submits()
    if name in subs:
        return {k: v for k, v in subs[name].items() if v != ''}
    return {}


def walk(page, until, on_page=None, max_steps=80):
    """Submit page after page until `until` (a page name); on_page(name) runs
    on each page before its submit and may return True to stop there."""
    met = []
    for _ in range(max_steps):
        page.wait_for_load_state('networkidle')
        app, name, idx = where(page)
        if name is None:
            return met
        if not met or met[-1] != (app, name, idx):
            met.append((app, name, idx))
        if name == until or name in ('Results', 'Ended', 'NeutralReturn'):
            return met
        if on_page and on_page(name):
            return met
        if name == 'Demographics':
            page.locator('#id_age').fill('30')
            if page.locator('select[name=gender]').count():
                page.locator('select[name=gender]').select_option('Female')
            else:
                page.locator('input[name=gender][value=Female]').check(force=True)
            if page.locator('#id_bank').count():
                page.locator('#id_bank').fill(IBAN)
                page.locator('#id_bank_confirmation').fill(IBAN)
        vals = fill_for(page, name)
        if vals:
            page.evaluate(FILL, vals)
        time.sleep(0.2)
        with page.expect_navigation(timeout=30000):
            if name == 'TabMonitorAgree':
                # a real click: "I agree" is also what armed the old
                # tab_monitor.js (sessionStorage), as a participant does it
                page.locator('input[type=submit]').first.click()
            else:
                page.evaluate(SUBMIT)
    return met


def new_page(browser):
    page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    return page


def screen_log(server, sess, code):
    return pvars(server, sess, code, ['screen_log']).get('screen_log') or {}


def events_of(log, kind):
    return [e for r in log.values() for e in r.get('ev', []) if e[1] == kind]


def ui_state(page):
    return page.evaluate("""() => ({
        overlay: !!document.getElementById('tabmon-overlay'),
        modal: !!document.querySelector('.tabmon-modal.is-visible'),
        marker: !!document.querySelector('#blockov-agent') &&
                getComputedStyle(document.querySelector('#blockov-agent')).display !== 'none'})""")


def test_focus_trace(browser, server):
    section('1. the focus trace is derived from the stream and reaches the export')
    sess = api_session(server, 'prolific', 1, bot_detection=False)
    code = participant_codes(server, sess)[0]
    page = new_page(browser)
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    walk(page, 'GameStart')
    check(where(page)[1] == 'GameStart', f'1 reached the task page ({where(page)[1]})')
    check(page.evaluate('() => !!window.__screenrec')
          and not page.evaluate("() => !!document.getElementById('focus_trace_departures')"),
          '1 screenrec.js runs on the task page; no focus-trace hidden inputs any more')
    page.evaluate(BLUR)
    time.sleep(0.8)
    page.evaluate(FOCUS)
    time.sleep(0.3)
    page.evaluate(HIDE)
    time.sleep(0.6)
    page.evaluate(SHOW)
    time.sleep(0.3)
    page.evaluate(GUARDED_BLUR)
    time.sleep(0.3)
    page.evaluate(FILL, fill_for(page, 'GameStart'))
    with page.expect_navigation(timeout=30000):
        page.evaluate(SUBMIT)
    row = export_row(server, sess, code)
    dep = row.get('main.1.player.focus_trace_departures')
    ms = row.get('main.1.player.focus_trace_unfocused_ms')
    check(dep == '2', f'1 2 departures in the export (blur, hidden; the guarded blur not) ({dep!r})')
    try:
        msf = float(ms)
    except (TypeError, ValueError):
        msf = -1
    check(1350 <= msf <= 1800, f'1 unfocused ms = the 0.8 s + 0.6 s away ({ms})')
    check(not page.errors, f'1 no page errors ({page.errors})')
    page.close()


def test_tab_prolific(browser, server):
    section('2. Prolific, armed at "I agree": only a HIDDEN tab is a violation; warn then remove')
    sess = api_session(server, 'prolific', 1, bot_detection=False)
    code = participant_codes(server, sess)[0]
    page = new_page(browser)
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    walk(page, 'instructing')
    thr = page.evaluate('() => js_vars.SCREENREC.thr') / 1000
    check(page.evaluate('() => window.__screenrec.tabUi') is True, '2 instructing: the tab trigger may show its UI')
    count = lambda: pvars(server, sess, code, ['tab_monitor_focus_loss_count']).get('tab_monitor_focus_loss_count')  # noqa: E731
    page.evaluate(HIDE)
    time.sleep(thr - 1.0)
    page.evaluate(SHOW)
    time.sleep(1.5)
    check(not count(), f'2 a hidden tab SHORTER than the threshold is not counted ({count()})')
    page.evaluate(HIDE)
    time.sleep(thr + 1.0)
    page.evaluate(SHOW)
    check(wait(lambda: count() == 1), f'2 a hidden tab past the threshold is counted ({count()})')
    check(ui_state(page)['modal'], '2 ...and the warning modal is up when they come back')
    page.evaluate("() => document.getElementById('tabmon-modal-btn').click()")
    page.evaluate(BLUR)
    time.sleep(thr + 1.0)
    page.evaluate(FOCUS)
    time.sleep(1.5)
    side = pvars(server, sess, code, ['screen_side_panel_count']).get('screen_side_panel_count')
    check(count() == 1 and side == 1 and not ui_state(page)['modal'],
          f'2 a focus loss with the tab VISIBLE (side panel): not a tab violation, no modal; '
          f'side-panel count {side} (decision 2, 7 Dec)')
    page.evaluate(HIDE)
    time.sleep(thr + 1.0)
    try:
        with page.expect_navigation(timeout=15000):
            page.evaluate(SHOW)
    except Exception:
        pass
    page.wait_for_load_state('load')
    v = pvars(server, sess, code, ['exit_code', 'tab_monitor_disqualified'])
    check(v.get('exit_code') == -3 and v.get('tab_monitor_disqualified') is True,
          f'2 the 2nd hidden-tab violation removes (exit -3) ({v})')
    check(where(page)[1] == 'Ended', f'2 the page reloaded onto the ending ({where(page)[1]})')
    check(not page.errors, f'2 no page errors ({page.errors})')
    page.close()


def test_lab_and_side_panel(browser, server):
    section('3. the lab: recorded, nothing shown; pointer exits, a side panel, a marker')
    sess = api_session(server, 'lab', 1)
    code = participant_codes(server, sess)[0]
    page = new_page(browser)
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    walk(page, 'instructing')
    thr = page.evaluate('() => js_vars.SCREENREC.thr') / 1000
    page.evaluate(HIDE)
    time.sleep(thr + 1.0)
    page.evaluate(SHOW)
    obs = lambda: pvars(server, sess, code, ['tab_observed_count']).get('tab_observed_count')  # noqa: E731
    check(wait(lambda: obs() == 1), f'3 lab: a hidden tab past the threshold is recorded ({obs()})')
    st = ui_state(page)
    check(not st['overlay'] and not st['modal'], f'3 lab: no overlay or modal ever built ({st})')
    # a submit click the browser refuses (a required field left empty) must
    # not end the recording of this page
    page.evaluate("""() => { const f = document.getElementById('form');
        const i = document.createElement('input'); i.required = true; i.name = 'zz_required'; i.id = 'zz_required';
        const b = document.createElement('button'); b.type = 'submit'; b.id = 'zz_submit'; b.textContent = 'x';
        f.appendChild(i); f.appendChild(b); }""")
    page.locator('#zz_submit').click()
    time.sleep(0.5)
    check(where(page)[1] == 'instructing', '3 the refused submit left the page where it was')
    page.evaluate(HIDE)
    time.sleep(thr + 1.0)
    page.evaluate(SHOW)
    check(wait(lambda: obs() == 2), f'3 ...and the page still records: the next hidden tab counted ({obs()})')
    page.evaluate("() => { document.getElementById('zz_required').remove(); document.getElementById('zz_submit').remove(); }")
    # the pointer leaves by the right edge (page watch v4 rule: outside the viewport)
    page.mouse.move(600, 300)
    page.mouse.move(1000, 300)
    page.evaluate("""() => document.dispatchEvent(new MouseEvent('mouseout',
        {bubbles: true, clientX: 1280, clientY: 300, relatedTarget: null}))""")
    # a browser side panel opens: the page narrows, the window does not
    page.evaluate("() => { const ow = window.outerWidth; Object.defineProperty(window, 'outerWidth', {configurable: true, get: () => ow}); }")
    page.set_viewport_size({'width': 880, 'height': 800})
    time.sleep(1.0)
    page.evaluate(BLUR)
    time.sleep(thr + 1.0)
    page.evaluate(FOCUS)
    # an AI panel marker (Claude in Chrome's icon)
    page.evaluate("""() => { const l = document.createElement('link'); l.rel = 'icon';
        l.href = 'data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22/%3E';
        document.head.appendChild(l); }""")
    time.sleep(2.5)
    v = pvars(server, sess, code, ['screen_right_exits', 'screen_viewport_shrinks', 'screen_side_panel',
                                    'screen_side_panel_count', 'agent_marker_log', 'exit_code'])
    log = screen_log(server, sess, code)
    check(any(e[2] == 'r' for e in events_of(log, 'O')) and v.get('screen_right_exits') == 1,
          f"3 the right-edge exit is in the stream and screen_right_exits ({v.get('screen_right_exits')})")
    check(any(e[2] == 880 for e in events_of(log, 'R') + events_of(log, 'S'))
          and v.get('screen_viewport_shrinks') == 1,
          f"3 the viewport shrink (outer width kept) ({v.get('screen_viewport_shrinks')})")
    check(v.get('screen_side_panel') == 'suspect' and v.get('screen_side_panel_count') == 1,
          f"3 shrink + a visible-tab focus loss on one load: screen_side_panel 'suspect' "
          f"({v.get('screen_side_panel')}, {v.get('screen_side_panel_count')})")
    shown = [e for e in (v.get('agent_marker_log') or []) if e.get('phase') == 'shown']
    check(events_of(log, 'MS') and shown and shown[0].get('mode') == 'record'
          and not ui_state(page)['marker'] and v.get('exit_code') == 0,
          f'3 the Claude icon: an MS event, logged record, no overlay, nobody removed ({shown[:1]})')
    check(not page.errors, f'3 no page errors ({page.errors})')
    page.close()


def test_transport(browser, server):
    section('4. transport: the real live socket, the POST, the beacon')
    sess = api_session(server, 'prolific', 1, bot_detection=False)
    code = participant_codes(server, sess)[0]
    page = new_page(browser)
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    walk(page, 'instructing')
    page.evaluate(BLUR)
    page.evaluate(FOCUS)
    check(wait(lambda: page.evaluate('() => window.__screenrec.pending().length') == 0, timeout=6),
          '4 live: every batch acknowledged by the server over the real socket')
    load1 = page.evaluate('() => window.__screenrec.load')
    rec = next((r for r in screen_log(server, sess, code).values() if r.get('load') == load1), {})
    check('live' in (rec.get('rx') or []) and any(e[1] == 'B' for e in rec.get('ev', [])),
          f"4 ...and stored with rx live ({rec.get('rx')})")
    # the socket gone: the POST carries the unsent events
    page.evaluate("() => { window.liveSend = undefined; }")
    page.evaluate(BLUR)
    page.evaluate(FOCUS)
    with page.expect_navigation(timeout=30000):
        page.evaluate(SUBMIT)
    rec = next((r for r in screen_log(server, sess, code).values() if r.get('load') == load1), {})
    check('form' in (rec.get('rx') or []) and any(e[1] == 'X' for e in rec.get('ev', []))
          and len([e for e in rec.get('ev', []) if e[1] == 'B']) == 2,
          f"4 form: with no socket the POST carried the rest (rx {rec.get('rx')})")
    # a page left without a POST (a closed tab, a link): the beacon
    load2 = page.evaluate('() => window.__screenrec.load')
    page.evaluate("() => { window.liveSend = undefined; }")
    page.evaluate(BLUR)
    page.evaluate(FOCUS)
    page.goto('about:blank')
    rec2 = lambda: next((r for r in screen_log(server, sess, code).values() if r.get('load') == load2), {})  # noqa: E731
    check(wait(lambda: 'beacon' in (rec2().get('rx') or [])),
          f"4 beacon: the page left by navigation sent its stream ({rec2().get('rx')})")
    page.close()


def test_no_js(browser, server):
    section('5. no JavaScript: the task page still submits, the trace stays blank')
    sess = api_session(server, 'prolific', 1, bot_detection=False)
    code = participant_codes(server, sess)[0]
    page = new_page(browser)
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    walk(page, 'GameStart')
    url = page.url
    page.close()
    ctx = browser.new_context(java_script_enabled=False, user_agent=DESKTOP_UA)
    p2 = ctx.new_page()
    p2.goto(url)
    with p2.expect_navigation(timeout=30000):
        p2.locator('input.next-button[type=submit]').first.click()
    check(where(p2)[1] not in (None, 'GameStart'), f'5 the no-JS submit moved on ({where(p2)[1]})')
    row = export_row(server, sess, code)
    check(row.get('main.1.player.focus_trace_departures') in ('', None),
          f"5 focus_trace blank without JavaScript ({row.get('main.1.player.focus_trace_departures')!r})")
    ctx.close()


def main():
    server = Server()
    try:
        server.start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                test_focus_trace(browser, server)
                test_tab_prolific(browser, server)
                test_lab_and_side_panel(browser, server)
                test_transport(browser, server)
                test_no_js(browser, server)
            finally:
                browser.close()
    finally:
        server.destroy()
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
