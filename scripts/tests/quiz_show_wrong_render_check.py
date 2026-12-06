#!/usr/bin/env python
"""Where the quiz_show_wrong note lands on the page, measured in real Chromium.

    OTREE_ADMIN_PASSWORD=admin otree devserver 8000      # THROWAWAY database
    python scripts/tests/quiz_show_wrong_render_check.py http://localhost:8000

Walks a participant to the quiz over HTTP (a session with quiz_show_wrong on,
created over the REST API), then opens the quiz in headless Chromium at three
viewports, picks a wrong answer for the first item and submits. On the
re-render it MEASURES the note under that item:

  * it is visible (a real box, not zero-sized) and red (the --danger colour);
  * it sits just under its own options (0 to 14px below them), left-aligned
    with them (within 2px), and above the next question's label;
  * it is one line at every viewport and never wider than the options.

Why measured: the note is a sibling of the options in `.stacked-form`, which
lays its children out as a flex column with a large gap. Without its own rule
it would take the options' layout and float a full question-gap away from the
item it is about, and nothing would error. Screenshots: _ai/render_check/.
Exits non-zero on any failed check.
"""
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _repo import REPO_ROOT  # noqa: E402
from quiz_answers import CORRECT, WRONG  # noqa: E402
from browser_nav import click_new_doc  # noqa: E402

BASE = (sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:8000').rstrip('/')
AUTH = ('admin', os.environ.get('OTREE_ADMIN_PASSWORD', 'admin'))
SHOTS = os.path.join(REPO_ROOT, '_ai', 'render_check')
VIEWPORTS = [(1920, 1080), (1280, 720), (390, 844)]
DANGER = 'rgb(194, 56, 74)'   # --danger in base.css

_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def new_participant():
    r = requests.post(f'{BASE}/api/sessions', auth=AUTH, json={
        'session_config_name': 'lab', 'num_participants': 1,
        'modified_session_config_fields': {'quiz_show_wrong': True}})
    r.raise_for_status()
    code = r.json()['code']
    d = requests.get(f'{BASE}/api/sessions/{code}', auth=AUTH).json()
    return d['participants'][0]['code']


def http_walk_to_quiz(pcode):
    """GET/POST through the pages before the quiz; return the quiz URL."""
    s = requests.Session()
    r = s.get(f'{BASE}/InitializeParticipant/{pcode}')
    for _ in range(15):
        if '/quiz/' in r.url:
            return r.url
        data = {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                'participant_id_url': ''} if '/welcome/' in r.url else {}
        csrf = r.text.split('name="csrftoken" value="', 1)
        if len(csrf) == 2:
            data['csrftoken'] = csrf[1].split('"', 1)[0]
        r = s.post(r.url, data=data)
    raise AssertionError(f'never reached the quiz (at {r.url})')


MEASURE = """(first) => {
  const box = el => { const b = el.getBoundingClientRect();
                      return {x: b.left, y: b.top, w: b.width, h: b.height,
                              bottom: b.bottom, right: b.right}; };
  const input = document.querySelector(`input[name="${first}"]`);
  const options = input.closest('.stacked-form > div');
  const note = document.querySelector('.quiz-wrong');
  if (!note) return {note: null};
  let nextLabel = note.nextElementSibling;
  while (nextLabel && nextLabel.tagName !== 'P') nextLabel = nextLabel.nextElementSibling;
  const cs = getComputedStyle(note);
  return {note: box(note), options: box(options),
          next: nextLabel ? box(nextLabel) : null,
          color: cs.color, lineHeight: parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.4,
          text: note.innerText.trim(), count: document.querySelectorAll('.quiz-wrong').length,
          afterOptions: options.nextElementSibling === note};
}"""


def main():
    from playwright.sync_api import sync_playwright
    os.makedirs(SHOTS, exist_ok=True)
    first = next(iter(CORRECT))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(ignore_default_args=['--hide-scrollbars'])
        try:
            for w, h in VIEWPORTS:
                section(f'{w}x{h}')
                url = http_walk_to_quiz(new_participant())
                page = browser.new_page(viewport={'width': w, 'height': h})
                page.goto(url)
                check(page.locator('.quiz-wrong').count() == 0,
                      'the first view of the quiz shows no note')
                for field, value in CORRECT.items():
                    page.check(f'input[name="{field}"][value="{value}"]')
                page.check(f'input[name="{first}"][value="{WRONG[first]}"]')
                # The failed submit re-renders the quiz at the SAME URL: wait for
                # the new document, not for a URL change (browser_nav.py).
                click_new_doc(page, page.locator('.button-row .next-button').last)
                m = page.evaluate(MEASURE, first)
                page.screenshot(path=os.path.join(SHOTS, f'quiz_show_wrong_{w}x{h}.png'),
                                full_page=True)
                if not check(m.get('note') is not None, 'the failed submit shows a note'):
                    page.close()
                    continue
                n, o, nx = m['note'], m['options'], m['next']
                check(m['count'] == 1 and m['text'] == 'This answer is not correct.',
                      f"one note, worded right ({m['count']}, {m['text']!r})")
                check(m['afterOptions'], 'it directly follows the wrong item\'s options')
                check(n['h'] > 0 and n['w'] > 0, f"it is a real box ({n['w']:.0f}x{n['h']:.0f}px)")
                check(m['color'] == DANGER, f"it is red, the --danger colour ({m['color']})")
                gap = n['y'] - o['bottom']
                check(0 <= gap <= 14, f'it sits just under its options ({gap:.1f}px below)')
                check(abs(n['x'] - o['x']) <= 2, f"left-aligned with the options ({n['x'] - o['x']:.1f}px)")
                check(n['right'] <= o['right'] + 1, 'no wider than the options')
                check(n['h'] <= m['lineHeight'] * 1.5,
                      f"one line ({n['h']:.1f}px, line height {m['lineHeight']:.1f}px)")
                if nx is not None:
                    check(nx['y'] - n['bottom'] >= 10,
                          f"the next question starts clearly below it ({nx['y'] - n['bottom']:.1f}px)")
                page.close()
        finally:
            browser.close()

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
