#!/usr/bin/env python3
"""AI-PANEL MARKERS, the browser half (aidetection/agentmarker.py +
the screen recorder's `ai` section, _static/aidetection/screenrec.js, since
2026-12-07; was agentwatch.js): real prodserver on a throwaway copy, real
Chromium. The server half is scripts/tests/aidetection_test.py.

The markers an agent extension adds are injected into the page by the test
(the same nodes the Experts report saw: Claude's SVG data-URI icon link,
ChatGPT agent's #codex-agent-overlay-root).

  REMOVE (the old 'warn' level; 'warn' never removes since 2026-12-07)
        1 a Grammarly-like extension node does NOT trigger anything;
        2 a Claude icon link opens the overlay (title, text, and the "If this
          happens again" line because the next showing removes), without
          locking the page's scroll; the server counted 1;
        3 removing it hides the overlay within a few seconds ('cleared');
        4 a second showing (codex overlay) removes the participant: the page
          reloads onto outro Ended with its sentence, exit code -9.
  RECORD 5 a marker is counted but no overlay appears.

Run (needs Playwright, requests and oTree):
    python scripts/tests/agentmarker_browser_check.py
Exit 0 = all checks passed.
"""
import os
import re
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

import requests  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import (Server, _failures, api_session, check, participant_codes,  # noqa: E402
                              participant_vars, section)

DESKTOP_UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
URL_RE = re.compile(r'/p/[^/]+/[^/]+/([^/]+)/(\d+)')

ADD_CLAUDE = """() => { const l = document.createElement('link'); l.rel = 'icon'; l.id = 't-claude';
  l.href = 'data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22/%3E';
  document.head.appendChild(l); }"""
DEL_CLAUDE = "() => { const l = document.getElementById('t-claude'); if (l) l.remove(); }"
ADD_CODEX = """() => { const d = document.createElement('div'); d.id = 'codex-agent-overlay-root';
  document.body.appendChild(d); }"""
ADD_GRAMMARLY = """() => { const g = document.createElement('grammarly-desktop-integration');
  g.setAttribute('data-grammarly-shadow-root', 'true'); document.body.appendChild(g); }"""
OVERLAY = '#blockov-agent'


def walk_to(server, code, target):
    """Walk without JavaScript (requests) until `target` is the current page."""
    s = requests.Session()
    s.headers['User-Agent'] = DESKTOP_UA
    r = s.get(f'{server.base}/InitializeParticipant/{code}', timeout=30)
    for _ in range(40):
        m = URL_RE.search(r.url)
        page = m.group(1) if m else None
        if page == target:
            return r.url
        data = {'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                            'participant_id_url': ''},
                'ConfirmProlificID': {'participant_id_external': 'AMBROWSER1'},
                'quiz': dict(CORRECT)}.get(page, {})
        r = s.post(r.url, data=data, timeout=30)
    raise RuntimeError(f'never reached {target} ({r.url})')


def count(server, sess, code):
    v = participant_vars(server, sess, ['agent_marker_count', 'exit_code']).get(code) or {}
    return v.get('agent_marker_count'), v.get('exit_code')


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


def main():
    server = Server()
    try:
        server.start()
        warn_sess = api_session(server, 'prolific', 1, bot_detection=False, tab_monitor=True,
                                ai_agent_marker='remove')
        rec_sess = api_session(server, 'prolific', 1, bot_detection=False, tab_monitor=True,
                               ai_agent_marker='record')
        wcode = participant_codes(server, warn_sess)[0]
        rcode = participant_codes(server, rec_sess)[0]
        wurl = walk_to(server, wcode, 'instructing')
        rurl = walk_to(server, rcode, 'instructing')
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))

                section('WARN: the overlay, the count, cleared, the removal')
                page.goto(wurl)
                page.wait_for_load_state('networkidle')
                check(page.evaluate('() => !!window.__screenrec && window.__screenrec.marker') == 'remove',
                      'screenrec.js runs the marker trigger at remove on the monitored page')
                page.evaluate(ADD_GRAMMARLY)
                time.sleep(1.5)
                check(page.locator(OVERLAY).count() == 0, '1 a Grammarly-like extension node triggers nothing')
                page.evaluate(ADD_CLAUDE)
                check(wait(lambda: page.locator(OVERLAY).is_visible()), '2 a Claude icon link opens the overlay')
                txt = page.locator(OVERLAY).inner_text() if page.locator(OVERLAY).count() else ''
                check('An AI assistant is reading this page' in txt and 'Please close any AI assistant' in txt,
                      '2 the overlay says what to do')
                check('If this happens again, you cannot continue with the study.' in txt,
                      '2 and that the next showing ends the study')
                check(not page.evaluate("() => document.documentElement.classList.contains('blockov-open')"),
                      '2 the page behind keeps its scrollbar (no scroll lock)')
                check(wait(lambda: count(server, warn_sess, wcode)[0] == 1), '2 the server counted 1 warning')
                page.evaluate(DEL_CLAUDE)
                check(wait(lambda: page.locator(OVERLAY).count() == 0), '3 removing the marker hides the overlay')
                check(count(server, warn_sess, wcode)[1] == 0, '3 still in the study')
                time.sleep(1.0)
                page.evaluate(ADD_CODEX)
                # location.href, not page.url: Playwright's page.url keeps the
                # pre-reload URL when a reload is answered by a redirect
                # (measured: page.url stayed on instructing while the page
                # showed Ended).
                href = lambda: page.evaluate('() => location.href')  # noqa: E731
                check(wait(lambda: '/Ended/' in href(), 15),
                      f'4 a second showing reloads onto Ended ({href()})')
                page.wait_for_load_state('networkidle')
                check('We detected an AI assistant reading the study page' in page.content(),
                      '4 Ended says why')
                check(wait(lambda: count(server, warn_sess, wcode) == (2, -9)),
                      f'4 exit code -9 after 2 counted showings ({count(server, warn_sess, wcode)})')
                check(not errors, f'no page errors ({errors})')

                section('RECORD: counted, no overlay')
                page2 = browser.new_page(user_agent=DESKTOP_UA)
                page2.goto(rurl)
                page2.wait_for_load_state('networkidle')
                page2.evaluate(ADD_CODEX)
                check(wait(lambda: count(server, rec_sess, rcode)[0] == 1), '5 record mode counts the showing')
                time.sleep(1.0)
                check(page2.locator(OVERLAY).count() == 0, '5 and shows no overlay')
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
