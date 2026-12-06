#!/usr/bin/env python3
"""THE TIER-3 TAKEOVER OPENED THROUGH THE POPUP LADDER, in a real browser
(global.js `openPopupModal` / `closePopupModal`, the `popup--takeover` rule in
tabmonitor.css; .claude/decisions/styling_and_ui.md, "Popups are a four-tier
ladder").

The takeover's CSS is `.tabmon-overlay`'s: display:none until `.is-visible`.
The ladder's generic opener only cleared `hidden`, so "Preview the takeover" in
template.html (and any takeover a study opens with data-popup-open) stayed
invisible, while the opener still disabled the page's forward controls and
trapped Tab inside the invisible panel, with no visible way to close it.

The page is a FIXTURE: the takeover specimen cut VERBATIM out of
_static/global/html/template.html (between its TIER 3 comment and the blocking
overlay's), plus a forward control, served with the REAL base.css,
tabmonitor.css and global.js from disk (template.html itself is an ibis page
body with form fields, not a page any route serves). So the check follows the
real specimen and the real code.

  1  the trigger opens it: fixed, display flex, covering the 1280x720 viewport,
     above the page at the centre, the title readable; the forward control is
     disabled while it is open;
  2  it is a takeover: Escape and a backdrop click do NOT close it;
  3  its demonstration close button closes it: hidden again, display none, the
     forward control re-enabled and focus back on the trigger.

Screenshot: _ai/screenshots/popup_takeover/ (gitignored).

Run (needs Playwright):  python scripts/tests/popup_takeover_check.py
Exit 0 = all checks passed.
"""
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

SHOTS = os.path.join(REPO_ROOT, '_ai', 'screenshots', 'popup_takeover')
os.makedirs(SHOTS, exist_ok=True)
GLOBAL = os.path.join(REPO_ROOT, '_static', 'global')
START = '<!-- TIER 3 — TAKEOVER'
END = '<!-- TIER 3, SECOND SKIN'

_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def specimen():
    with open(os.path.join(GLOBAL, 'html', 'template.html'), encoding='utf-8') as f:
        src = f.read()
    a, b = src.index(START), src.index(END)
    return src[a:b]


def fixture():
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="http://fixture.test/css/base.css">
<link rel="stylesheet" href="http://fixture.test/css/tabmonitor.css">
<link rel="stylesheet" href="http://fixture.test/css/blockov.css">
</head><body><div class="experimental-screen"><div class="screen-card narrative-card">
<div class="experimental-content">{specimen()}</div>
<div class="button-row"><button type="button" class="next-button" id="fwd">Next</button></div>
</div></div>
<script src="http://fixture.test/js/global.js"></script></body></html>"""


def serve(route):
    url = route.request.url
    if url == 'http://fixture.test/':
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=fixture())
    rel = url[len('http://fixture.test/'):].split('?')[0]
    path = os.path.join(GLOBAL, *rel.split('/'))
    if not os.path.isfile(path):
        return route.fulfill(status=404, body='')
    kind = 'text/css' if path.endswith('.css') else 'application/javascript'
    with open(path, 'rb') as f:
        route.fulfill(status=200, content_type=kind, body=f.read())


STATE = """() => {
  const p = document.getElementById('demo-takeover');
  const r = p.getBoundingClientRect(), cs = getComputedStyle(p);
  const at = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
  return {hidden: p.hidden, display: cs.display, position: cs.position,
          x: r.x, y: r.y, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight,
          centre: !!(at && p.contains(at)),
          title: (document.getElementById('demo-takeover-title') || {}).innerText || '',
          fwdDisabled: document.getElementById('fwd').disabled,
          focus: document.activeElement && document.activeElement.getAttribute('data-popup-open')};
}"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={'width': 1280, 'height': 720})
        ctx.route('http://fixture.test/**', serve)
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto('http://fixture.test/')
        page.wait_for_load_state('load')

        section('0. the fixture')
        trigger = page.locator('[data-popup-open="demo-takeover"]')
        check(trigger.count() == 1 and 'Preview the takeover' in trigger.inner_text(),
              'the specimen trigger from template.html is on the page')
        s = page.evaluate(STATE)
        check(s['hidden'] and s['display'] == 'none' and not s['fwdDisabled'],
              f"closed at load: hidden, not displayed, forward control enabled ({s['display']})")

        section('1. Preview the takeover opens it')
        trigger.click()
        page.wait_for_timeout(150)
        s = page.evaluate(STATE)
        check(not s['hidden'] and s['display'] == 'flex' and s['position'] == 'fixed',
              f"shown: display {s['display']}, position {s['position']}")
        check(abs(s['x']) < 1 and abs(s['y']) < 1 and abs(s['w'] - s['vw']) < 1 and abs(s['h'] - s['vh']) < 1,
              f"covers the viewport ({s['x']},{s['y']} {s['w']}x{s['h']} vs {s['vw']}x{s['vh']})")
        check(s['centre'], 'it is what sits at the centre of the screen')
        check(s['title'] == 'The study has paused', f"the title is readable ({s['title']!r})")
        check(s['fwdDisabled'], 'the forward control is disabled while it is open')
        page.screenshot(path=os.path.join(SHOTS, 'takeover_open_1280x720.png'))

        section('2. a takeover is not dismissed by Escape or the backdrop')
        page.keyboard.press('Escape')
        page.mouse.click(10, 10)
        page.wait_for_timeout(100)
        s = page.evaluate(STATE)
        check(not s['hidden'] and s['display'] == 'flex', f"still open ({s['display']})")

        section('3. the demonstration close button closes it and restores the page')
        try:
            page.locator('#demo-takeover [data-popup-close]').click(timeout=3000)
            clicked = True
        except Exception:
            clicked = False
        check(clicked, 'the close button is visible and clickable')
        page.wait_for_timeout(100)
        s = page.evaluate(STATE)
        check(s['hidden'] and s['display'] == 'none', f"closed: hidden, display {s['display']}")
        check(not s['fwdDisabled'], 'the forward control is enabled again')
        check(s['focus'] == 'demo-takeover', f"focus is back on the trigger ({s['focus']})")
        check(not errors, f'no page errors ({errors})')
        browser.close()
    print()
    if _failures:
        print(f'FAILED: {len(_failures)} check(s)')
        for f in _failures:
            print('  -', f)
        sys.exit(1)
    print(f'ALL CHECKS PASSED (screenshot in {SHOTS})')


if __name__ == '__main__':
    main()
