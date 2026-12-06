#!/usr/bin/env python3
"""THE PAYOFF SLIDER BY TOUCH on a phone-sized screen: real prodserver, real
Chromium with touch emulation (_static/global/js/slider_elicit.js; the decision
is in .claude/decisions/task_and_treatments.md, "The slider is placed by touch
on a phone").

The task page's slider starts with NO value and a hidden thumb (the
no-starting-value design). On iOS Safari a native range moves only by dragging
its thumb, so a hidden thumb meant nothing to tap and nothing visible to grab
(found in the Experts study on an iPhone, 2026-12-04). slider_elicit.js now
places the value from the finger itself. Real iOS is not available here; this
drives Chromium's touch emulation, which shows the second failure the Experts
suite caught: a vertical swipe that STARTS on the line jumps the value.

  0  the line spans the card at 390px (the Experts layout fix is not needed);
  1  a TAP sets the value under the finger, the thumb and read-out appear;
  2  an UP/DOWN swipe that starts on the line scrolls the page and leaves the
     value alone (a 390x460 window, so the task page is taller than the screen
     and has somewhere to scroll);
  3  a SIDEWAYS drag moves the value with the finger and does not scroll;
  4  the value placed by touch is what the server stores;
  5  a mouse click on a desktop still works as before.

Real taps (page.touchscreen.tap); drags and swipes through CDP
Input.dispatchTouchEvent. Screenshots in _ai/screenshots/slider_touch/.

Run (needs Playwright, requests and oTree):
    python scripts/tests/slider_touch_browser_check.py
Exit 0 = all checks passed.
"""
import os
import re
import sqlite3
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402

SHOTS = os.environ.get('SLIDER_TOUCH_SHOTS') or os.path.join(REPO_ROOT, '_ai', 'screenshots', 'slider_touch')
os.makedirs(SHOTS, exist_ok=True)
os.environ.setdefault('SCREEN_LOCK_SHOTS', SHOTS)

import requests  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import Server, _failures, api_session, check, participant_codes, section  # noqa: E402

IPHONE_UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 '
             '(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1')
DESKTOP_UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
URL_RE = re.compile(r'/p/[^/]+/[^/]+/([^/]+)/\d+')
SLIDER = '#slider_payoff_points'


def to_game(server, code):
    """Walk to the task page without JavaScript (requests); return its URL."""
    s = requests.Session()
    s.headers['User-Agent'] = DESKTOP_UA
    r = s.get(f'{server.base}/InitializeParticipant/{code}', timeout=30)
    for _ in range(40):
        m = URL_RE.search(r.url)
        page = m.group(1) if m else None
        data = {'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                            'participant_id_url': ''},
                'quiz': dict(CORRECT)}.get(page, {})
        r = s.post(r.url, data=data, timeout=30, allow_redirects=False)
        nxt = r.headers.get('location', '')
        if nxt.startswith('/'):
            nxt = server.base + nxt
        if '/GameStart/' in nxt:
            return nxt
        r = s.get(nxt, timeout=30)
    raise RuntimeError(f'never reached GameStart ({r.url})')


def stored(server, code, rnd=1):
    db = os.path.join(server.app, 'db.sqlite3')
    con = sqlite3.connect(db)
    try:
        return con.execute(
            'SELECT p.slider_payoff_points FROM main_player p JOIN otree_participant op '
            'ON p.participant_id = op.id WHERE op.code = ? AND p.round_number = ?',
            (code, rnd)).fetchone()[0]
    finally:
        con.close()


def state(page):
    return page.evaluate("""() => {
      const s = document.querySelector('#slider_payoff_points');
      const root = s.closest('.slider-elicit');
      return {value: Number(s.value), unset: root.classList.contains('is-unset'),
              readout: root.querySelector('.slider-value').textContent.trim(),
              scrollY: window.scrollY, scrollX: window.scrollX};
    }""")


def track(page):
    page.locator(SLIDER).scroll_into_view_if_needed()
    page.evaluate("window.scrollBy(0, -80)")
    return page.evaluate("""() => { const r = document.querySelector('#slider_payoff_points')
        .getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; }""")


def expect_at(r, frac):
    """The value the native control shows at `frac` of the line (the thumb's
    centre runs from half a thumb in at each end; thumb 30px)."""
    th = 30.0
    x = r['x'] + th / 2 + frac * (r['w'] - th)
    return x, round(frac * 100)


def touch(cdp, kind, x, y):
    pts = [] if kind == 'touchEnd' else [{'x': x, 'y': y, 'id': 1}]
    cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': pts})


