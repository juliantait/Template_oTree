#!/usr/bin/env python3
"""RECORDS inputtrace_export_fixture.json: what ITERATION 4 (commit 5a4b66f,
which still materialised page_watch / page_trace in participant.vars as the
batches arrived) stored for one real LAB participant, together with the two
streams it stored them from.

Not a test. Run it ONCE from a checkout of 5a4b66f (a copy of the tree at
that commit with this file copied in); it writes the fixture next to itself,
and inputtrace_export_test.py proves that today's code, which builds the two
columns AT EXPORT instead, gives the export exactly what iteration 4 stored.
Running it on a later tree records nothing useful (no stored copies) and
refuses.

The participant: a real prodserver, real Chromium, the 'lab' config (every
recorder on, record-only), walked from the room entry through the
instructions and a real quiz (pointer path, clicks, keys) to the task page,
the same walk as inputtrace_browser_check.py's lab leg.

    python scripts/tests/inputtrace_export_fixture_record.py
"""
import json
import os
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

from playwright.sync_api import sync_playwright  # noqa: E402

from aidetection2_browser_check import DESKTOP_UA  # noqa: E402
from inputtrace_browser_check import real_quiz, walk  # noqa: E402
from screen_lock_test import Server, api_session, participant_codes, participant_vars  # noqa: E402

OUT = os.path.join(_TESTS_DIR, 'inputtrace_export_fixture.json')
FIELDS = ['input_log', 'screen_log', 'page_watch', 'page_trace']


def main():
    server = Server()
    try:
        server.start()
        sess = api_session(server, 'lab', 1)
        code = participant_codes(server, sess)[0]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=['--no-sandbox'])
            try:
                page = browser.new_page(user_agent=DESKTOP_UA, viewport={'width': 1280, 'height': 800})
                page.goto(f'{server.base}/InitializeParticipant/{code}')

                def on_page(name):
                    if name == 'instructing':
                        page.mouse.move(300, 300)
                        page.mouse.move(500, 400, steps=8)
                    if name == 'quiz':
                        real_quiz(page)
                        return True
                    return False
                met = walk(page, 'GameStart', on_page)
                time.sleep(3)      # the task page's first live batches
                page.close()
            finally:
                browser.close()
        time.sleep(1)
        v = participant_vars(server, sess, FIELDS).get(code) or {}
        if not v.get('page_watch') or not v.get('page_trace'):
            sys.exit('no stored page_watch / page_trace: run this on a checkout of 5a4b66f')
        out = {'recorded_on': '5a4b66f (AI detection iteration 4)', 'config': 'lab',
               'walk': [list(m) for m in met], **{f: v.get(f) for f in FIELDS}}
        with open(OUT, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, separators=(',', ':'))
        print(f'wrote {OUT}: {len(v["input_log"])} input records, page_watch {sorted(v["page_watch"])}')
    finally:
        server.destroy()


if __name__ == '__main__':
    main()
