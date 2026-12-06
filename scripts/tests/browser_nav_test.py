#!/usr/bin/env python
"""The navigation-race helpers in browser_nav.py, against a deliberately slow
server, in real headless Chromium.

    python scripts/tests/browser_nav_test.py

No oTree: a tiny local HTTP server whose form POSTs answer after a delay, the
way a busy study server does. Two pages:

  /same/  posts back to itself (an error re-render: same URL, new document);
  /a/     posts and is redirected to /b/ (a submit that moves on).

Each page prints a generation number that only the server's answer can change.
The submit is made by page JavaScript a moment after the trigger returns
(`setTimeout` + `form.requestSubmit()`), which Playwright cannot wait for. The check
proves the race is real here (submit + wait_for_load_state reads the OLD page)
and that each helper waits it out (reads the NEW one); a locator click through
each helper is checked too. Without the
helpers, a browser test reads the page it just left: the reason browser_nav.py
exists. Exits non-zero on any failed check.
"""
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from browser_nav import click_new_doc, nxt_leaving  # noqa: E402

DELAY = 1.5
_gen = {'n': 0}
_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def page(path, gen):
    return (f'<!doctype html><title>{path}</title><p id="gen">{gen}</p>'
            f'<form method="post" action="{path}"><button id="go">Next</button></form>'
            ).encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body):
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(page(self.path, _gen['n']))

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        time.sleep(DELAY)
        _gen['n'] += 1
        if self.path == '/a/':
            self.send_response(303)
            self.send_header('Location', '/b/')
            self.end_headers()
            return
        self._send(page(self.path, _gen['n']))


def main():
    from playwright.sync_api import sync_playwright
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_address[1]}'
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            pg = browser.new_page()

            # The page's own script submits a moment later, as page JS does
            # after a check or an animation: Playwright cannot know a
            # navigation is coming when the trigger returns.
            js_submit = lambda: pg.evaluate(  # noqa: E731
                'setTimeout(() => document.forms[0].requestSubmit(), 150)')

            section('1. The race is real: a JS submit + load_state reads the OLD page')
            pg.goto(base + '/same/')
            before = pg.inner_text('#gen')
            js_submit()
            pg.wait_for_load_state('load')
            naive = pg.inner_text('#gen')
            check(naive == before,
                  f'the naive wait still shows generation {naive} (the submitted page)')
            pg.wait_for_timeout(int(DELAY * 1000) + 800)

            section('2. click_new_doc: same URL, new document')
            for how, submit in (('JS submit', js_submit), ('locator click', pg.locator('#go'))):
                pg.goto(base + '/same/')
                before = int(pg.inner_text('#gen'))
                click_new_doc(pg, submit)
                after = int(pg.inner_text('#gen'))
                check(after == before + 1 and pg.url.endswith('/same/'),
                      f'{how}: it waits for the re-render at the same URL '
                      f'({before} -> {after}, {pg.url})')

            section('3. nxt_leaving: a submit that moves on')
            for how, submit in (('JS submit', js_submit), ('locator click', pg.locator('#go'))):
                pg.goto(base + '/a/')
                nxt_leaving(pg, 'a', submit)
                check(pg.url.endswith('/b/') and pg.inner_text('#gen') == str(_gen['n']),
                      f'{how}: it is on the next page with the fresh document ({pg.url})')
            browser.close()
    finally:
        server.shutdown()

    section('SUMMARY')
    if _failures:
        print(f'  {len(_failures)} CHECK(S) FAILED:')
        for f in _failures:
            print(f'    - {f}')
        return 1
    print('  ALL CHECKS PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
