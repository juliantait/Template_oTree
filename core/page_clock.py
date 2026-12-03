"""THE SERVER-SIDE PAGE CLOCK: a time limit on a page that a reload cannot reset.

Ported from the Experts study (common/roundclock.py, 2026-12-03) and made
generic: any page that subclasses ``TimedPage`` gets a countdown whose clock is
held by the SERVER. The shipped task page (``main.GameStart``) is one, so every
game round is timed by default (``round_time_limit_s``, 120 s; 0 = untimed).

WHY NOT oTree's OWN ``timeout_seconds``
---------------------------------------
oTree's built-in timer also survives a reload, but it starts when the page is
SERVED (the expiry is stamped before the browser has drawn anything), so a slow
load, a background tab or a page whose stylesheet has not arrived eats into the
participant's time unseen. And it has no "you already opened this" note. This
clock starts only once the page content is actually ON SCREEN, and the server
still owns it. Rejected alternative recorded in
.claude/decisions/task_and_treatments.md ("The server-side round clock").

HOW IT WORKS
------------
  * START. The browser (``_static/global/js/page_clock.js``) waits until the
    page is really shown: window ``load`` (every stylesheet, script, image),
    ``document.fonts.ready``, the card laid out, the tab VISIBLE, then two
    painted frames. Only then does it send ``{type: 'page_clock', ev: 'start'}``
    over the page's live socket. The server stamps the start on arrival, ONCE
    (first message wins, never overwritten), in server time. Serving the page
    stamps nothing but ``served``.
  * RELOAD / REOPEN. Every GET of the page is counted (``TimedPage.get``). On a
    later serve the server works out the time used so far and hands it to the
    page in ``js_vars.page_clock``; the countdown continues from there and a
    fixed note says "You already opened this round. The clock kept running."
  * THE FALLBACK. A reload that finds NO start stamped takes the FIRST serve
    as the start (src 'served'). Applied on the second serve only, never the
    first: on a normal load the start is the browser's message, but blocking
    that message and reloading must not buy a fresh clock. A participant whose
    first load was slow loses at most that load time.
  * TIME RAN OUT WHILE THE PAGE WAS CLOSED. A serve after start + limit closes
    the page on the server as a time-out (``server_timeout``); the page shows the
    note with " The time ran out while the page was closed." and submits itself
    when the note closes.
  * ENFORCEMENT AT SUBMIT (``finish``, from ``before_next_page``). A page the
    server closed, or a submit arriving more than ``GRACE_S`` after the limit
    (a blocked countdown, an edited script), is stored as a TIME-OUT with
    ``server_timeout`` 1, whatever the browser sent; the page's own code then
    discards answers that came after the time (main.GameStart: the slider is
    stored empty). An on-page time-out (the countdown hit 0 and the page
    submitted itself) posts ``round_clock_timed_out=1`` and is stored as a
    time-out; that flag is believed only once the limit is (nearly) reached.
  * STALE TABS. oTree routes a live message by page CLASS NAME only, so a tab
    left open on round 1's GameStart reaches round 2's row. Each page carries
    the index it was rendered at (``js_vars.page_clock.pageIndex``) and a
    message from another index is ignored (logged as 'stale').

NO JAVASCRIPT: nothing is sent, no start is stamped, and the page is untimed
(no countdown is running for them either). Known gap, as in Experts: blocking
the start message AND never reloading leaves the page untimed too.

WHERE IT IS STORED (a timed page's Player model carries these three fields;
copy them from ``main.Player`` when you add a timed page to another app):
  * ``round_clock_json``      JSON, one entry per timed page of the round,
                              keyed by page class name (shape below);
  * ``round_clock_reloads``   serves after the first (0 = never reloaded);
  * ``round_clock_timed_out`` 1 = the round's timed page ended on a time-out,
                              0 = submitted in time, empty = untimed.
  One timed page per round is the supported case; with several, the two flat
  columns describe the last one finished (the JSON keeps each).

STATE (per page)::

  {"limit": s, "served": epoch, "serves": n, "reloads": n,
   "start": epoch, "src": "client" | "served", "clock_start": browser epoch,
   "load_to_clock": ms, "end": epoch, "secs": s, "timed_out": 0|1,
   "server_timeout": 0|1, "events": [{"ts", "ev", ...}]}

  events: 'reload', 'server_timeout' (closed at a serve or at submit), 'stale'
  (a message from another page index), 'early_claim' (the browser said
  "time-out" with time left; not believed).

NEVER RAISES into a page: every entry point is wrapped; on any failure the page
behaves as an untimed page.
"""
import json
import time

