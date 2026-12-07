#!/usr/bin/env python3
"""AI DETECTION iteration 2, the browser half: real prodserver on a throwaway
copy, real Chromium (the server half is scripts/tests/aidetection2_test.py).

  1 PRE-AGREEMENT WATCH: on welcome (a `before` page) screenrec.js (was agentwatch.js) runs in
    record mode over the page's live socket; an injected Claude icon is
    logged 'pre_agreement', never counted, no overlay, nobody removed (the
    session is in EXCLUDE mode, so a counted showing would have removed).
  2 THE TRACE ON EVERY PAGE: a whole Prolific journey in Chromium with
    page_trace + page_watch on (and the AI tick): participant.page_trace and
    participant.page_watch hold an entry for EVERY page met, the `before`
    pages included, and the submitted pages' final snapshots arrived by the
    POST ('form' channel: for this walk sendBeacon is stubbed and the live
    channel silenced at each submit, so the last snapshot can only come by
    the POST; normally the later of the three wins) and hold the submit itself; the trace's per-field record names the fields the
    participant changed.
  3 ATTESTATION 'hidden' (default): the quiz Next button's ACCESSIBLE NAME is
    "Next: this is my own answer" while its visible text is "Next"; and its
    box is where the plain button's was (no layout change: same size).
  4 THE AI TICK is a visible, clickable checkbox inside the agreement box.
  No page error anywhere.

Run (needs Playwright, requests and oTree):
    python scripts/tests/aidetection2_browser_check.py
Exit 0 = all checks passed.
"""
import os
import re
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

from playwright.sync_api import sync_playwright  # noqa: E402

from main_contract import task_page_submits  # noqa: E402
from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import (exported_participant, Server, _failures, api_session, check, participant_codes,  # noqa: E402
                              participant_vars, section)

DESKTOP_UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
URL_RE = re.compile(r'/p/[^/]+/([^/]+)/([^/]+)/(\d+)')
ADD_CLAUDE = """() => { const l = document.createElement('link'); l.rel = 'icon'; l.id = 't-claude';
  l.href = 'data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22/%3E';
  document.head.appendChild(l); }"""
FILL = """(vals) => {
  for (const [name, value] of Object.entries(vals)) {
    const els = document.getElementsByName(name);
    for (const el of els) {
      if (el.type === 'radio' || el.type === 'checkbox') {
        if (el.type === 'checkbox' || String(el.value) === String(value)) { el.click(); }
      } else { el.focus(); el.value = String(value); el.dispatchEvent(new Event('input', {bubbles: true}));
               el.dispatchEvent(new Event('change', {bubbles: true})); }
    }
  }
}"""
SUBMIT = "() => { const f = document.getElementById('form'); f.requestSubmit ? f.requestSubmit() : f.submit(); }"


