"""THE INPUT TRACER'S EQUIVALENCE HARNESS (AI detection iteration 4).

One page, one browser, the SAME input: the three recorders the input tracer
replaced (frozen copies in scripts/tests/legacy_inputtrace/: pagewatch.js,
pagetrace.js, telemetry_capture.js, as of e57f947) and the new pair
(_static/aidetection/screenrec.js + inputtrace.js) run side by side on one
harness page, under Playwright's FAKE CLOCK (paused; advanced by the scenario),
so every script reads the same time. The scenario drives real and synthetic
input; the page's submit is stopped after every capture listener ran, and the
hidden inputs the five scripts wrote into the form are read back: exactly
what the server would receive on the POST.

  run_scenarios() -> {name: {'pagewatch': snap, 'pagetrace': snap,
                              'telemetry': blob, 'inputtrace': payload,
                              'screenrec': payload}}

Used by inputtrace_browser_check.py (live, against the frozen old scripts) and
to write inputtrace_equivalence_fixture.json, which
inputtrace_legacy_equivalence_test.py replays in-process with no browser.
"""
import json
import os

_TESTS = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_TESTS))
LEGACY = os.path.join(_TESTS, 'legacy_inputtrace')
STATIC = os.path.join(_ROOT, '_static', 'aidetection')

BASE = 'http://harness.test'
PATH = '/p/abc123de/intro/quiz/7'
LOAD = '1796636551512beef'

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>harness</title>
<style>body{margin:0;font:16px sans-serif} .row{margin:24px 40px} #form{padding:20px}
.hp-decoy{position:absolute;left:-9999px}</style>
<script>var js_vars = %(jv)s;</script>
<script src="/legacy/pagewatch.js"></script>
<script src="/legacy/pagetrace.js"></script>
<script src="/new/screenrec.js"></script>
<script src="/new/inputtrace.js"></script>
</head><body><div class="container">
<form id="form" method="post" action="%(path)s">
 <div class="row"><label>Age <input type="text" name="age" id="id_age"></label></div>
 <div class="row"><label>Comment <textarea name="comment" id="id_comment"></textarea></label></div>
 <div class="row"><label>Prefilled <input type="text" name="pid" value="P-123"></label></div>
 <div class="row">Q1 <label><input type="radio" name="q1" value="1">one</label>
   <label><input type="radio" name="q1" value="2">two</label></div>
 <div class="row"><label><input type="checkbox" name="agree" value="on">agree</label></div>
 <div class="row"><select name="colour"><option value="">-</option><option value="r">red</option>
   <option value="g">green</option></select></div>
 <div class="row"><input type="range" name="slider" min="0" max="100" value="50"></div>
 <div class="hp-decoy"><input type="checkbox" name="decoy_box"></div>
 <div class="row"><input type="hidden" name="telemetry_quiz" id="telemetry_quiz" value=""></div>
 <div class="row" style="height:900px">filler</div>
 <div class="row"><button type="submit" class="next-button" id="next">Next</button></div>
