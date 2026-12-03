#!/usr/bin/env python3
"""THE SERVER-SIDE ROUND CLOCK in a real browser: real prodserver, real Chromium
(core/page_clock.py + _static/global/js/page_clock.js; decision in
.claude/decisions/task_and_treatments.md, "The server-side round clock").

  0a NO START BEFORE THE PAGE IS SHOWN: base.css held back by the network; no
     start reaches the server while the page cannot be drawn; once it is, the
     start is stamped and the countdown shows 2:00 at that moment.
  0b A HIDDEN TAB does not start the clock; it starts when the tab is shown.
  1  RELOAD: the countdown continues (not a fresh 2:00) and the fixed note
     "You already opened this round. The clock kept running." appears at the
     top without moving the card, and closes by itself after 5 s (OK too).
  2  REOPENED AFTER THE TIME RAN OUT: the note adds " The time ran out while
     the page was closed.", the page submits itself when the note closes, and
     the server stores a time-out with the slider empty.
  3  ON-PAGE TIME-OUT (a 6 s limit): the digits turn amber near the end, the
     page submits itself at 0:00, round_clock_timed_out 1, the value placed in
     time stored.
  S  screenshots of the round with the top bar at 1280x800 and 390x844, with
     the top bar measured: one row on desktop, no horizontal scroll on a phone.

THE SERVER RUNS ON A THROWAWAY COPY of the project (screen_lock_test.Server).
The Player row is read from that copy's SQLite file.

Run (needs Playwright, requests and oTree):
    python scripts/tests/round_clock_browser_test.py
Optional environment:
    ROUND_CLOCK_SHOTS  where screenshots go (default _ai/screenshots/round_clock/)
Exit 0 = all checks passed.
"""
import json
import os
import re
import sqlite3
import sys
import time

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402

SHOTS = os.environ.get('ROUND_CLOCK_SHOTS') or os.path.join(REPO_ROOT, '_ai', 'screenshots', 'round_clock')
os.makedirs(SHOTS, exist_ok=True)
os.environ.setdefault('SCREEN_LOCK_SHOTS', SHOTS)

import requests  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from quiz_answers import CORRECT  # noqa: E402
from screen_lock_test import Server, _failures, api_session, check, participant_codes, section  # noqa: E402

NOTE = 'You already opened this round. The clock kept running.'
AWAY = ' The time ran out while the page was closed.'


def to_game(server, code):
    """Walk to the task page without JavaScript (requests); return its URL."""
    # The task page itself is NEVER fetched here: its first GET is the serve
    # the clock counts, and it belongs to the browser.
    s = requests.Session()
    r = s.get(f'{server.base}/InitializeParticipant/{code}', timeout=30)
    for _ in range(40):
        m = re.search(r'/p/[^/]+/[^/]+/([^/]+)/\d+', r.url)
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


def db_row(server, code, rnd=1):
    con = sqlite3.connect(os.path.join(server.app, 'db.sqlite3'), timeout=10)
    try:
        cur = con.execute(
            'SELECT p.round_clock_json, p.round_clock_reloads, p.round_clock_timed_out, '
            'p.slider_payoff_points FROM main_player p JOIN otree_participant q '
            'ON p.participant_id = q.id WHERE q.code = ? AND p.round_number = ?', (code, rnd))
        j, rel, to, sl = cur.fetchone()
        st = (json.loads(j)['pages'].get('GameStart') or {}) if j else {}
        return {'state': st, 'reloads': rel, 'timed_out': to, 'slider': sl}
    finally:
        con.close()


def shift_start(server, code, seconds, rnd=1):
    con = sqlite3.connect(os.path.join(server.app, 'db.sqlite3'), timeout=10)
    try:
        pid = con.execute('SELECT id FROM otree_participant WHERE code = ?', (code,)).fetchone()[0]
        j = con.execute('SELECT round_clock_json FROM main_player WHERE participant_id = ? AND round_number = ?',
                        (pid, rnd)).fetchone()[0]
        d = json.loads(j)
        st = d['pages']['GameStart']
        for k in ('start', 'served'):
            if st.get(k) is not None:
                st[k] -= seconds
        con.execute('UPDATE main_player SET round_clock_json = ? WHERE participant_id = ? AND round_number = ?',
                    (json.dumps(d), pid, rnd))
        con.commit()
    finally:
        con.close()