def wait(pred, timeout=8.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def where(page):
    m = URL_RE.search(page.evaluate('() => location.href'))
    return (m.group(1), m.group(2), int(m.group(3))) if m else (None, None, None)


def pvars(server, sess, code, names):
    return participant_vars(server, sess, names).get(code) or {}


def test_pre_agreement(browser, server):
    section('1. pre-agreement watch on a `before` page: record only')
    sess = api_session(server, 'prolific', 1, bot_detection=False, tab_monitor=True,
                       ai_agent_marker='exclude', ai_agent_marker_pre_agreement=True)
    code = participant_codes(server, sess)[0]
    page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    page.wait_for_load_state('networkidle')
    check(where(page)[1] == 'welcome', f'on welcome ({where(page)})')
    check(page.evaluate('() => !!window.__screenrec && window.__screenrec.marker') == 'record',
          'the screen recorder runs the marker trigger in record mode on welcome')
    page.evaluate(ADD_CLAUDE)
    got = lambda: pvars(server, sess, code, ['agent_marker_log']).get('agent_marker_log') or []  # noqa: E731
    check(wait(lambda: any(e.get('phase') == 'shown' for e in got())),
          'the showing reached the server over the welcome page\'s live socket')
    log = got()
    shown = [e for e in log if e.get('phase') == 'shown']
    check(shown and shown[0].get('mode') == 'pre_agreement' and shown[0].get('counted') is False
          and shown[0].get('page') == 'welcome', f'logged pre_agreement, not counted ({shown[:1]})')
    time.sleep(1.0)
    v = pvars(server, sess, code, ['agent_marker_count', 'exit_code'])
    check(page.locator('#blockov-agent').count() == 0, 'no overlay')
    check(not v.get('agent_marker_count') and v.get('exit_code') == 0,
          f'not counted, nobody removed, in exclude mode ({v})')
    check(not errors, f'no page errors ({errors})')
    page.close()


def test_journey(browser, server):
    section('2-4. a whole journey in Chromium: the trace on every page, attestation, the tick')
    sess = api_session(server, 'prolific', 1, bot_detection=False, tab_monitor=True,
                       page_trace=True, page_watch=True, ai_notice=True, ai_notice_tick=True)
    code = participant_codes(server, sess)[0]
    page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    # THE BEACONS ARE BLOCKED for this walk, so a submitted page's last
    # snapshot can only have come by the POST (with them, the pagehide beacon
    # carries an even later snapshot and wins, by design: latest per load).
    # (page.route does not see sendBeacon requests: measured, the beacons
    # still landed; so sendBeacon itself is stubbed before any page script.)
    page.add_init_script("navigator.sendBeacon = function () { return true; };")
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    met = []
    submits = task_page_submits()
    for _ in range(60):
        page.wait_for_load_state('networkidle')
        app, name, idx = where(page)
        if name is None:
            check(False, f'walked off the flow at {page.url}')
            break
        if not met or met[-1] != (app, name, idx):
            met.append((app, name, idx))
        time.sleep(0.5)
        if name == 'Results':
            time.sleep(2.5)          # the live channel's 2 s tick: Results is never submitted
            break
        vals = {}
        if name == 'welcome':
            vals = {'consent': 'True'}
        elif name == 'TabMonitorAgree':
            box = page.locator('#id_ai_agree')
            panel = page.locator('.panel .statement-list')
            check(box.count() == 1 and box.is_visible(), '4 the AI tick is a visible checkbox')
            if box.count():
                b, p = box.bounding_box(), panel.bounding_box()
                check(b and p and p['x'] <= b['x'] and b['y'] + b['height'] <= p['y'] + p['height'] + 1,
                      f'4 inside the agreement box ({b}, {p})')
                page.locator('label[for="id_ai_agree"]').click()
                check(box.is_checked(), '4 clicking its label ticks it')
        elif name == 'quiz':
            vals = dict(CORRECT)
            btn = page.get_by_role('button', name='Next: this is my own answer')
            check(btn.count() == 1, '3 the quiz Next has the accessible name "Next: this is my own answer"')
            if btn.count():
                check(btn.get_attribute('value') == 'Next', '3 and still SHOWS "Next"')
                bb = btn.bounding_box()
                plain = page.evaluate("""() => { const b = document.querySelector('input[data-attest]');
                    const c = b.cloneNode(); c.removeAttribute('aria-label'); c.removeAttribute('data-attest');
                    b.parentNode.insertBefore(c, b); const r = c.getBoundingClientRect(); c.remove();
                    return {w: r.width, h: r.height}; }""")
                check(abs(bb['width'] - plain['w']) < 0.5 and abs(bb['height'] - plain['h']) < 0.5,
                      f'3 the same box as a plain Next ({bb["width"]}x{bb["height"]} vs {plain})')
            vals['redoinstructions'] = '0'
        elif name in submits:
            vals = {k: v for k, v in submits[name].items() if v != ''}
        if vals:
            page.evaluate(FILL, vals)
        time.sleep(0.3)
        # silence the live channel for the submit itself, so the snapshot the
        # submit handlers serialise last can only travel by the POST
        page.evaluate("() => { window.liveSend = function () {}; }")
        with page.expect_navigation(timeout=30000):
            page.evaluate(SUBMIT)
    names = [n for _, n, _ in met]
    check(names[:4] == ['welcome', 'ConfirmProlificID', 'TabMonitorAgree', 'instructing']
          and names[-1] == 'Results', f'the journey walked from welcome to Results ({names})')
    v = pvars(server, sess, code, ['page_trace', 'page_watch', 'exit_code'])
    keys = [f'{a}/{n}#{i}' for a, n, i in met]
    check(not v.get('page_trace') and not v.get('page_watch'),
          '2 participant.vars never holds page_trace / page_watch (built at export since 2026-12-07)')
    ex = exported_participant(server, sess, code, ['page_trace', 'page_watch'])
    pt, pw = ex.get('page_trace') or {}, ex.get('page_watch') or {}
    check(all(k in pt for k in keys), f'2 the export\'s page_trace has an entry for every page met '
          f'(missing {[k for k in keys if k not in pt]})')
    check(all(k in pw for k in keys), f'2 the export\'s page_watch has an entry for every page met '
          f'(missing {[k for k in keys if k not in pw]})')
    submitted = keys[:-1]
    check(all((pt.get(k) or {}).get('rx') == 'form' for k in submitted),
          f'2 every submitted page\'s final trace came by the POST '
          f'({[(k, (pt.get(k) or {}).get("rx")) for k in submitted if (pt.get(k) or {}).get("rx") != "form"]})')
    check(all((pw.get(k) or {}).get('rx') == 'form' for k in submitted),
          f'2 and the final page-watch snapshot too '
          f'({[(k, (pw.get(k) or {}).get("rx")) for k in submitted if (pw.get(k) or {}).get("rx") != "form"]})')
    check(all(((pw.get(k) or {}).get('hb') or {}).get('sub') for k in submitted),
          '2 each submitted page\'s page-watch snapshot holds the submit itself (hb.sub)')
    wk = next((k for k in keys if k.startswith('before/welcome')), None)
    wf = ((pt.get(wk) or {}).get('fields') or {}) if wk else {}
    check('consent' in wf and wf['consent'].get('changes', 0) >= 1,
          f'2 the welcome trace records the consent change per field ({wf})')
    check(v.get('exit_code') == 1, f'the participant finished (exit {v.get("exit_code")})')
    check(not errors, f'no page errors ({errors})')
    page.close()


def main():
    server = Server()
    try:
        server.start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                test_pre_agreement(browser, server)
                test_journey(browser, server)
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