def gesture(page, cdp, x0, y0, x1, y1, steps=8):
    touch(cdp, 'touchStart', x0, y0)
    for i in range(1, steps + 1):
        touch(cdp, 'touchMove', x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
        page.wait_for_timeout(16)
    touch(cdp, 'touchEnd', x1, y1)
    page.wait_for_timeout(700)


def scenario_phone(browser, server, code):
    url = to_game(server, code)
    ctx = browser.new_context(viewport={'width': 390, 'height': 460}, user_agent=IPHONE_UA,
                              is_mobile=True, has_touch=True, device_scale_factor=2)
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_load_state('load')
    page.wait_for_timeout(300)
    cdp = ctx.new_cdp_session(page)

    section('0. the line at 390px')
    r = track(page)
    # Experts' second failure was a 25px line (two word ends and the value in
    # one row). This slider's line spans the card: anything over 70% of the
    # screen leaves a thumb-wide (30px) target far from either end.
    check(r['w'] >= 0.7 * 390, f"the line spans the card at 390px ({r['w']:.0f}px)")
    st = state(page)
    check(st['unset'] and st['readout'] == '—', f'no starting value: thumb hidden, read-out "—" ({st})')

    section('1. a tap sets the value under the finger')
    x, want = expect_at(r, 0.25)
    page.touchscreen.tap(x, r['y'] + r['h'] / 2)
    page.wait_for_timeout(700)
    st = state(page)
    check(not st['unset'] and abs(st['value'] - want) <= 2 and st['readout'] == str(st['value']),
          f"tap at 25%: value {st['value']} (want ~{want}), read-out {st['readout']!r}, thumb shown")
    page.screenshot(path=os.path.join(SHOTS, 'phone_after_tap.png'))
    tapped = st['value']

    section('2. an up/down swipe from the line scrolls and leaves the value alone')
    r = track(page)
    before = state(page)
    x, _ = expect_at(r, 0.85)
    y = r['y'] + r['h'] / 2
    scrollable = page.evaluate('document.scrollingElement.scrollHeight - innerHeight - scrollY')
    check(scrollable > 5, f'the page can scroll further down ({scrollable}px): the swipe has room')
    gesture(page, cdp, x, y, x + 3, y - 160)
    st = state(page)
    check(st['value'] == tapped and not st['unset'],
          f"value unchanged by the swipe ({tapped} -> {st['value']})")
    check(st['scrollY'] > before['scrollY'],
          f"the page scrolled ({before['scrollY']} -> {st['scrollY']})")

    section('3. a sideways drag moves the value and does not scroll')
    r = track(page)
    before = state(page)
    x0, _ = expect_at(r, 0.25)
    x1, want = expect_at(r, 0.75)
    y = r['y'] + r['h'] / 2
    gesture(page, cdp, x0, y, x1, y + 4)
    st = state(page)
    check(abs(st['value'] - want) <= 2, f"drag 25% -> 75%: value {st['value']} (want ~{want})")
    check(st['scrollY'] == before['scrollY'] and st['scrollX'] == 0,
          f"the page did not scroll ({before['scrollY']} -> {st['scrollY']}, x {st['scrollX']})")
    page.screenshot(path=os.path.join(SHOTS, 'phone_after_drag.png'))
    dragged = st['value']

    section('4. the value placed by touch is what the server stores')
    with page.expect_navigation():
        page.locator('input.next-button').click()
    got = stored(server, code)
    check(got == dragged, f'stored slider_payoff_points {got} == {dragged}')
    ctx.close()


def scenario_desktop(browser, server, code):
    section('5. a mouse click on a desktop works as before')
    url = to_game(server, code)
    ctx = browser.new_context(viewport={'width': 1280, 'height': 800}, user_agent=DESKTOP_UA)
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_load_state('load')
    r = track(page)
    x, want = expect_at(r, 0.6)
    page.mouse.click(x, r['y'] + r['h'] / 2)
    page.wait_for_timeout(200)
    st = state(page)
    check(not st['unset'] and abs(st['value'] - want) <= 2,
          f"click at 60%: value {st['value']} (want ~{want})")
    ctx.close()


def main():
    server = Server()
    try:
        server.start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            sess = api_session(server, 'test', 2, round_time_limit_s=0)
            codes = participant_codes(server, sess)
            scenario_phone(browser, server, codes[0])
            scenario_desktop(browser, server, codes[1])
            browser.close()
    finally:
        server.destroy()
    print()
    if _failures:
        print(f'FAILED: {len(_failures)} check(s)')
        for f in _failures:
            print('  -', f)
        sys.exit(1)
    print(f'ALL CHECKS PASSED (screenshots in {SHOTS})')


if __name__ == '__main__':
    main()
