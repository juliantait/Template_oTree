#!/usr/bin/env python
"""PASSIVE FOCUS TRACE — derived from the SCREEN RECORDER's stream since
2026-12-07 (aidetection/screenrec.focus_trace; focus_trace.js and its two
hidden inputs are gone), still PRODUCES a record, still independent of the tab
monitor.

WHAT THIS PROVES, AND WHY EACH CHECK EARNS ITS PLACE
----------------------------------------------------
Client-side instrumentation: *wiring can be verified, a silent refusal to run
cannot — unless something asserts that observations actually ARRIVE.* So this
drives the value all the way into the `main.Player` row (§2) and drives the
browser half in a real Chromium (§5).

  §1  WIRING. ON: the task page carries the recorder (SCREENREC + screenrec.js)
      and NO focus-trace hidden inputs any more (the numbers are never posted).
      OFF: the columns stay blank even though a stream arrives (the lab runs
      the recorder for other triggers).
  §2  THE OBSERVATION ARRIVES. The stream riding the task POST
      (screenrec_final) becomes main.Player.focus_trace_departures /
      _unfocused_ms, read back from the database, by the old rules.
  §3  NO-JS SUBMIT IS SAFE. No stream: the task submits, both columns read
      back None via field_maybe_none (exactly the old empty-hidden-input case).
  §4  INDEPENDENT OF THE TAB MONITOR. A positive trace with ZERO tab-monitor
      violations; a tab loss (old focus_loss, and a hidden-tab `D` event) does
      not move the trace columns.
  §5  THE exp_pilots CLAIMS, real Chromium, real screenrec.js, read in the
      database after a real submit: blur + hidden = ONE departure; a separate
      departure counts again; a blur right after a mousedown is ignored; an
      interval still OPEN at submit is counted.

RUN (boots oTree in-process against a throwaway DB and self-hosts uvicorn):

    python scripts/tests/focus_trace_test.py

Without a browser §5 is SKIPPED (and said so, loudly), never silently passed.
Exit 0 = all run checks passed.
"""
import os
import socket
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse

# THROWAWAY DB + PRODUCTION, before importing oTree (writing_tests.md: a leak
# test against a DEBUG server measures oTree's var-dump, not the participant's
# page; and the repo's own db.sqlite3 must never be touched).
_TMPDIR = tempfile.mkdtemp(prefix='tmpl_focus_trace_')
os.environ['DATABASE_URL'] = f"sqlite:///{os.path.join(_TMPDIR, 'db.sqlite3')}"
os.environ['OTREE_PRODUCTION'] = '1'
os.environ.setdefault('OTREE_SECRET_KEY', 'focus-trace-check')

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402  (also puts REPO_ROOT on sys.path)

# oTree opens the RELATIVE name db.sqlite3 in the CWD at import time and ignores
# the path inside a sqlite DATABASE_URL — import otree.database chdir'd into the
# temp dir so the connection binds there, then chdir back (the template roots
# and _static are equally CWD-relative). See otree_inprocess.boot / render_check.
os.chdir(_TMPDIR)
import otree.database  # noqa: E402
os.chdir(REPO_ROOT)

import otree.main as otree_main  # noqa: E402
otree_main.setup()

from otree.database import engine, AnyModel, DBSession  # noqa: E402
AnyModel.metadata.create_all(engine)

import requests  # noqa: E402
import uvicorn  # noqa: E402
from otree.asgi import app  # noqa: E402
from otree.session import create_session  # noqa: E402
from otree.models import Participant, Session  # noqa: E402
from otree.common import get_models_module  # noqa: E402

from core import common  # noqa: E402
import main  # noqa: E402
from http_flow_test import FormParser, build_payload  # noqa: E402

_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


# --------------------------------------------------------------------------
# a REAL server (the browser and the HTTP walk both need one)
# --------------------------------------------------------------------------
def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Server:
    def __init__(self):
        self.port = free_port()
        self.base = f'http://127.0.0.1:{self.port}'
        cfg = uvicorn.Config(app, host='127.0.0.1', port=self.port,
                             log_level='error', lifespan='on')
        self._server = uvicorn.Server(cfg)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def start(self):
        self._thread.start()
        deadline = time.time() + 30
        while time.time() < deadline:
            if getattr(self._server, 'started', False):
                return
            time.sleep(0.05)
        raise RuntimeError('uvicorn did not start')

    def stop(self):
        self._server.should_exit = True
        self._thread.join(timeout=10)


DESKTOP_UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
              'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 '
              'Safari/537.36')
# The quiz answered from the item definitions, not from the page (production
# ships no solutions) — the one derivation, like the other suites here.
from quiz_answers import CORRECT as QUIZ_CORRECT  # noqa: E402


def anon_code(session_code):
    s = DBSession()
    try:
        return s.query(Session).filter_by(code=session_code).one()._anonymous_code
    finally:
        s.close()


def page_of(url):
    parts = urlparse(str(url)).path.strip('/').split('/')
    return parts[3] if len(parts) >= 5 and parts[0] == 'p' else None


def code_of(url):
    parts = urlparse(str(url)).path.strip('/').split('/')
    return parts[1] if len(parts) >= 3 and parts[0] == 'p' else None