from core import common
from core.participant_tab_monitor import MonitoredPage

STATE_VERSION = 1
MSG_TYPE = 'page_clock'
# A submit up to this many seconds after the limit still counts as the page's
# own time-out (the countdown hit 0 and the POST was on its way). Later than
# that, the server closes the page itself.
GRACE_S = 5
_MAX_EVENTS = 40

JSON_FIELD = 'round_clock_json'
RELOADS_FIELD = 'round_clock_reloads'
TIMED_OUT_FIELD = 'round_clock_timed_out'

# The note's wording (Julian, approved for Experts 2026-12-03). The round's own
# word ("round") is the template's default; a study whose timed page is not a
# round passes its own text through TimedPage.clock_note_text.
NOTE_TEXT = 'You already opened this round. The clock kept running.'
NOTE_TIMED_OUT = ' The time ran out while the page was closed.'


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------

def limit_s(player, key):
    """The time limit in whole seconds, 0 = untimed. Read through common.cfg,
    so a session frozen before the key existed gets the shipped default."""
    try:
        return max(0, int(common.cfg(player.session.config, key)))
    except Exception:
        return 0


def note_ms(player):
    """How long the reload note stays before it closes itself (ms; 0 = only OK)."""
    try:
        return max(0, int(round(float(common.cfg(player.session.config, 'round_clock_note_s')) * 1000)))
    except Exception:
        return 5000


# ---------------------------------------------------------------------------
# the pure logic (unit-testable: no oTree)
# ---------------------------------------------------------------------------

def new_page_state(limit):
    return {'limit': int(limit), 'served': None, 'serves': 0, 'reloads': 0,
            'start': None, 'events': []}


def _event(st, ev, **kw):
    events = list(st.get('events') or [])
    events.append(dict(ts=round(time.time(), 3), ev=ev, **kw))
    if len(events) > _MAX_EVENTS:
        events = events[:1] + events[-(_MAX_EVENTS - 1):]
    st['events'] = events


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def note_serve(st, now=None):
    """Count one serve. Returns True when it is a reload / reopen. A reload
    with no start stamped takes the FIRST serve as the start (src 'served')."""
    now = time.time() if now is None else now
    first = not st.get('serves')
    st['serves'] = int(st.get('serves') or 0) + 1
    if first:
        st['served'] = round(now, 3)
        return False
    st['reloads'] = int(st.get('reloads') or 0) + 1
    if st.get('start') is None and st.get('served') is not None:
        st['start'], st['src'] = st['served'], 'served'
    _event(st, 'reload', serve=st['serves'])
    return True


def apply_start(st, data, now=None):
    """The browser's start message. First wins. Returns True if stamped."""
    now = time.time() if now is None else now
    if st.get('start') is not None or st.get('end') is not None:
        return False
    st['start'], st['src'] = round(now, 3), 'client'
    if isinstance(data, dict):
        if _num(data.get('clock_start')):
            st['clock_start'] = float(data['clock_start'])
        if _num(data.get('load_to_clock')):
            st['load_to_clock'] = int(data['load_to_clock'])
    return True


def close_if_expired(st, limit, now=None):
    """Close the page as a SERVER time-out if its time has run out. Returns
    True when this call closed it."""
    now = time.time() if now is None else now
    start = st.get('start')
    if limit <= 0 or start is None or st.get('end') is not None:
        return False
    if now - start < limit:
        return False
    st.update(end=round(start + limit, 3), secs=float(limit), timed_out=1, server_timeout=1)
    _event(st, 'server_timeout', at='serve')
    return True


def status(st, limit, now=None):
    """Where the page is NOW: {'state': 'fresh' | 'running' | 'over',
    'elapsed': seconds used (running) or None, 'timedOut': bool}."""
    now = time.time() if now is None else now
    if st.get('end') is not None:
        return {'state': 'over', 'elapsed': None, 'timedOut': bool(st.get('timed_out'))}
    start = st.get('start')
    if start is None:
        return {'state': 'fresh', 'elapsed': None, 'timedOut': False}
    elapsed = max(0.0, round(now - start, 3))
    if limit > 0 and elapsed >= limit:
        return {'state': 'over', 'elapsed': None, 'timedOut': True}
    return {'state': 'running', 'elapsed': elapsed, 'timedOut': False}