</form></div>
<script src="/legacy/telemetry_capture.js"></script>
<script>
window.__stopped = 0;
window.addEventListener('submit', function (ev) { ev.preventDefault(); window.__stopped += 1; });
</script>
</body></html>"""

JS_VARS = {
    'SCREENREC': {'v': 1, 'pi': 7, 'load': LOAD, 'pg': 'intro/quiz#7', 'thr': 4000, 'cap': 400,
                  'trig': {}},
    'INPUTTRACE': {'v': 1, 'pi': 7, 'load': LOAD, 'pg': 'intro/quiz#7', 'cap': 6000},
    'TELEMETRY_CONFIG': {'target': 'telemetry_quiz', 'page': 'quiz'},
}

READ_FORM = """() => {
  const v = n => { const e = document.querySelector('input[name="' + n + '"]'); return e ? e.value : null; };
  return {pagewatch: v('pagewatch_final'), pagetrace: v('pagetrace_final'),
          telemetry: v('telemetry_quiz'), inputtrace: v('inputtrace_final'),
          screenrec: v('screenrec_final'), stopped: window.__stopped};
}"""


def _route(page):
    files = {'/legacy/pagewatch.js': os.path.join(LEGACY, 'pagewatch.js'),
             '/legacy/pagetrace.js': os.path.join(LEGACY, 'pagetrace.js'),
             '/legacy/telemetry_capture.js': os.path.join(LEGACY, 'telemetry_capture.js'),
             '/new/screenrec.js': os.path.join(STATIC, 'screenrec.js'),
             '/new/inputtrace.js': os.path.join(STATIC, 'inputtrace.js')}
    html = PAGE % {'jv': json.dumps(JS_VARS), 'path': PATH}

    def handler(route):
        url = route.request.url[len(BASE):]
        if route.request.method == 'POST':
            route.fulfill(status=204, body='')      # a form.submit(): the page stays
        elif url.split('?')[0] in files:
            with open(files[url.split('?')[0]], encoding='utf-8') as fh:
                route.fulfill(status=200, content_type='application/javascript', body=fh.read())
        elif url.startswith(PATH):
            route.fulfill(status=200, content_type='text/html', body=html)
        else:
            route.fulfill(status=204, body='')
    page.route(BASE + '/**', handler)


def _tick(page, ms):
    page.clock.run_for(ms)


def _type(page, text, gap=120):
    for ch in text:
        page.keyboard.type(ch)
        _tick(page, gap)


def _move(page, points, gap=16):
    for x, y in points:
        page.mouse.move(x, y)
        _tick(page, gap)


def _line(a, b, n):
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n + 1)]


HIDE = """() => {
  Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
  Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
  window.dispatchEvent(new Event('blur'));
  document.dispatchEvent(new Event('visibilitychange')); }"""
SHOW = """() => {
  Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
  Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'visible'});
  document.dispatchEvent(new Event('visibilitychange'));
  window.dispatchEvent(new Event('focus')); }"""


def scenario_human(page):
    """A person: a mouse path, clicks, typing, a paste, a slider, a select, a
    window blur, a hidden tab, a right-edge exit and a re-entry, a resize, a
    foreign node, scrolling, an idle gap, a submit click."""
    _tick(page, 300)
    _move(page, _line((600, 400), (220, 60), 12))
    page.mouse.click(220, 60)                      # into the age field
    _tick(page, 200)
    _type(page, '34')
    _move(page, _line((220, 60), (300, 120), 6))
    page.mouse.click(300, 120)                     # the comment
    _tick(page, 150)
    _type(page, 'fine', gap=90)
    # a paste: the event plus a big value change (no paste contents exist here)
    page.evaluate("""() => { const t = document.getElementById('id_comment');
        t.dispatchEvent(new ClipboardEvent('paste', {bubbles: true}));
        t.value = t.value + ' ' + 'x'.repeat(70);
        t.dispatchEvent(new Event('input', {bubbles: true})); }""")
    _tick(page, 400)
    q = page.locator('input[name="q1"][value="2"]').bounding_box()
    _move(page, _line((300, 120), (q['x'] + 4, q['y'] + 4), 8))
    page.mouse.click(q['x'] + 4, q['y'] + 4)
    _tick(page, 300)
    page.select_option('select[name="colour"]', 'g')
    _tick(page, 200)
    sl = page.locator('input[name="slider"]').bounding_box()
    _move(page, _line((q['x'], q['y']), (sl['x'] + 10, sl['y'] + 5), 6))
    page.mouse.down()
    _move(page, _line((sl['x'] + 10, sl['y'] + 5), (sl['x'] + 60, sl['y'] + 5), 5))
    page.mouse.up()
    _tick(page, 300)
    page.keyboard.press('Tab')                     # a key outside a text field
    _tick(page, 200)
    page.evaluate("() => document.dispatchEvent(new ClipboardEvent('copy', {bubbles: true}))")
    _tick(page, 100)
    page.evaluate("() => window.dispatchEvent(new Event('blur'))")
    _tick(page, 1500)
    page.evaluate("() => window.dispatchEvent(new Event('focus'))")
    _tick(page, 300)
    page.evaluate(HIDE)
    _tick(page, 2500)
    page.evaluate(SHOW)
    _tick(page, 400)
    # the pointer leaves by the right edge, comes back far away (a re-entry,
    # never a teleport), then one far jump on the page (a teleport)
    _move(page, _line((sl['x'] + 60, sl['y'] + 5), (1270, 300), 6))
    page.evaluate("""() => { const r = document.documentElement;
        r.dispatchEvent(new MouseEvent('mouseleave', {clientX: 1285, clientY: 300}));
        document.dispatchEvent(new MouseEvent('mouseout', {clientX: 1285, clientY: 300, relatedTarget: null, bubbles: true})); }""")
    _tick(page, 900)
    page.evaluate("""() => { document.body.dispatchEvent(new MouseEvent('mouseover',
        {clientX: 100, clientY: 500, relatedTarget: null, bubbles: true})); }""")
    _move(page, [(100, 500), (104, 503)])
    _move(page, [(900, 120)])                       # one move far from the last: a teleport
    _tick(page, 200)
    page.mouse.wheel(0, 300)
    _tick(page, 60)
    page.mouse.wheel(0, 200)
    _tick(page, 300)
    page.set_viewport_size({'width': 900, 'height': 760})
    _tick(page, 700)
    page.evaluate("""() => { const d = document.createElement('div'); d.id = 'ext-panel-root';
        d.className = 'sidepanel'; d.textContent = 'Assistant'; d.setAttribute('data-ext', '1');
        document.body.appendChild(d); }""")
    _tick(page, 1200)                               # idle
    page.locator('#next').scroll_into_view_if_needed()
    _tick(page, 100)
    b = page.locator('#next').bounding_box()
    _move(page, _line((900, 120), (b['x'] + 10, b['y'] + 8), 10))
    page.mouse.click(b['x'] + 10, b['y'] + 8)
    _tick(page, 50)


def scenario_agent(page):
    """An agent-like page: no pointer path, values set by script (some with
    events, some without), untrusted clicks, focus by script, a checkbox
    ticked by script, a key sent to a field, then form.submit()."""
    _tick(page, 500)
    page.evaluate("""() => {
        const age = document.getElementById('id_age');
        age.focus();
        age.value = '41';
        age.dispatchEvent(new Event('input', {bubbles: true}));
        age.dispatchEvent(new Event('change', {bubbles: true}));
    }""")
    _tick(page, 400)
    page.evaluate("""() => { document.querySelector('input[name="q1"][value="1"]').click(); }""")
    _tick(page, 300)
    page.evaluate("""() => { const c = document.getElementById('id_comment'); c.value = 'set by script, no event at all'; }""")
    _tick(page, 600)                                # the 250 ms poll sees it: a 'v'
    page.evaluate("""() => { const b = document.querySelector('input[name="agree"]'); b.checked = true; }""")
    _tick(page, 300)
    page.evaluate("""() => { const s = document.querySelector('select[name="colour"]'); s.value = 'r';
        s.dispatchEvent(new Event('change', {bubbles: true})); }""")
    _tick(page, 300)
    page.evaluate("""() => { const d = document.querySelector('input[name="decoy_box"]'); d.click(); }""")
    _tick(page, 200)
    page.evaluate("""() => document.getElementById('id_age').dispatchEvent(
        new KeyboardEvent('keydown', {key: '4', bubbles: true}))""")
    _tick(page, 100)
    page.evaluate("""() => { document.dispatchEvent(new MouseEvent('mousemove',
        {clientX: 0, clientY: 0, bubbles: true})); document.dispatchEvent(new MouseEvent('mousemove',
        {clientX: 640, clientY: 380, bubbles: true})); }""")
    _tick(page, 900)
    page.evaluate("() => document.getElementById('form').requestSubmit()")
    _tick(page, 50)


SCENARIOS = {'human': scenario_human, 'agent': scenario_agent}


def run_scenarios(names=None):
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=['--no-sandbox'])
        try:
            for name in (names or SCENARIOS):
                ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
                page = ctx.new_page()
                try:
                    page.clock.install(time=1796636551.0)
                    page.clock.pause_at(1796636551.512)
                    _route(page)
                    page.goto(BASE + PATH, wait_until='commit')
                    page.wait_for_selector('#next', state='attached')
                    _tick(page, 20)
                    SCENARIOS[name](page)
                    got = page.evaluate(READ_FORM)
                    rec = {}
                    for k in ('pagewatch', 'pagetrace', 'telemetry', 'inputtrace', 'screenrec'):
                        raw = got.get(k)
                        rec[k] = json.loads(raw) if raw else None
                    rec['stopped'] = got.get('stopped')
                    out[name] = rec
                finally:
                    ctx.close()
        finally:
            browser.close()
    return out


def events(payload):
    """The events of a form payload {load, pi, pg, b: [[seq, ev], ...]} in
    the server's order (sorted by t, stable), as screenrec.ingest stores them."""
    ev = []
    for _seq, batch in sorted((payload or {}).get('b') or [], key=lambda x: x[0]):
        ev.extend(batch)
    ev = [[int(e[0]), *e[1:]] for e in ev]
    ev.sort(key=lambda e: e[0])
    return ev


if __name__ == '__main__':
    import sys
    res = run_scenarios()
    if len(sys.argv) > 1:
        with open(sys.argv[1], 'w', encoding='utf-8') as fh:
            json.dump(res, fh, indent=1)
        print('written', sys.argv[1])
    else:
        print(json.dumps({k: {kk: (len(json.dumps(vv)) if vv else vv) for kk, vv in v.items()}
                          for k, v in res.items()}, indent=1))
