#!/usr/bin/env python3
"""THE BLOCKING OVERLAY in a real browser, MEASURED: real prodserver, real
Chromium (_static/global/css/blockov.css, _static/global/js/blockov.js; the
decision is in .claude/decisions/screening_and_integrity.md, "One shared live
channel and one blocking overlay").

  1  BlockOv.show on a REAL participant page (the consent page), at 1280x720
     and 390x844: the overlay is fixed and covers the whole viewport exactly,
     the page underneath is not reachable at the centre (elementFromPoint), the
     white box sits wholly inside the viewport, the variant's edge colour is the
     one the stylesheet promises (device = amber, not the takeover's red
     backdrop), a hostile title is shown as TEXT (no element injected), the page
     behind stops scrolling, and BlockOv.hide removes it and the lock;
  2  the 'excluded' variant keeps the takeover's red backdrop;
  3  lockScroll: false keeps the page's scrollbar class off;
  4  THE DEVICE-LOCK PAGE (core/devicelock.py) as a phone gets it after
     consenting on a computer, with JAVASCRIPT DISABLED, at 390x844 and on a
     short 320x568 phone: the server-rendered overlay is visible and covers the
     viewport, its title and copy are readable, the box stays reachable (inside
     the viewport, or the overlay scrolls to it), and the page carries no form.
  5  THE WAY OUT on that page (a Prolific session with a real device code),
     JAVASCRIPT DISABLED, on the short 320x568 phone: the quiet button is
     visible and reachable (scrolled to inside the overlay if need be), a real
     tap navigates to the device code's Prolific URL (the request is caught,
     nothing leaves the machine), and the server recorded exit code -10.

Screenshots: _ai/screenshots/blockov/ (gitignored).

Run (needs Playwright, requests and oTree):
    python scripts/tests/blockov_render_check.py
Exit 0 = all checks passed.
"""
import os
import re
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402

SHOTS = os.environ.get('BLOCKOV_SHOTS') or os.path.join(REPO_ROOT, '_ai', 'screenshots', 'blockov')
os.makedirs(SHOTS, exist_ok=True)
os.environ.setdefault('SCREEN_LOCK_SHOTS', SHOTS)

import requests  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from screen_lock_test import (Server, _failures, api_session, check, participant_codes,  # noqa: E402
                              participant_vars, section)  # noqa: E402

HOSTILE = '<img id="injected" src="x" onerror="window.__pwned=1">Hi'
AMBER = 'rgb(217, 138, 0)'
RED = 'rgb(194, 56, 74)'

MEASURE = """(id) => {
  const ov = document.getElementById(id);
  if (!ov) return null;
  const r = ov.getBoundingClientRect();
  const box = ov.querySelector('.blockov__box');
  const b = box.getBoundingClientRect();
  const cs = getComputedStyle(ov);
  const at = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
  return {
    x: r.x, y: r.y, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight,
    position: cs.position, display: cs.display, bg: cs.backgroundColor,
    z: parseInt(cs.zIndex, 10),
    edge: getComputedStyle(box).borderTopColor,
    box: {l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width},
    centreInside: !!(at && ov.contains(at)),
    title: ov.querySelector('.blockov__title').textContent,
    injected: !!document.getElementById('injected') || !!window.__pwned,
    locked: document.documentElement.classList.contains('blockov-open'),
    htmlOverflow: getComputedStyle(document.documentElement).overflow,
  };
}"""