def finish_state(st, limit, client_timed_out, now=None):
    """Close the page at SUBMIT. Returns (timed_out, server_timeout)."""
    now = time.time() if now is None else now
    if st.get('end') is not None:                       # closed while away
        return int(st.get('timed_out') or 0), int(st.get('server_timeout') or 0)
    start = st.get('start')
    if start is None:                                   # never started (no JS)
        st.update(end=round(now, 3), secs=None, timed_out=0, server_timeout=0)
        return 0, 0
    secs = now - start
    if limit > 0 and secs > limit + GRACE_S:            # late: the server closes it
        st.update(end=round(start + limit, 3), secs=float(limit), timed_out=1, server_timeout=1)
        _event(st, 'server_timeout', at='submit', late=round(secs - limit, 1))
        return 1, 1
    timed_out = 0
    if client_timed_out:
        if limit > 0 and secs >= limit - GRACE_S:
            timed_out = 1
        else:
            _event(st, 'early_claim', left=round(limit - secs, 1))
    st.update(end=round(now, 3), secs=round(secs, 1), timed_out=timed_out, server_timeout=0)
    return timed_out, 0


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------

def _load_all(player):
    try:
        d = json.loads(player.field_maybe_none(JSON_FIELD) or '')
    except Exception:
        d = None
    if not isinstance(d, dict) or d.get('v') != STATE_VERSION:
        d = {'v': STATE_VERSION, 'pages': {}}
    if not isinstance(d.get('pages'), dict):
        d['pages'] = {}
    return d


def load(player, page_name, limit):
    st = _load_all(player)['pages'].get(page_name)
    return dict(st) if isinstance(st, dict) else new_page_state(limit)


def save(player, page_name, st):
    d = _load_all(player)
    d['pages'][page_name] = st
    setattr(player, JSON_FIELD, json.dumps(d, separators=(',', ':')))
    setattr(player, RELOADS_FIELD, int(st.get('reloads') or 0))


def _page_index(player):
    try:
        return int(player.participant._index_in_pages)
    except Exception:
        return None


def _is_stale(player, data):
    sent = data.get('page_index') if isinstance(data, dict) else None
    if sent is None or sent == '':
        return False
    try:
        sent = int(sent)
    except (TypeError, ValueError):
        return False
    now = _page_index(player)
    return now is not None and sent != now


# ---------------------------------------------------------------------------
# entry points (never raise)
# ---------------------------------------------------------------------------

def on_serve(player, page_name, key):
    """Every GET of a timed page: count it; close it if its time ran out."""
    try:
        limit = limit_s(player, key)
        if not limit:
            return
        st = load(player, page_name, limit)
        note_serve(st)
        close_if_expired(st, limit)
        save(player, page_name, st)
    except Exception:
        pass


def template_vars(player, page_cls):
    """For the top bar: clock_on, clock_text (time left, m:ss, server-rendered so
    the first paint already shows the right time) and clock_pct (bar fill)."""
    try:
        limit = limit_s(player, page_cls.time_limit_key)
        if not limit:
            return dict(clock_on=False, clock_text='', clock_pct=100)
        st = load(player, page_cls.__name__, limit)
        s = status(st, limit)
        left = limit if s['state'] == 'fresh' else (
            0 if s['state'] == 'over' else max(0, limit - int(s['elapsed'])))
        return dict(clock_on=True, clock_text=f'{left // 60}:{left % 60:02d}',
                    clock_pct=round(100 * left / limit))
    except Exception:
        return dict(clock_on=False, clock_text='', clock_pct=100)


def js_vars(player, page_cls):
    """js_vars piece {'page_clock': {...}} for page_clock.js."""
    try:
        limit = limit_s(player, page_cls.time_limit_key)
        if not limit:
            return {'page_clock': {'on': False}}
        st = load(player, page_cls.__name__, limit)
        s = status(st, limit)
        return {'page_clock': {
            'on': True,
            'limit': limit,
            'state': s['state'],
            'elapsed': s['elapsed'],
            'timedOut': s['timedOut'],
            # a reload / reopen of a page whose clock had started
            'resumed': bool(st.get('reloads')) and s['state'] != 'fresh',
            'noteText': getattr(page_cls, 'clock_note_text', NOTE_TEXT),
            'noteTimedOut': NOTE_TIMED_OUT,
            'noteMs': note_ms(player),
            'pageIndex': _page_index(player),
        }}
    except Exception:
        return {'page_clock': {'on': False}}