def walk_to(base, session, stop, limit=90):
    """Enter through the real front door and post pages until `stop` is current.

    Returns (participant_code, requests.Session, last_response) so the caller can
    keep posting from the stopped page with the SAME cookie jar."""
    s = requests.Session()
    s.headers['User-Agent'] = DESKTOP_UA
    r = s.get(f'{base}/join/{anon_code(session.code)}', allow_redirects=True)
    answers = dict(QUIZ_CORRECT)
    for _ in range(limit):
        assert r.status_code < 500, f'HTTP {r.status_code} at {r.url}'
        if page_of(r.url) == stop:
            return code_of(r.url), s, r
        fp = FormParser()
        fp.feed(r.text)
        if not fp.found_form:
            break
        r = s.post(r.url, data=build_payload(fp.inputs, {}, answers, warn=False),
                   allow_redirects=True)
    raise AssertionError(f'never reached {stop}; stuck at {r.url}')


def main_player(participant_code, round_number=1):
    """The main.Player row for a participant, read via the ORM. Nullable columns
    are read with field_maybe_none in the caller, never bare."""
    s = DBSession()
    try:
        p = s.query(Participant).filter_by(code=participant_code).one()
        MainPlayer = get_models_module('main').Player
        pl = (s.query(MainPlayer)
              .filter(MainPlayer.participant_id == p.id,
                      MainPlayer.round_number == round_number).one())
        return dict(
            departures=pl.field_maybe_none('focus_trace_departures'),
            unfocused_ms=pl.field_maybe_none('focus_trace_unfocused_ms'),
            tab_task=p.vars.get('tab_monitor_focus_loss_count'),
            tab_dq=p.vars.get('tab_monitor_disqualified'),
            exit_code=p.vars.get('exit_code'),
        )
    finally:
        s.close()


def post_game_form(base, s, resp, overrides):
    """POST the current (GameStart) form with `overrides` merged in, exactly as a
    browser would submit its hidden fields. Returns the response."""
    fp = FormParser()
    fp.feed(resp.text)
    payload = build_payload(fp.inputs, overrides, {}, warn=False)
    # an input the page's JavaScript adds at submit (screenrec_final) is not
    # in the served form: post it as the browser would
    payload.update({k: v for k, v in overrides.items() if k not in payload})
    return s.post(resp.url, data=payload, allow_redirects=True)


# ==========================================================================
def _final(resp_html, events):
    """The screenrec_final value a browser would post for this page."""
    import json
    import re
    m = re.search(r'var js_vars = (\{.*?\});\s*</script>', resp_html, re.S)
    sr = json.loads(m.group(1)).get('SCREENREC') if m else None
    if not sr:
        return None
    return json.dumps({'load': sr['load'], 'pi': sr['pi'], 'pg': sr['pg'], 'b': [[1, events]]})


STREAM = [[0, 'L', {}], [100, 'B'], [1334, 'F'],                 # 1234 ms, blur only
          [2000, 'H'], [2010, 'B'], [3000, 'V'], [3005, 'F'],    # 1000 ms, ONE departure
          [3200, 'B', 'g'], [3210, 'F'],                         # click guard: not one
          [3500, 'X', 'submit']]