def scenario_show(browser, url, label, vp):
    section(f'1. BlockOv.show on the consent page at {label}')
    ctx = browser.new_context(viewport=vp)
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_load_state('load')
    check(page.evaluate('typeof window.BlockOv') == 'object', f'{label}: BlockOv is loaded on a participant page')
    page.evaluate("""(t) => BlockOv.show({variant: 'device', id: 'blockov-t', title: t,
                       text: 'This study does not work on a phone. Your place is kept.',
                       text2: 'Close this page and open the study again on the device you started on.'})""",
                  HOSTILE)
    page.wait_for_timeout(100)
    m = page.evaluate(MEASURE, 'blockov-t')
    if not check(m is not None, f'{label}: the overlay is in the DOM'):
        ctx.close()
        return
    check(m['position'] == 'fixed' and m['display'] == 'flex', f"{label}: fixed and shown ({m['position']}, {m['display']})")
    check(abs(m['x']) < 1 and abs(m['y']) < 1 and abs(m['w'] - m['vw']) < 1 and abs(m['h'] - m['vh']) < 1,
          f"{label}: covers the viewport exactly ({m['x']},{m['y']} {m['w']}x{m['h']} vs {m['vw']}x{m['vh']})")
    check(m['centreInside'], f'{label}: the page underneath is not reachable at the centre')
    check(m['z'] >= 9000, f"{label}: above the page (z-index {m['z']})")
    bx = m['box']
    check(bx['l'] >= 0 and bx['t'] >= 0 and bx['r'] <= m['vw'] and bx['b'] <= m['vh'],
          f"{label}: the message box is wholly inside the viewport ({bx})")
    check(m['edge'] == AMBER, f"{label}: the device edge is amber ({m['edge']})")
    check(m['bg'] != RED, f"{label}: the device backdrop is NOT the takeover's red ({m['bg']})")
    check(m['title'] == HOSTILE and not m['injected'],
          f'{label}: a hostile title is shown as text, no element injected')
    check(m['locked'] and m['htmlOverflow'] == 'hidden', f"{label}: the page behind stops scrolling ({m['htmlOverflow']})")
    page.screenshot(path=os.path.join(SHOTS, f'blockov_device_{label}.png'))
    page.evaluate("BlockOv.hide('blockov-t')")
    gone = page.evaluate("[!!document.getElementById('blockov-t'), document.documentElement.classList.contains('blockov-open')]")
    check(gone == [False, False], f'{label}: BlockOv.hide removes the overlay and the scroll lock ({gone})')
    ctx.close()


def scenario_variants(browser, url):
    section('2-3. the excluded variant; lockScroll false')
    ctx = browser.new_context(viewport={'width': 1280, 'height': 720})
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_load_state('load')
    page.evaluate("BlockOv.show({variant: 'excluded', id: 'blockov-x', title: 'Ended', text: 'x'})")
    m = page.evaluate(MEASURE, 'blockov-x')
    check(m and m['bg'] == RED, f"excluded: the takeover's red backdrop ({m and m['bg']})")
    page.evaluate("BlockOv.hide('blockov-x')")
    page.evaluate("BlockOv.show({variant: 'neutral', id: 'blockov-n', title: 'N', text: 'x', lockScroll: false})")
    m = page.evaluate(MEASURE, 'blockov-n')
    check(m and not m['locked'], 'lockScroll false: the page keeps its scrolling')
    check(m and m['edge'] == 'rgb(47, 111, 235)', f"neutral: the accent-blue edge ({m and m['edge']})")
    ctx.close()


PHONE_UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 '
            '(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1')
DESKTOP_UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')


def past_consent(server, code):
    """Consent on a computer without JavaScript (requests); return the URL of
    the first page after consent."""
    s = requests.Session()
    s.headers['User-Agent'] = DESKTOP_UA
    r = s.get(f'{server.base}/InitializeParticipant/{code}', timeout=30)
    for _ in range(10):
        m = re.search(r'/p/[^/]+/[^/]+/([^/]+)/\d+', r.url)
        page = m.group(1) if m else None
        if page not in ('startpage', 'welcome'):
            return r.url
        data = {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                'participant_id_url': ''} if page == 'welcome' else {}
        r = s.post(r.url, data=data, timeout=30)
    raise RuntimeError(f'never got past consent ({r.url})')


def scenario_device_page(browser, url, label, vp):
    section(f'4. the device-lock page, JavaScript OFF, phone {label}')
    ctx = browser.new_context(viewport=vp, user_agent=PHONE_UA, java_script_enabled=False,
                              is_mobile=True, has_touch=True)
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_load_state('load')
    m = page.evaluate(MEASURE, 'blockov-device')
    if not check(m is not None, f'{label}: the server-rendered overlay is on the page'):
        ctx.close()
        return
    check(m['position'] == 'fixed' and m['display'] == 'flex',
          f"{label}: visible without JavaScript ({m['position']}, {m['display']})")
    check(abs(m['x']) < 1 and abs(m['y']) < 1 and abs(m['w'] - m['vw']) < 1 and abs(m['h'] - m['vh']) < 1,
          f"{label}: covers the viewport ({m['w']}x{m['h']} vs {m['vw']}x{m['vh']})")
    check(m['title'] == 'Please continue on the device you started on', f"{label}: the title ({m['title']!r})")
    check(m['edge'] == AMBER, f"{label}: the device variant ({m['edge']})")
    bx = m['box']
    reach = page.evaluate("""() => { const o = document.getElementById('blockov-device');
        return {sh: o.scrollHeight, ch: o.clientHeight}; }""")
    check(bx['l'] >= 0 and bx['r'] <= m['vw'] and (bx['b'] <= m['vh'] or reach['sh'] > reach['ch']),
          f"{label}: the box is inside the viewport or the overlay scrolls to it ({bx}, {reach})")
    check(bx['w'] <= m['vw'] - 16, f"{label}: the box keeps a margin from the screen edge (w {bx['w']})")
    body = page.inner_text('body')
    check('This study does not work on a phone. Your place is kept.' in body
          and 'open the study again on the device you started on' in body,
          f'{label}: the copy is readable')
    check(page.locator('form').count() == 0, f'{label}: no form on the page')
    page.screenshot(path=os.path.join(SHOTS, f'device_lock_page_{label}.png'))
    ctx.close()