def live(player, data, page_cls):
    """The handler for {'type': 'page_clock', ...}. Returns None (no reply)."""
    try:
        limit = limit_s(player, page_cls.time_limit_key)
        if not limit or not isinstance(data, dict):
            return None
        name = page_cls.__name__
        st = load(player, name, limit)
        if _is_stale(player, data):
            _event(st, 'stale', sent=data.get('page_index'))
            save(player, name, st)
            return None
        if data.get('ev') == 'start' and apply_start(st, data):
            save(player, name, st)
    except Exception:
        pass
    return None


def finish(player, page_cls):
    """before_next_page of a timed page. Writes round_clock_timed_out and the
    JSON; returns {'timed_out': 0|1, 'server_timeout': 0|1} (both 0 when the page
    is untimed). A page whose time the SERVER closed must discard answers made
    after the time (server_timeout 1). Never raises."""
    out = {'timed_out': 0, 'server_timeout': 0}
    try:
        limit = limit_s(player, page_cls.time_limit_key)
        if not limit:
            return out
        name = page_cls.__name__
        st = load(player, name, limit)
        client = player.field_maybe_none(TIMED_OUT_FIELD) in (1, '1', True)
        timed_out, server_timeout = finish_state(st, limit, client)
        save(player, name, st)
        setattr(player, TIMED_OUT_FIELD, timed_out)
        out.update(timed_out=timed_out, server_timeout=server_timeout)
    except Exception:
        pass
    return out


def form_fields(player, page_cls):
    """The hidden field the page's countdown fills at an on-page time-out.
    On the form only when the page is timed."""
    return [TIMED_OUT_FIELD] if limit_s(player, page_cls.time_limit_key) else []


# ---------------------------------------------------------------------------
# the page base
# ---------------------------------------------------------------------------

class TimedPage(MonitoredPage):
    """A page with a server-side time limit. Subclass it (before the page's
    other base, e.g. ``class GameStart(TimedPage, TaskPage)``) and:

      * add ``page_clock.form_fields(player, <Page>)`` to get_form_fields and
        render the hidden ``round_clock_timed_out`` input (game.html);
      * spread ``page_clock.template_vars(player, <Page>)`` into
        vars_for_template and include the top bar partial
        (``_static/global/html/round_topbar.html``) and page_clock.js;
      * call ``page_clock.finish(player, <Page>)`` first in before_next_page and
        discard the answers when it returns ``server_timeout`` 1.

    ``time_limit_key`` names the session-config key holding the limit
    (default ``round_time_limit_s``; 0 = untimed). ``clock_note_text`` is the
    reload note's first sentence.

    live_method and js_vars are WRAPPED per subclass (``__init_subclass__``):
    the clock's message type is answered here and everything else is DELEGATED
    to the inherited monitor handler, and the clock's js_vars are SPREAD over
    the monitor's (the four-pieces rule in core/participant_tab_monitor.py). A
    subclass that defines its own js_vars must spread
    ``page_clock.js_vars(player, <Page>)`` itself.
    """
    time_limit_key = 'round_time_limit_s'
    clock_note_text = NOTE_TEXT

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if 'live_method' not in cls.__dict__:
            inner = getattr(cls.live_method, '_page_clock_inner', cls.live_method)

            def _live(player, data, _cls=cls, _inner=inner):
                if isinstance(data, dict) and data.get('type') == MSG_TYPE:
                    return live(player, data, _cls)
                return _inner(player, data) if _inner else None
            _live._page_clock_inner = inner
            cls.live_method = staticmethod(_live)
        if 'js_vars' not in cls.__dict__:
            inner_js = getattr(cls.js_vars, '_page_clock_inner', cls.js_vars)

            def _js(player, _cls=cls, _inner=inner_js):
                base = {}
                try:
                    base = dict(_inner(player) or {})
                except Exception:
                    base = {}
                base.update(js_vars(player, _cls))
                return base
            _js._page_clock_inner = inner_js
            cls.js_vars = staticmethod(_js)

    def get(self):
        # Count the SERVE here (GET only), not in vars_for_template, which oTree
        # also runs when it re-renders a POST with form errors.
        try:
            if self._is_displayed():
                on_serve(self.player, type(self).__name__, self.time_limit_key)
        except Exception:
            pass
        return super().get()