def http_checks(server):
    section('1. wiring — the recorder on the task page, no hidden inputs any more')
    sess_on = create_session('prolific', num_participants=2)
    code_on, s_on, resp_on = walk_to(server.base, sess_on, 'GameStart')
    html_on = resp_on.text
    check('"SCREENREC"' in html_on and 'aidetection/screenrec.js' in html_on,
          'flag ON: the task page carries the screen recorder (SCREENREC + screenrec.js)')
    check('focus_trace_departures' not in html_on and 'focus_trace.js' not in html_on,
          'flag ON: no focus-trace hidden inputs and no focus_trace.js (derived on the server now)')
    check('slider_payoff_points' in html_on, 'the page is the real task page (it carries the slider)')

    sess_off = create_session('lab', num_participants=2,
                              modified_session_config_fields={'telemetry_focus_trace': False})
    code_off, s_off, resp_off = walk_to(server.base, sess_off, 'GameStart')
    check('"SCREENREC"' in resp_off.text,
          'flag OFF in the lab: the recorder still runs there (for the other triggers)…')
    post_game_form(server.base, s_off, resp_off, {'screenrec_final': _final(resp_off.text, STREAM)})
    row_off = main_player(code_off)
    check(row_off['departures'] is None and row_off['unfocused_ms'] is None,
          f'…but the focus-trace columns stay blank with the flag OFF ({row_off["departures"]})')

    section('2. THE OBSERVATION ARRIVES — the stream on the POST reaches main.Player')
    post_game_form(server.base, s_on, resp_on, {'screenrec_final': _final(html_on, STREAM)})
    row = main_player(code_on)
    check(row['departures'] == 2,
          f'focus_trace_departures = 2 (blur; hidden+blur once; the guarded blur not) (={row["departures"]})')
    check(abs((row['unfocused_ms'] or 0) - 2234.0) < 1e-6,
          f'focus_trace_unfocused_ms = 1234 + 1000 (={row["unfocused_ms"]})')

    section('3. no-JS submit is safe — no stream, no 500, read back as None')
    sess_njs = create_session('prolific', num_participants=2)
    code_njs, s_njs, resp_njs = walk_to(server.base, sess_njs, 'GameStart')
    r_after = post_game_form(server.base, s_njs, resp_njs, {})
    check(r_after.status_code < 500, f'the no-JS task submit did not 500 (HTTP {r_after.status_code})')
    check(page_of(r_after.url) != 'GameStart', 'the participant advanced past the task page')
    row_njs = main_player(code_njs)
    check(row_njs['departures'] is None and row_njs['unfocused_ms'] is None,
          'both columns read back as None via field_maybe_none')

    section('4. independent of the tab monitor')
    check((row['tab_task'] or 0) == 0 and not row['tab_dq'],
          'a participant with a positive focus trace has ZERO tab-monitor violations')
    s = DBSession()
    try:
        p = s.query(Participant).filter_by(code=code_on).one()
        MainPlayer = get_models_module('main').Player
        pl = (s.query(MainPlayer)
              .filter(MainPlayer.participant_id == p.id,
                      MainPlayer.round_number == 1).one())
        main.GameStart.live_method(pl, {'type': 'focus_loss', 'event_id': 'ft1'})
        s.commit()
        tab_now = p.vars.get('tab_monitor_focus_loss_count')
        ft_dep = pl.field_maybe_none('focus_trace_departures')
        ft_ms = pl.field_maybe_none('focus_trace_unfocused_ms')
    finally:
        s.close()
    check(tab_now == 1, f'the tab monitor counted its own (old) focus_loss (tab count={tab_now})…')
    check(ft_dep == 2 and abs((ft_ms or 0) - 2234.0) < 1e-6,
          '…and the focus_trace_* columns are UNCHANGED by it — the two never cross-write')


def browser_checks(server):
    section('5. the exp_pilots claims — real Chromium, real screenrec.js, real submit')
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        print(f'  [skip] playwright not importable ({e}); §5 not run')
        return False
    try:
        pw = sync_playwright().start()
    except Exception as e:
        print(f'  [skip] could not start playwright ({e}); §5 not run')
        return False
    browser = None
    try:
        try:
            browser = pw.chromium.launch()
        except Exception as e:
            print(f'  [skip] Chromium will not launch ({e}); §5 not run — see '
                  f'docs/headless_chromium_recipe.md')
            return False
        sess = create_session('prolific', num_participants=2)
        code, _, resp = walk_to(server.base, sess, 'GameStart')
        page = browser.new_page()
        page.goto(str(resp.url), wait_until='load')
        page.evaluate("""() => { window.__hidden = false;
            Object.defineProperty(document, 'hidden', {configurable: true, get: () => window.__hidden}); }""")
        page.wait_for_timeout(400)

        def fire(target, type_):
            page.evaluate("([t, e]) => (t === 'win' ? window : document).dispatchEvent(new Event(e))",
                          [target, type_])

        def set_hidden(v):
            page.evaluate("(v) => { window.__hidden = v; }", v)

        check(page.evaluate('() => !!window.__screenrec'), 'screenrec.js runs on the served task page')
        fire('win', 'blur')                 # one departure reported twice
        set_hidden(True)
        fire('doc', 'visibilitychange')
        time.sleep(0.2)
        set_hidden(False)
        fire('doc', 'visibilitychange')
        fire('win', 'focus')
        set_hidden(True)                    # a separate departure
        fire('doc', 'visibilitychange')
        time.sleep(0.1)
        set_hidden(False)
        fire('doc', 'visibilitychange')
        fire('win', 'focus')
        page.evaluate("() => document.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}))")
        fire('win', 'blur')                 # inside the click guard
        fire('win', 'focus')
        time.sleep(0.4)
        set_hidden(True)                    # an interval left OPEN at submit
        fire('doc', 'visibilitychange')
        time.sleep(0.3)
        page.evaluate("""() => { const s = document.querySelector('input[name=slider_payoff_points]');
            if (s) { s.value = '50'; } }""")
        with page.expect_navigation(timeout=30000):
            page.evaluate("() => document.getElementById('form').requestSubmit()")
        row = main_player(code)
        check(row['departures'] == 3,
              f'blur+hidden = ONE, a separate one counts, the guarded blur does not, the open one at '
              f'submit does: 3 departures (={row["departures"]})')
        check((row['unfocused_ms'] or 0) >= 550,
              f'the unfocused ms include the interval still OPEN at submit (={row["unfocused_ms"]})')
        return True
    finally:
        if browser is not None:
            browser.close()
        pw.stop()


def main_test():
    server = Server()
    server.start()
    try:
        http_checks(server)
        browser_checks(server)
    finally:
        server.stop()

    print(f'\n{"FAILED: " + str(len(_failures)) + " check(s)" if _failures else "ALL CHECKS PASSED"}')
    for f in _failures:
        print(f'  - {f}')
    sys.exit(1 if _failures else 0)


if __name__ == '__main__':
    main_test()