def wait_until(pred, timeout=10.0, step=0.1, page=None):
    """Poll pred. With a page, wait on the PAGE (wait_for_timeout), so
    Playwright keeps processing the browser's events (time.sleep would freeze
    page.url and any route handler)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return True
        except Exception:
            pass
        if page is not None:
            page.wait_for_timeout(int(step * 1000))
        else:
            time.sleep(step)
    return False


def clock_text(page):
    return page.locator('#round-timer-clock').inner_text().strip()


def secs(text):
    m = re.match(r'(\d+):(\d\d)', text or '')
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def scenario_render_gate(browser, server, code):
    section('0a. no start while the page cannot be drawn (base.css held back)')
    url = to_game(server, code)
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    page = context.new_page()
    seen = {}

    def hold_css(route):
        # Inside the handler the stylesheet is still on its way: wait 4 s,
        # look at the server half-way, then let it through.
        time.sleep(2.5)
        seen['start_while_held'] = db_row(server, code)['state'].get('start')
        seen['serves_while_held'] = db_row(server, code)['state'].get('serves')
        time.sleep(1.5)
        route.continue_()
    page.route(re.compile(r'.*/global/css/base\.css.*'), hold_css)
    page.goto(url, wait_until='commit')
    check(wait_until(lambda: 'start_while_held' in seen, 10, page=page), 'the stylesheet was held')
    check(seen.get('serves_while_held') == 1 and seen.get('start_while_held') is None,
          f'no start on the server while base.css is still loading ({seen})')
    check(wait_until(lambda: db_row(server, code)['state'].get('start') is not None, 10, page=page),
          'the start is stamped once the page is drawn')
    st = db_row(server, code)['state']
    check(st.get('src') == 'client' and (st.get('load_to_clock') or 0) >= 3500,
          f'src client; load-to-clock covers the held stylesheet ({st.get("load_to_clock")} ms)')
    t = secs(clock_text(page))
    check(t is not None and t >= 118, f'the countdown is ~2:00 when the page appears ({clock_text(page)})')
    context.close()


def scenario_hidden_tab(browser, server, code):
    section('0b. a hidden tab does not start the clock')
    url = to_game(server, code)
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    context.add_init_script("""
        window.__vis = 'hidden';
        Object.defineProperty(document, 'visibilityState', {get: () => window.__vis});
        Object.defineProperty(document, 'hidden', {get: () => window.__vis === 'hidden'});
    """)
    page = context.new_page()
    page.goto(url, wait_until='load')
    page.wait_for_timeout(2500)
    check(db_row(server, code)['state'].get('start') is None, 'hidden for 2.5 s: no start')
    page.evaluate("() => { window.__vis = 'visible'; document.dispatchEvent(new Event('visibilitychange')); }")
    check(wait_until(lambda: db_row(server, code)['state'].get('start') is not None, 5, page=page),
          'shown: the start is stamped')
    context.close()


def scenario_reload(browser, server, code):
    section('1. a reload continues the clock and shows the note (5 s, OK, no jump)')
    url = to_game(server, code)
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    page = context.new_page()
    page.goto(url, wait_until='load')
    check(wait_until(lambda: db_row(server, code)['state'].get('start') is not None, 8, page=page), 'started')
    shift_start(server, code, 40)
    card_before = page.locator('.screen-card').bounding_box()
    page.reload(wait_until='load')
    note = page.locator('#clock-note')
    check(wait_until(lambda: note.is_visible(), 3, page=page), 'the note appears on the reload')
    check(note.locator('.clock-note__text').inner_text().strip() == NOTE, f'note text: {NOTE!r}')
    check(note.locator('button').inner_text().strip() == 'OK', 'the note has an OK button')
    pos = page.evaluate("() => getComputedStyle(document.getElementById('clock-note')).position")
    check(pos == 'fixed', f'the note is fixed ({pos})')
    card_with = page.locator('.screen-card').bounding_box()
    check(card_before and card_with and abs(card_before['y'] - card_with['y']) < 1
          and abs(card_before['height'] - card_with['height']) < 1,
          f'no layout jump: the card is where it was ({card_before["y"]:.0f} -> {card_with["y"]:.0f})')
    t = secs(clock_text(page))
    check(t is not None and 76 <= t <= 81, f'the countdown continued: ~1:20 left ({clock_text(page)})')
    page.screenshot(path=os.path.join(SHOTS, 'round_reload_note_1280.png'))
    check(db_row(server, code)['reloads'] == 1, 'round_clock_reloads = 1')
    page.wait_for_timeout(3000)
    check(note.is_visible(), 'still shown at ~3 s')
    check(wait_until(lambda: not note.is_visible(), 4, page=page), 'closed by itself after ~5 s')
    # the OK button closes it at once
    page.reload(wait_until='load')
    check(wait_until(lambda: note.is_visible(), 3, page=page), 'the note again on a second reload')
    note.locator('button').click()
    check(not note.is_visible(), 'OK closes it at once')
    check(db_row(server, code)['reloads'] == 2, 'round_clock_reloads = 2')
    context.close()


def scenario_away(browser, server, code):
    section('2. reopened after the time ran out: note, self-submit, time-out stored')
    url = to_game(server, code)
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    page = context.new_page()
    page.goto(url, wait_until='load')
    check(wait_until(lambda: db_row(server, code)['state'].get('start') is not None, 8, page=page), 'started')
    page.close()
    shift_start(server, code, 200)
    page = context.new_page()
    page.goto(f'{server.base}/InitializeParticipant/{code}', wait_until='load')
    note = page.locator('#clock-note')
    check(wait_until(lambda: note.is_visible(), 3, page=page), 'the note appears')
    check(note.locator('.clock-note__text').inner_text().strip() == NOTE + AWAY,
          'the note says the time ran out while the page was closed')
    check(clock_text(page) == '0:00', 'the countdown shows 0:00')
    check(page.locator('#slider_payoff_points').is_disabled(), 'the slider is locked')
    page.screenshot(path=os.path.join(SHOTS, 'round_time_ran_out_1280.png'))
    ok = wait_until(lambda: '/payoff/' in page.url, 9, page=page)
    check(ok, f'the page submits itself when the note closes ({page.url})')
    r = db_row(server, code)
    check(r['timed_out'] == 1 and r['state'].get('server_timeout') == 1 and r['slider'] is None,
          f'stored as a time-out, slider empty ({r["timed_out"]}, {r["slider"]})')
    context.close()


def scenario_on_page_timeout(browser, server, code):
    section('3. on-page time-out (6 s limit): amber near the end, self-submit, value kept')
    url = to_game(server, code)
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    page = context.new_page()
    page.goto(url, wait_until='load')
    check(wait_until(lambda: db_row(server, code)['state'].get('start') is not None, 8, page=page), 'started')
    slider = page.locator('#slider_payoff_points')
    slider.focus()
    for _ in range(3):
        page.keyboard.press('ArrowRight')
    page.wait_for_timeout(300)
    low = page.evaluate("() => document.getElementById('round-timer').classList.contains('is-low')")
    colour = page.evaluate("() => getComputedStyle(document.getElementById('round-timer-clock')).color")
    check(low and colour == 'rgb(154, 91, 0)', f'the last 10 s: amber digits ({colour})')
    ok = wait_until(lambda: '/payoff/' in page.url, 12, page=page)
    check(ok, f'the page submits itself at 0:00 ({page.url})')
    r = db_row(server, code)
    check(r['timed_out'] == 1 and r['state'].get('server_timeout') == 0 and r['slider'] is not None,
          f'a time-out on the page; the value placed in time stored ({r["slider"]})')
    context.close()


def scenario_shots(browser, server, codes):
    section('S. the round with the top bar: 1280x800 and 390x844 (first view, no note)')
    for code, name, vp in ((codes[0], '1280', {'width': 1280, 'height': 800}),
                           (codes[1], '390', {'width': 390, 'height': 844})):
        url = to_game(server, code)
        context = browser.new_context(viewport=vp, device_scale_factor=2 if name == '390' else 1)
        page = context.new_page()
        page.goto(url, wait_until='load')
        page.wait_for_timeout(2600)
        m = page.evaluate("""() => {
            const bar = document.querySelector('.round-topbar').getBoundingClientRect();
            const r = document.querySelector('.round-topbar__round').getBoundingClientRect();
            const t = document.querySelector('.round-timer').getBoundingClientRect();
            return {barW: bar.width, roundTop: r.top, timerTop: t.top, timerRight: t.right,
                    barRight: bar.right, scrollW: document.documentElement.scrollWidth,
                    vw: window.innerWidth};
        }""")
        check(m['scrollW'] <= m['vw'], f'{name}: no horizontal scroll ({m["scrollW"]} <= {m["vw"]})')
        check(abs(m['timerRight'] - m['barRight']) < 2, f'{name}: the timer sits at the right edge')
        if name == '1280':
            check(abs(m['roundTop'] - m['timerTop']) < 8, f'{name}: round and timer on one row')
        before = page.locator('#round-timer').bounding_box()
        page.wait_for_timeout(1500)
        after = page.locator('#round-timer').bounding_box()
        check(before == after, f'{name}: the timer does not move as the seconds tick')
        page.screenshot(path=os.path.join(SHOTS, f'round_topbar_{name}.png'))
        context.close()


def main():
    server = Server()
    try:
        server.start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            sess = api_session(server, 'test', 6)
            codes = participant_codes(server, sess)
            scenario_render_gate(browser, server, codes[0])
            scenario_hidden_tab(browser, server, codes[1])
            scenario_reload(browser, server, codes[2])
            scenario_away(browser, server, codes[3])
            scenario_shots(browser, server, codes[4:6])
            short = api_session(server, 'test', 1, round_time_limit_s=6)
            scenario_on_page_timeout(browser, server, participant_codes(server, short)[0])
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