LEAVE_CODE = 'DEVICE-R3ND3R'


def scenario_leave(browser, server, url, scode, pcode, label, vp):
    section(f'5. the way out, JavaScript OFF, phone {label}')
    ctx = browser.new_context(viewport=vp, user_agent=PHONE_UA, java_script_enabled=False,
                              is_mobile=True, has_touch=True)
    # Playwright does not route the TARGET of a redirect, so the leave POST is
    # caught on its way to OUR server: fetched without following, its 303 kept,
    # and a stub page served in its place. Nothing reaches Prolific; the guard
    # route below would record it if anything tried.
    posts, outside = [], []

    def catch_leave(route):
        if route.request.method != 'POST':
            return route.continue_()
        resp = route.fetch(max_redirects=0)
        posts.append((resp.status, resp.headers.get('location'), route.request.post_data))
        route.fulfill(status=200, content_type='text/html', body='<p>left: stub</p>')
    ctx.route(f'{server.base}/p/**', catch_leave)
    ctx.route('https://app.prolific.com/**', lambda r: (outside.append(r.request.url), r.abort()))
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_load_state('load')
    btn = page.locator('#blockov-device button.exit-button')
    if not check(btn.count() == 1, f'{label}: the overlay carries the one way-out button'):
        ctx.close()
        return
    btn.scroll_into_view_if_needed()
    m = page.evaluate("""() => { const b = document.querySelector('#blockov-device button.exit-button')
        .getBoundingClientRect(); const at = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2);
        return {t: b.top, b: b.bottom, l: b.left, r: b.right, w: b.width, h: b.height,
                vw: innerWidth, vh: innerHeight, hit: !!(at && at.closest('button.exit-button'))}; }""")
    check(m['t'] >= 0 and m['b'] <= m['vh'] and m['l'] >= 0 and m['r'] <= m['vw'] and m['h'] >= 30,
          f'{label}: the button is on screen and tappable-sized ({m})')
    check(m['hit'], f'{label}: nothing covers the button at its centre')
    page.screenshot(path=os.path.join(SHOTS, f'device_lock_leave_{label}.png'))
    btn.tap()
    page.wait_for_selector('text=left: stub', timeout=15000)
    check(len(posts) == 1 and posts[0][2] == 'devicelock_leave=1',
          f'{label}: the tap sent one POST carrying only the leave field ({posts})')
    check(posts and posts[0][0] == 303
          and posts[0][1] == 'https://app.prolific.com/submissions/complete?cc=' + LEAVE_CODE,
          f"{label}: answered 303 (a GET at Prolific, never a repeated POST) to the device code's URL"
          f" ({posts[:1]})")
    check(not outside, f'{label}: nothing was sent to Prolific itself ({outside})')
    code = participant_vars(server, scode, ['exit_code']).get(pcode, {}).get('exit_code')
    check(code == -10, f'{label}: the server recorded exit code -10 ({code})')
    ctx.close()


def main():
    server = Server()
    try:
        server.start()
        sess = api_session(server, 'test', 1)
        code = participant_codes(server, sess)[0]
        url = f'{server.base}/InitializeParticipant/{code}'
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            scenario_show(browser, url, '1280x720', {'width': 1280, 'height': 720})
            scenario_show(browser, url, '390x844', {'width': 390, 'height': 844})
            scenario_variants(browser, url)
            locked = api_session(server, 'test', 1, prolific_allowed_devices=['computer'])
            lurl = past_consent(server, participant_codes(server, locked)[0])
            scenario_device_page(browser, lurl, '390x844', {'width': 390, 'height': 844})
            scenario_device_page(browser, lurl, '320x568', {'width': 320, 'height': 568})
            out = api_session(server, 'prolific', 1, prolific_allowed_devices=['computer'],
                              prolific_device_code=LEAVE_CODE)
            ocode = participant_codes(server, out)[0]
            scenario_leave(browser, server, past_consent(server, ocode), out, ocode,
                           '320x568', {'width': 320, 'height': 568})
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
