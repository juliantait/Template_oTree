#!/usr/bin/env python3
"""THE LAB RULE, the browser half (aidetection/labrecord.py, Julian
2026-12-07: "in the lab everything is record only"): real prodserver on a
throwaway copy, real Chromium, real JavaScript. The server half is
scripts/tests/aidetection_lab_test.py; the HTTP walk is the LAB leg of
scripts/tests/full_journey_test.py.

  1 A LAB JOURNEY AS SHIPPED, startpage to Results in Chromium:
    * the page order is the lab's, unchanged: no agreement page;
    * on every page: the hidden AI note is in the DOM but occupies at most
      1x1 px, clipped (nothing a sighted participant sees), no visible AI
      statement or tick, no tab-monitor overlay / modal, no AI-panel overlay;
    * the tab monitor ARMS WITHOUT AN AGREEMENT (tab_monitor.js started on
      instructing with no "I agree" click) and a blur held past the
      threshold is RECORDED (tab_observed_count 1, flag 'observed') with NO
      overlay or modal built, nobody removed;
    * a departure on the task page reaches the focus trace (export);
    * page_trace and page_watch hold an entry for every page met, the
      `before` pages included; the AI-panel marker log is empty (no
      assistant); the participant FINISHES (exit 1).
  2 A MISCONFIGURED LAB SESSION (ai_agent_marker 'exclude', ai_notice_tick
    on): an injected Claude icon on a monitored page is logged in 'record'
    mode, no overlay, nobody removed; the tick never renders.
  No page error anywhere.

The blur is a synthetic window 'blur' event (headless Chromium pins
visibility); the monitor's code path is the same one a real blur takes. A
real OS-level blur under Xvfb is render_check.py's D3 (outro).

Run (needs Playwright, requests and oTree):
    python scripts/tests/aidetection_lab_browser_check.py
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

from aidetection2_browser_check import (ADD_CLAUDE, DESKTOP_UA, FILL, SUBMIT, wait,  # noqa: E402
                                        where)
from main_contract import task_page_submits  # noqa: E402
from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import (exported_participant, IBAN, REST_KEY, Server, _failures, api_session, check,  # noqa: E402
                              participant_codes, participant_vars, section)

LAB_PAGES_START = ['startpage', 'welcome', 'instructing']
# What a participant would SEE if any monitor showed itself, measured per page.
INVISIBLE = """() => {
  const note = document.getElementById('ai_notice_note');
  let noteBox = null, clip = null;
  if (note) { const r = note.getBoundingClientRect(); noteBox = {w: r.width, h: r.height};
              clip = getComputedStyle(note).clipPath; }
  const visible = (el) => { if (!el) return false; const s = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 1 && r.height > 1; };
  const shown = [...document.querySelectorAll('[id^="tabmon-"], [id^="blockov"], #id_ai_agree, #ai_notice_visible')]
      .filter(visible).map(e => e.id);
  return {note: !!note, noteBox, clip,
          tabmonBuilt: !!document.getElementById('tabmon-overlay') || !!document.getElementById('tabmon-modal'),
          shown};
}"""


def pvars(server, sess, code, names):
    return participant_vars(server, sess, names).get(code) or {}


def export_row(server, sess):
    r = requests.get(server.base + '/api/export_wide', params={'session_code': sess},
                     headers={'otree-rest-key': REST_KEY}, timeout=60)
    r.raise_for_status()
    rows = list(csv.DictReader(io.StringIO(r.text)))
    return rows[0] if rows else {}


def blur_for(page, seconds):
    page.evaluate("() => window.dispatchEvent(new Event('blur'))")
    time.sleep(seconds)
    page.evaluate("() => window.dispatchEvent(new Event('focus'))")


def hide_for(page, seconds):
    """The tab goes HIDDEN (only a hidden tab is a tab violation since
    2026-12-07): document.hidden overridden, visibilitychange fired, as the
    browser does on a tab switch (headless Chromium pins visibility)."""
    page.evaluate("""() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
        window.dispatchEvent(new Event('blur')); document.dispatchEvent(new Event('visibilitychange')); }""")
    time.sleep(seconds)
    page.evaluate("""() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
        document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('focus')); }""")


def test_lab_journey(browser, server):
    section('1. a lab journey as shipped: every recorder on, nothing visible')
    sess = api_session(server, 'lab', 1)
    code = participant_codes(server, sess)[0]
    page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    met, bad_pages, quiz_done, blurred, traced = [], [], False, False, False
    submits = task_page_submits()
    for _ in range(80):
        page.wait_for_load_state('networkidle')
        app, name, idx = where(page)
        if name is None:
            check(False, f'walked off the flow at {page.url}')
            break
        if not met or met[-1] != (app, name, idx):
            met.append((app, name, idx))
        time.sleep(0.4)
        inv = page.evaluate(INVISIBLE)
        if not (inv['note'] and inv['noteBox'] and inv['noteBox']['w'] <= 1 and inv['noteBox']['h'] <= 1
                and inv['clip'] and 'inset' in inv['clip'] and not inv['tabmonBuilt'] and not inv['shown']):
            bad_pages.append((name, inv))
        if name == 'instructing' and not blurred:
            blurred = True
            check(page.evaluate('() => !!window.__screenrec && window.__screenrec.tabLevel') == 'record'
                  and page.evaluate('() => window.__screenrec.tabUi') is False,
                  '1 the tab trigger runs on instructing without an "I agree" click: unarmed, record, no UI')
            ms = page.evaluate('() => js_vars.SCREENREC.thr')
            hide_for(page, ms / 1000 + 1.0)
            got = lambda: pvars(server, sess, code, ['tab_observed_count']).get('tab_observed_count')  # noqa: E731
            check(wait(lambda: got() == 1, timeout=8),
                  f'1 a hidden tab past the threshold is RECORDED (tab_observed_count {got()})')
            inv = page.evaluate(INVISIBLE)
            check(not inv['tabmonBuilt'] and not inv['shown'],
                  f'1 ...with no overlay or modal ever built ({inv})')
            v = pvars(server, sess, code, ['tab_monitor_flag', 'exit_code', 'tab_monitor_focus_loss_count'])
            check(v.get('tab_monitor_flag') == 'observed' and v.get('exit_code') == 0
                  and not v.get('tab_monitor_focus_loss_count'),
                  f'1 flag observed, nobody removed, the removal counter untouched ({v})')
        if name == 'Results':
            time.sleep(2.5)          # the live channel's tick: Results is never submitted
            break
        vals = {}
        if name == 'quiz':
            vals = dict(CORRECT)
            vals['redoinstructions'] = '0'
            quiz_done = True
        elif name == 'Demographics':
            # the lab's own page (bank details + demographics), filled as
            # screen_lock_test.py does it
            page.locator('#id_age').fill('30')
            if page.locator('select[name=gender]').count():
                page.locator('select[name=gender]').select_option('Female')
            else:
                page.locator('input[name=gender][value=Female]').check(force=True)
            page.locator('#id_bank').fill(IBAN)
            page.locator('#id_bank_confirmation').fill(IBAN)
        elif name in submits:
            vals = {k: v for k, v in submits[name].items() if v != ''}
            # (no hidden focus-trace inputs since 2026-12-07: the server derives
            # the trace from the screen recorder's stream of this page)
            if name == 'GameStart' and not traced:
                traced = True
                blur_for(page, 0.6)
        if vals:
            page.evaluate(FILL, vals)
        time.sleep(0.3)
        with page.expect_navigation(timeout=30000):
            page.evaluate(SUBMIT)
    names = [n for _, n, _ in met]
    check(names[:3] == LAB_PAGES_START and 'TabMonitorAgree' not in names and names[-1] == 'Results'
          and quiz_done, f'1 the lab page order, no agreement page, to Results ({names})')
    check(not bad_pages, f'1 on every page: hidden note 1x1 clipped, nothing visible from any monitor '
                         f'(bad: {bad_pages[:3]})')
    v = pvars(server, sess, code, ['page_trace', 'page_watch', 'exit_code', 'agent_marker_log',
                                    'tab_observed_count', 'ai_notice_shown'])
    keys = [f'{a}/{n}#{i}' for a, n, i in met]
    check(not v.get('page_trace') and not v.get('page_watch'),
          '1 participant.vars never holds page_trace / page_watch (built at export since 2026-12-07)')
    ex = exported_participant(server, sess, code, ['page_trace', 'page_watch'])
    pt, pw = ex.get('page_trace') or {}, ex.get('page_watch') or {}
    check(all(k in pt for k in keys), f'1 the export\'s page_trace has an entry for every page met '
          f'(missing {[k for k in keys if k not in pt]})')
    check(all(k in pw for k in keys), f'1 the export\'s page_watch has an entry for every page met '
          f'(missing {[k for k in keys if k not in pw]})')
    check(not v.get('agent_marker_log'), '1 the AI-panel marker log is empty (no assistant)')
    check(v.get('ai_notice_shown') is True, '1 ai_notice_shown recorded')
    row = export_row(server, sess)
    dep = row.get('main.1.player.focus_trace_departures')
    check(traced and dep not in (None, '', '0'),
          f'1 the departure on the task page reached the focus trace (main.1 departures {dep!r})')
    check(v.get('exit_code') == 1 and v.get('tab_observed_count') == 1,
          f'1 the participant FINISHED with the observation on record ({v.get("exit_code")}, '
          f'{v.get("tab_observed_count")})')
    check(not errors, f'1 no page errors ({errors})')
    page.close()


def test_lab_misconfigured(browser, server):
    section("2. a MISCONFIGURED lab session (exclude, tick on): an assistant is recorded, nobody removed")
    sess = api_session(server, 'lab', 1, ai_agent_marker='exclude', ai_notice_tick=True, ai_notice=True)
    code = participant_codes(server, sess)[0]
    page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{server.base}/InitializeParticipant/{code}')
    met = []
    for _ in range(10):
        page.wait_for_load_state('networkidle')
        name = where(page)[1]
        met.append(name)
        check(page.locator('#id_ai_agree').count() == 0, f'2 {name}: no AI tick')
        if name == 'instructing':
            break
        with page.expect_navigation(timeout=30000):
            page.evaluate(SUBMIT)
    check(met == LAB_PAGES_START, f'2 no agreement page ({met})')
    check(page.evaluate('() => !!window.__screenrec && window.__screenrec.marker') == 'record',
          "2 the marker trigger runs in 'record' on instructing (session says 'exclude')")
    page.evaluate(ADD_CLAUDE)
    got = lambda: pvars(server, sess, code, ['agent_marker_log']).get('agent_marker_log') or []  # noqa: E731
    check(wait(lambda: any(e.get('phase') == 'shown' for e in got())),
          'the showing reached the server')
    time.sleep(1.5)
    shown = [e for e in got() if e.get('phase') == 'shown']
    v = pvars(server, sess, code, ['exit_code', 'agent_marker_disqualified'])
    check(shown and shown[0].get('mode') == 'record' and shown[0].get('page') == 'instructing',
          f"2 logged in 'record' mode on instructing ({shown[:1]})")
    check(page.locator('#blockov-agent').count() == 0 or not page.locator('#blockov-agent').is_visible(),
          '2 no AI-panel overlay')
    check(v.get('exit_code') == 0 and not v.get('agent_marker_disqualified')
          and where(page)[1] == 'instructing', f'2 nobody removed, still on instructing ({v})')
    check(not errors, f'2 no page errors ({errors})')
    page.close()


def main():
    server = Server()
    try:
        server.start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                test_lab_journey(browser, server)
                test_lab_misconfigured(browser, server)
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
