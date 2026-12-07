#!/usr/bin/env python3
"""STALE TABS, the browser half: the screen recorder (screenrec.js, which
replaced tab_monitor.js on 2026-12-07) really sends the page index it was
rendered at (real prodserver, real Chromium). The server half is
scripts/tests/tab_monitor_stale_test.py.

  1  on a monitored intro page, a tab loss (the tab hidden past the
     threshold, a `D` event) is reported over liveSend in a batch whose `pi`
     equals the page's SCREENREC.pi and the index in the page's URL.

Run (needs Playwright, requests and oTree):
    python scripts/tests/tab_monitor_stale_browser_check.py
Exit 0 = all checks passed.
"""
import os
import re
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

import requests  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import Server, _failures, api_session, check, participant_codes, section  # noqa: E402

DESKTOP_UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
URL_RE = re.compile(r'/p/[^/]+/[^/]+/([^/]+)/(\d+)')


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
                'quiz': dict(CORRECT)}.get(page, {})
        r = s.post(r.url, data=data, timeout=30)
    raise RuntimeError(f'never reached {target} ({r.url})')


HIDE_AND_CAPTURE = """() => {
  window.__sent = [];
  window.liveSend = function (m) { window.__sent.push(m); };
  Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
  document.dispatchEvent(new Event('visibilitychange'));
}"""


def main():
    server = Server()
    try:
        server.start()
        # The lab's other recorders off (on in the lab profile since
        # 2026-12-07, the lab cap in aidetection/triggers.py): they report over liveSend
        # too, and this check captures the tab monitor's messages alone.
        sess = api_session(server, 'test', 1, tab_monitor=True, tab_monitor_threshold_ms=400,
                           tab_monitor_overlay_delay_ms=100, tab_monitor_max_violations=9,
                           page_watch=False, page_trace=False, ai_agent_marker='off')
        code = participant_codes(server, sess)[0]
        url = walk_to(server, code, 'instructing')
        url_index = int(URL_RE.search(url).group(2))
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(viewport={'width': 1280, 'height': 800}, user_agent=DESKTOP_UA)
            ctx.add_init_script("try { sessionStorage.setItem('tabMonitorAgreed', '1'); } catch (e) {}")
            page = ctx.new_page()
            section('1. a focus loss carries the page index')
            page.goto(url)
            page.wait_for_load_state('load')
            cfg_index = page.evaluate('js_vars.SCREENREC && js_vars.SCREENREC.pi')
            check(cfg_index == url_index, f'SCREENREC.pi {cfg_index} == URL index {url_index}')
            page.evaluate(HIDE_AND_CAPTURE)
            page.wait_for_timeout(900)
            sent = page.evaluate('window.__sent')
            ds = [(m, e) for m in sent if m.get('type') == 'screenrec'
                  for e in (m.get('ev') or []) if e[1] == 'D']
            check(len(ds) == 1 and ds[0][1][4] == 'h',
                  f'one hidden-tab departure reported ({[e for _, e in ds]})')
            check(bool(ds) and ds[0][0].get('pi') == cfg_index,
                  f"the batch carries pi {ds[0][0].get('pi') if ds else None} == {cfg_index}")
            ctx.close()
            browser.close()
    finally:
        server.destroy()
    print()
    if _failures:
        print(f'FAILED: {len(_failures)} check(s)')
        for f in _failures:
            print('  -', f)
        sys.exit(1)
    print('ALL CHECKS PASSED')


if __name__ == '__main__':
    main()
