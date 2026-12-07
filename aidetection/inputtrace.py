"""THE INPUT TRACER, server half (AI detection iteration 4, 2026-12-07; the
screen recorder spec `_ai/screen_recorder_spec.md`, "iteration B").

ONE recorder for what the participant (or an agent) does INSIDE the page: the
pointer path, clicks, keystroke times, value changes, paste / copy, hand-back
timing. Browser half: `_static/aidetection/inputtrace.js`. It replaced three
recorders, and their stored outputs are now DERIVED here from its one stream
(pure functions below; scripts/tests/inputtrace_legacy_equivalence_test.py
holds them equal to what the old scripts wrote):

  page watch (pagewatch.js / pagewatch.py)      participant.page_watch
      its input half (path, clk, der, hb) from this stream; its window half
      (win, focus, pres, inj) from the screen recorder's (screenrec.py)
  page trace (pagetrace.js / pagetrace.py)      participant.page_trace
  behaviour capture (telemetry_capture.js)      before.Player.telemetry_welcome,
      intro.Player.telemetry_quiz and their participant copies (the bot_*
      columns of scripts/format_session_data.py read these, unchanged)

RECORD-ONLY: nothing here decides or shows anything, online or in the lab;
recording never depends on arming. Never key identities, typed values or
clipboard contents.

WHERE IT RUNS (`scope`): every page while `input_tracer`, or one of the old
keys `page_watch` / `page_trace`, is on (they are COMPAT ALIASES: each also
asks for its derived field); only the welcome and the quiz page while just
`telemetry_behaviour_capture` is on (the Prolific profile: the old capture's
footprint, nothing more). Off everywhere else. A config that runs the tracer
runs the screen recorder too (screenrec.active), since the window half of the
derived fields lives there; both use the same page-load id and clock origin.

THE STREAM (one record per page LOAD, keyed like screen_log; `t` = ms since
the load, the screen recorder's origin)
  [0,'L',{t0,v}]                 load (t0 = epoch ms)
  [t,'P',x,y]                    a pointer path sample (at most one per 50 ms, cap 1500)
  [t,'TP',px]                    a teleport (first 50; the count is N.tp)
  [t,'CD'|'CU'|'CC',{x,y,in,ea,ob,foc,tr,sm,...}]   mousedown / mouseup / click
                                 (the page watch's clk record; CD adds nm, jp,
                                 dl, aj, tp; a paired CU carries the hold h; cap 300)
  [t,'k',field,tr(,tkey)]        keydown, never the key (tkey: the page trace's field)
  [t,'i'|'c'|'v',field,tr,pm,kd] a REAL value change: input / change event / set
                                 with no event (script); pm / kd ms since pointer / key
  [t,'f',field,tr]               focusin on a field
  [t,'s'|'w','',tr]              scroll / wheel (at most one per 100 ms)
  [t,'E',ic,key,len,kc,fl]       EVERY DOM input ('i') / change ('c') event: value
                                 length (-1 not a string), kc 't' text / 'c' choice,
                                 fl bits 1 decoy-or-liveform, 2 our own input, 4 no
                                 keydown since the last change, 8 pointer in the
                                 500 ms before, 16 a range
  [t,'PA'] / [t,'CO']            paste / copy (never their contents)
  [t,'G',start]                  an idle gap >= 500 ms ending at t
  [t,'FI',kind] / [t,'FA',kind,tr] / [t,'FF',field]  first trusted input / first
                                 input / first focus on a field
  [t,'SB',{d,k,ga,mx,tr,h,via}]  a submit (its trigger: press / key / script)
  [t,'N',{...}]                  the exact counters, past every cap (latest wins)
  [t,'ES',zero,no_event,prefilled,carried,reshown]  the end-state scan
  [t,'X',via] / [t,'Z',n]        page exit / n events over the per-load cap

TRANSPORT: the screen recorder's (one implementation, screenrec.ingest /
store_post / store_beacon with this module's spec): live {'type':'inputtrace',
pi, load, pg, seq, ev} (ack reply), the hidden input `inputtrace_final` on the
POST (hooks.page_post), POST /inputtrace_beacon. Caps EV_MAX events per load,
TOTAL_MAX characters per participant (participant_extra['input_log_dropped']).

STORED: participant.input_log = {load key: {page, app, round, pi, load, rx, sq,
ev}}, plus the derived fields above, written as the stream arrives.

ONE RELEASE OF COMPATIBILITY: a page still open on the cached pagewatch.js /
pagetrace.js / telemetry_capture.js keeps working: their live types
('pagewatch', 'pagetrace'), hidden inputs (`pagewatch_final`,
`pagetrace_final`, `telemetry_welcome`, `telemetry_quiz`) and beacon routes
(/pagewatch_beacon, /pagetrace_beacon) are still stored as before (LEGACY
section at the end).

NEVER RAISES into a page.
"""
import json

MSG_TYPE = 'inputtrace'
FIELD = 'input_log'
FORM_FIELD = 'inputtrace_final'
DROPPED_KEY = 'input_log_dropped'
BEACON_PATH = '/inputtrace_beacon'
BEACON_ROUTE_NAME = 'AIDetectionInputTraceBeacon'
BEACON_MAX = 64_000
POST_MAX = 1_000_000
EV_MAX = 6000
EV_CHARS = 2000
TOTAL_MAX = 2_500_000
VERSION = 1

# the pages the old behaviour capture ran on: page class name -> its name in
# the blob and the Player field it fills (before.welcome, intro.quiz)
TELEMETRY_PAGES = {'welcome': 'telemetry_welcome', 'quiz': 'telemetry_quiz'}

# the derived legacy fields (their old caps)
PW_FIELD, PW_DROPPED = 'page_watch', 'page_watch_dropped'
PT_FIELD, PT_DROPPED = 'page_trace', 'page_trace_dropped'
SNAP_MAX = 200_000
LEGACY_TOTAL_MAX = 2_500_000

# the derivations' own caps (the old scripts')
KEY_TIMES_MAX = 400
EVENT_LOG_MAX = 200
HB_E_MAX = 500
TELEPORT_PX_MAX = 50
CH_MAX = 200
DEPS_MAX = 200
INTS_MAX = 300
INJ_MAX = 40


def _cfg(config, name):
    from core import common
    return common.cfg(config, name)


def _read(participant):
    """vars for READING without marking the row dirty (agentmarker._read)."""
    try:
        v = participant._vars
        if v is not None:
            return v
    except Exception:
        pass
    return participant.vars


# ---- where it runs -----------------------------------------------------------

def scope(config):
    """'all' (every page: input_tracer, or the compat keys page_watch /
    page_trace), 'telemetry' (only the welcome and the quiz page: just
    telemetry_behaviour_capture), or '' (off). Missing keys read as off.
    Never raises."""
    try:
        if _cfg(config, 'input_tracer') or _cfg(config, 'page_watch') or _cfg(config, 'page_trace'):
            return 'all'
        if _cfg(config, 'telemetry_behaviour_capture'):
            return 'telemetry'
    except Exception:
        pass
    return ''


def any_active(config):
    return bool(scope(config))


def page_active(config, page_name):
    s = scope(config)
    return s == 'all' or (s == 'telemetry' and page_name in TELEMETRY_PAGES)


def before_socket(config):
    """Does the tracer want the `before` pages' live socket? Only where it
    runs on every page (the lab, AGENT_TEST); the Prolific welcome page
    (telemetry only) keeps no socket: its stream rides the POST, so Enter in
    a text field keeps submitting there."""
    return scope(config) == 'all'


def spec():
    """The stream spec for screenrec's shared store."""
    return dict(field=FIELD, form=FORM_FIELD, dropped=DROPPED_KEY, ev_max=EV_MAX,
                total_max=TOTAL_MAX, post_max=POST_MAX, beacon_max=BEACON_MAX,
                ev_chars=EV_CHARS, active=any_active, after=_after)


def js_vars(player, load):
    """{'INPUTTRACE': {...}} for inputtrace.js on this page, or {}. `load`:
    the screen recorder's id for this render (the same record key in both
    streams). Never raises."""
    try:
        if not load:
            return {}
        config = player.session.config
        part = player.participant
        if not page_active(config, part._current_page_name):
            return {}
        from aidetection import screenrec
        from core import common, livechannel
        if common.is_screened_out(part):
            return {}
        return {'INPUTTRACE': dict(v=VERSION, pi=livechannel.current_index(player), load=load,
                                   pg=screenrec.page_key(part), cap=EV_MAX)}
    except Exception:
        return {}


# ---- transport (the screen recorder's store, this spec) -----------------------

def live(player, data):
    """The 'inputtrace' handler on core/livechannel.py: store, ack."""
    try:
        if not any_active(player.session.config) or not isinstance(data, dict):
            return None
        from aidetection import screenrec
        from core import livechannel
        part = player.participant
        rec, new, stale = screenrec.ingest(part, player, [(data.get('seq'), data.get('ev'))],
                                           data.get('load'), data.get('pi'), data.get('pg'),
                                           'live', livechannel.current_index(player), spec())
        if rec is not None:
            _after(player, part, rec, new, 'live', stale)
        if stale:
            return None
        return {player.id_in_group: dict(type=MSG_TYPE, ack=data.get('seq'))}
    except Exception:
        return None


def store_post(page):
    from aidetection import screenrec
    return screenrec.store_post(page, spec())


def store_beacon(body):
    from aidetection import screenrec
    return screenrec.store_beacon(body, spec())


def _after(player, participant, rec, new, rx, stale):
    """Once new events are stored: refresh the derived legacy fields of this
    load (page_watch / page_trace, while their keys are on)."""
    try:
        refresh_derived(participant, rec)
    except Exception:
        pass
    return []


# ---- the derived legacy fields, written as the stream arrives ----------------

def _find(log, load):
    for key, rec in (log or {}).items():
        if isinstance(rec, dict) and rec.get('load') == load:
            return key, rec
    return None, None


def _screen_record(participant, load):
    from aidetection import screenrec
    return _find(_read(participant).get(screenrec.FIELD) or {}, load)[1]


def _store_derived(participant, field, dropped_key, key, snap):
    """The old store's caps: one snapshot <= SNAP_MAX characters, the field <=
    LEGACY_TOTAL_MAX (past it a page keeps a stub; drops counted)."""
    from core import common
    cur = dict(_read(participant).get(field) or {})
    if json.dumps(snap, separators=(',', ':')) == json.dumps(cur.get(key), separators=(',', ':')):
        return
    if len(json.dumps(snap, separators=(',', ':'))) > SNAP_MAX:
        common.extra_set(participant, dropped_key, int(common.extra_get(participant, dropped_key) or 0) + 1)
        return
    cur[key] = snap
    if len(json.dumps(cur, separators=(',', ':'))) > LEGACY_TOTAL_MAX:
        cur[key] = {'page': key, 'dropped': True, 'dur': snap.get('dur'), 't_epoch': snap.get('t_epoch')}
        common.extra_set(participant, dropped_key, int(common.extra_get(participant, dropped_key) or 0) + 1)
    setattr(participant, field, cur)


def refresh_derived(participant, rec):
    """Rewrite page_watch[key] / page_trace[key] for this input record's load
    from the two streams (only while `page_watch` / `page_trace` is on). The
    key is the old scripts' (the URL's app name: 'Introduction/quiz#7', '@n'
    per load), not input_log's ('intro/quiz#7')."""
    config = participant.session.config
    want_pw, want_pt = bool(_cfg(config, 'page_watch')), bool(_cfg(config, 'page_trace'))
    if not (want_pw or want_pt) or not isinstance(rec, dict) or rec.get('dropped'):
        return
    key, rec = _find(_read(participant).get(FIELD) or {}, rec.get('load'))
    if rec is None:
        return
    srec = _screen_record(participant, rec.get('load'))
    sev = (srec or {}).get('ev') or []
    page = _page_name(key, rec)
    key = url_key(key)
    if want_pt:
        _store_derived(participant, PT_FIELD, PT_DROPPED, key,
                       page_trace_entry(rec.get('ev') or [], sev, page, rec.get('rx'), rec.get('sq')))
    if want_pw:
        _store_derived(participant, PW_FIELD, PW_DROPPED, key,
                       page_watch_entry(rec.get('ev') or [], sev, page, rec.get('rx'), rec.get('sq')))


def on_screen_update(participant, srec):
    """The screen recorder stored new events: the page watch's window half
    for that load changed (screenrec._after calls this)."""
    try:
        if not isinstance(srec, dict) or not _cfg(participant.session.config, 'page_watch'):
            return
        key, rec = _find(_read(participant).get(FIELD) or {}, srec.get('load'))
        if rec is not None:
            refresh_derived(participant, rec)
    except Exception:
        pass


_URL_NAMES = {}


def _url_app(app):
    """An app's name in page URLs (C.NAME_IN_URL: intro -> 'Introduction'),
    which the old scripts read from location.pathname."""
    if app not in _URL_NAMES:
        try:
            import importlib
            _URL_NAMES[app] = str(getattr(importlib.import_module(app).C, 'NAME_IN_URL', app) or app)
        except Exception:
            _URL_NAMES[app] = app
    return _URL_NAMES[app]


def url_key(key):
    """input_log's key 'intro/quiz#7@2' -> the old scripts' 'Introduction/quiz#7@2'."""
    key = str(key or '')
    if '/' not in key:
        return key
    app, rest = key.split('/', 1)
    return f'{_url_app(app)}/{rest}'


def _page_name(key, rec):
    """'App-in-URL/Page#index' (the old snapshots' `page`: the key without '@n')."""
    try:
        if rec.get('app') and rec.get('page') and rec.get('pi') is not None:
            return f"{_url_app(rec['app'])}/{rec['page']}#{int(rec['pi'])}"
    except Exception:
        pass
    return url_key(str(key or '').split('@', 1)[0])


# ---- the telemetry blob at the welcome / quiz POST ----------------------------

_LEGACY_POSTED = {}


def note_legacy_post(page):
    """hooks.page_post: an OLD cached welcome / quiz page posts its blob in
    the hidden input telemetry_welcome / telemetry_quiz (no longer a form
    field). Kept for telemetry_for_page, one release."""
    try:
        post = getattr(page, '_form_data', None)
        name = TELEMETRY_PAGES.get(type(page).__name__)
        if post is None or not name:
            return
        raw = post.get(name)
        if isinstance(raw, str) and raw.strip():
            _LEGACY_POSTED[(page.participant.code, int(page._index_in_pages))] = raw[:POST_MAX]
    except Exception:
        pass


def telemetry_for_page(player, page_name):
    """The behaviour-capture blob (telemetry_capture.js's exact JSON) of the
    load of this page that submitted, from the stream; else the blob an old
    cached page posted; else '' (no JavaScript: "not measured", as before).
    Never raises."""
    try:
        from aidetection import screenrec
        from core import livechannel
        part = player.participant
        idx = livechannel.current_index(player)
        legacy = _LEGACY_POSTED.pop((part.code, idx), None)
        rec = screenrec.latest_load(part, idx, FIELD)
        if rec is not None and rec.get('ev'):
            srec = _screen_record(part, rec.get('load'))
            blob = telemetry_blob(rec['ev'], (srec or {}).get('ev') or [], page_name)
            return json.dumps(blob, separators=(',', ':'), ensure_ascii=False)
        return legacy or ''
    except Exception:
        return ''


# ---- derivations (pure: events in, the old recorders' output out) ------------

def _events(ev):
    return [e for e in (ev or []) if isinstance(e, (list, tuple)) and len(e) >= 2]


def _first(ev, kind):
    for e in ev:
        if e[1] == kind:
            return e
    return None


def _last(ev, kind):
    for e in reversed(ev):
        if e[1] == kind:
            return e
    return None


def _counters(ev):
    e = _last(ev, 'N')
    return e[2] if e is not None and len(e) > 2 and isinstance(e[2], dict) else {}


def _upto_exit(ev):
    """The events up to and including the first page exit X (what the old
    capture had written into the form at the submit), and the exit time."""
    for i, e in enumerate(ev):
        if e[1] == 'X':
            return ev[:i + 1], e[0]
    return ev, (ev[-1][0] if ev else 0)


def _key_times(ev):
    return [e[0] for e in ev if e[1] == 'k'][:KEY_TIMES_MAX]


def _jumps(ev, trace_rules):
    """(max_input_jump, field_max_jump) from the E input events. Telemetry:
    every input with a string value, keyed by name or id ('' included). Page
    trace: not the decoy / liveform, not our own inputs, a non-empty key."""
    prev, mx, per = {}, 0, {}
    for e in ev:
        if e[1] != 'E' or len(e) < 7 or e[2] != 'i' or not isinstance(e[4], int) or e[4] < 0:
            continue
        key, fl = e[3], e[6] or 0
        if trace_rules and (fl & 1 or fl & 2 or not key):
            continue
        jump = e[4] - prev.get(key, 0)
        prev[key] = e[4]
        if jump > mx:
            mx = jump
        if jump > per.get(key, 0):
            per[key] = jump
    return mx, per


_LOG_NAMES = {'B': 'WINDOW_BLUR', 'F': 'WINDOW_FOCUS', 'H': 'TAB_HIDDEN', 'V': 'TAB_VISIBLE',
              'PA': 'PASTE', 'CO': 'COPY'}


def _event_log(ev, sev, t_end=None):
    """The old event log: window blur / focus, tab hidden / visible (from the
    screen stream), paste / copy (this one), in time order, cap 200."""
    items = []
    for e in sev:
        if e[1] in ('B', 'F', 'H', 'V') and (t_end is None or e[0] <= t_end):
            items.append((e[0], 0, _LOG_NAMES[e[1]]))
    for e in ev:
        if e[1] in ('PA', 'CO'):
            items.append((e[0], 1, _LOG_NAMES[e[1]]))
    items.sort(key=lambda x: (x[0], x[1]))
    return [{'e': name, 't': t} for t, _, name in items[:EVENT_LOG_MAX]]


def _screen_flags(sev, t_end=None):
    hidden = any(e[1] == 'H' and (t_end is None or e[0] <= t_end) for e in sev)
    blurred = any(e[1] == 'B' and (t_end is None or e[0] <= t_end) for e in sev)
    return hidden, blurred


def telemetry_blob(ev, sev, page):
    """telemetry_capture.js's blob, written at the submit, from the streams of
    one page load. Key order as the old JSON."""
    ev = _events(ev)
    sev = _events(sev)
    cut, t_end = _upto_exit(ev)
    n = _counters(cut)
    load = _first(cut, 'L')
    hidden, blurred = _screen_flags(sev, t_end)
    mx, per = _jumps(cut, trace_rules=False)
    return {
        'page': page,
        't_start_epoch_ms': (load[2] or {}).get('t0') if load and len(load) > 2 else None,
        'mouse_move_count': int(n.get('mm') or 0),
        'click_count': int(n.get('cl') or 0),
        'scroll_event_count': int(n.get('sc') or 0),
        'keydown_count': int(n.get('kd') or 0),
        'paste_detected': any(e[1] == 'PA' for e in cut),
        'copy_detected': any(e[1] == 'CO' for e in cut),
        'tab_hidden': hidden,
        'window_blurred': blurred,
        'key_times': _key_times(cut),
        'max_input_jump': mx,
        'field_max_jump': per,
        'event_log': _event_log(cut, sev, t_end),
        'time_on_page_ms': t_end,
    }


def _fields(ev):
    """The page trace's per-field counts from the k (tkey) and E events."""
    out = {}

    def rec(key):
        if key not in out:
            out[key] = {'keydowns': 0, 'inputs': 0, 'changes': 0, 'set_without_keydown': 0,
                        'pointer_before_change': 0, 'no_pointer_before_change': 0}
        return out[key]
    for e in ev:
        if e[1] == 'k' and len(e) > 4 and e[4]:
            rec(e[4])['keydowns'] += 1
        elif e[1] == 'E' and len(e) >= 7:
            ic, key, kc, fl = e[2], e[3], e[5], e[6] or 0
            if not kc or fl & 1 or fl & 2 or not key:
                continue
            f = rec(key)
            if ic == 'i':
                f['inputs'] += 1
            else:
                f['changes'] += 1
            if kc == 't':
                if ic == 'i' and fl & 4:
                    f['set_without_keydown'] += 1
            elif ic == 'c' or fl & 16:
                if fl & 8:
                    f['pointer_before_change'] += 1
                else:
                    f['no_pointer_before_change'] += 1
    return out


def _meta(ev, page, rx, sq):
    load = _first(ev, 'L')
    t0 = (load[2] or {}).get('t0') if load and len(load) > 2 and isinstance(load[2], dict) else None
    dur = max((e[0] for e in ev), default=0)
    via = rx[-1] if isinstance(rx, list) and rx else ''
    return t0, dur, len(sq or []), via


def page_trace_entry(ev, sev, page, rx=None, sq=None):
    """pagetrace.js's snapshot of one page load (its latest state)."""
    ev, sev = _events(ev), _events(sev)
    n = _counters(ev)
    t0, dur, seq, via = _meta(ev, page, rx, sq)
    hidden, blurred = _screen_flags(sev)
    mx, per = _jumps(ev, trace_rules=True)
    es = _last(ev, 'ES')
    es = list(es[2:7]) if es is not None and len(es) >= 7 else [[], [], [], [], 0]
    return {
        'v': 1, 'page': page, 't_epoch': t0, 'dur': dur, 'seq': seq, 'via': via,
        'mouse_move_count': int(n.get('mm') or 0), 'click_count': int(n.get('cl') or 0),
        'scroll_event_count': int(n.get('sc') or 0), 'keydown_count': int(n.get('kd') or 0),
        'paste_detected': any(e[1] == 'PA' for e in ev),
        'copy_detected': any(e[1] == 'CO' for e in ev),
        'tab_hidden': hidden, 'window_blurred': blurred,
        'key_times': _key_times(ev), 'max_input_jump': mx, 'field_max_jump': per,
        'event_log': _event_log(ev, sev),
        'fields': _fields(ev),
        'zero_keydown_values': es[0], 'value_without_event': es[1],
        'prefilled_unchanged': es[2], 'carried_unchanged': es[3], 'reshown': bool(es[4]),
        'time_on_page_ms': dur, 'rx': via,
    }


_EDGE = {'t': 'top', 'l': 'left', 'r': 'right', 'b': 'bottom'}
_WIN_KEYS = ('iw', 'ih', 'ow', 'oh', 'sx', 'sy', 'sw', 'sh', 'al', 'at', 'dpr')


def _win(sev):
    load = _first(sev, 'L')
    init = None
    if load and len(load) > 2 and isinstance(load[2], dict):
        init = {k: load[2].get(k) for k in _WIN_KEYS}
    cur = dict(init or {})
    ch, moved, over = [], 0, 0
    for e in sev:
        if e[1] in ('R', 'S') and len(e) >= 8:
            cur.update(zip(_WIN_KEYS[:6], e[2:8]))
            if e[1] == 'S' and len(e) >= 13:
                cur.update(zip(_WIN_KEYS[6:], e[8:13]))
                moved += 1
            if len(ch) < CH_MAX:
                ch.append({**{k: cur.get(k) for k in _WIN_KEYS}, 't': e[0]})
            else:
                over += 1
    return {'init': init, 'ch': ch, 'moved_screen': moved, 'overflow': over}


def _focus(sev, ev):
    """The page watch's departures from the screen stream: every blur /
    hidden tab with its kind; a departure that starts at the page exit
    (within 1.5 s of a submit mark, or the pagehide) is marked x: 1."""
    marks = [(e[0], 0, e) for e in sev if e[1] in ('B', 'F', 'H', 'V', 'X')]
    marks += [(e[0], 1, e) for e in ev if e[1] == 'SB']
    marks.sort(key=lambda m: (m[0], m[1]))
    load = _first(sev, 'L')
    info = load[2] if load and len(load) > 2 and isinstance(load[2], dict) else {}
    hidden = info.get('vis') is False
    deps, over = [], 0
    st = {'dep': None, 'exit': None, 'unloading': False, 'over': 0}

    def start(t, k):
        if st['dep'] is not None:
            if k == 'hidden':
                st['dep']['k'] = 'hidden'
            return
        d = {'s': t, 'e': None, 'k': k}
        if st['unloading'] or (st['exit'] is not None and t - st['exit'] <= 1500):
            d['x'] = 1
        st['dep'] = d
        if len(deps) < DEPS_MAX:
            deps.append(d)
        else:
            st['over'] += 1

    def end(t):
        if st['dep'] is not None:
            st['dep']['e'] = t
            st['dep'].pop('x', None)
            st['dep'] = None
    if info.get('foc') is False:
        start(0, 'hidden' if hidden else 'blur_only')
    for t, _, e in marks:
        k = e[1]
        if k == 'B':
            start(t, 'hidden' if hidden else 'blur_only')
        elif k == 'H':
            hidden = True
            start(t, 'hidden')
        elif k == 'V':
            hidden = False
            if len(e) > 2 and e[2] == 1:
                end(t)
        elif k == 'F':
            end(t)
        elif k == 'SB':
            st['exit'] = t
        elif k == 'X':
            via = e[2] if len(e) > 2 else ''
            if via in ('submit', 'script'):
                st['exit'] = t
            elif via == 'pagehide':
                st['unloading'] = True
                d = st['dep']
                if d is not None and d['e'] is None and t - d['s'] <= 1500:
                    d['x'] = 1
    return {'deps': deps, 'overflow': st['over']}


def _pres(sev, n):
    load = _first(sev, 'L')
    info = load[2] if load and len(load) > 2 and isinstance(load[2], dict) else {}
    ints, cur, over = [], None, 0
    for e in sev:
        if e[1] == 'I':
            if len(ints) < INTS_MAX:
                cur = [e[0], None]
                ints.append(cur)
            else:
                cur = None
                over += 1
        elif e[1] == 'O':
            if cur is not None:
                cur[1] = e[0]
                edge = _EDGE.get(e[2]) if len(e) > 2 else None
                if edge:
                    cur.append(edge)
            cur = None
    return {'hover_at_load': info.get('hov'), 'ints': ints, 'moves_on': int(n.get('mo') or 0),
            'moves_unentered': int(n.get('mu') or 0), 'moves_untrusted': int(n.get('mt') or 0),
            'origin_enters': int(n.get('oe') or 0), 'overflow': over}


def _path(ev, n):
    p, last = [], None
    for e in ev:
        if e[1] == 'P' and len(e) >= 4:
            if last is None:
                p.append([e[0], e[2], e[3]])
            else:
                p.append([e[0] - last[0], e[2] - last[1], e[3] - last[2]])
            last = (e[0], e[2], e[3])
    return {'p': p, 'n_moves': int(n.get('mm') or 0), 'overflow': int(n.get('po') or 0)}


def _clk(ev, n):
    out, open_down = [], None
    kinds = {'CD': 'd', 'CU': 'u', 'CC': 'c'}
    for e in ev:
        if e[1] not in kinds or len(e) < 3 or not isinstance(e[2], dict):
            continue
        r = {'t': e[0], 'k': kinds[e[1]], **{k: v for k, v in e[2].items() if k != 'h'}}
        if e[1] == 'CD':
            open_down = r
        elif e[1] == 'CU' and 'h' in e[2]:
            r['h'] = e[2]['h']
            if open_down is not None:
                open_down['h'] = e[2]['h']
            open_down = None
        out.append(r)
    clk = {'e': out, 'overflow': int(n.get('ko') or 0)}
    if n.get('ci'):
        clk['ignored'] = int(n['ci'])
    return clk


def _hb(ev, n):
    hb_kinds = ('k', 'i', 'c', 'v', 'f', 's', 'w')
    e_list = []
    for e in ev:
        if e[1] in hb_kinds and len(e_list) < HB_E_MAX:
            e_list.append(list(e[:4]) if e[1] in ('k', 'f', 's', 'w') else list(e[:6]))
    fi, fa, ff = _first(ev, 'FI'), _first(ev, 'FA'), _first(ev, 'FF')
    sub = _last(ev, 'SB')
    if sub is not None and len(sub) > 2 and isinstance(sub[2], dict):
        sub = {**sub[2], 'm': sub[0]}
    else:
        sub = None
    hn = n.get('hn') or {}
    return {
        'e': e_list, 'overflow': max(0, int(n.get('hp') or 0) - HB_E_MAX),
        'n': {k: int(hn.get(k) or 0) for k in ('k', 'i', 'c', 'v', 's', 'w', 'f', 'vnp')},
        'fi': [fi[0], fi[2]] if fi is not None and len(fi) > 2 else None,
        'fi_any': [fa[0], fa[2], fa[3]] if fa is not None and len(fa) > 3 else None,
        'ff': [ff[0], ff[2]] if ff is not None and len(ff) > 2 else None,
        'lv': n.get('lv'), 'la': n.get('la'),
        'idle': [[e[2], e[0]] for e in ev if e[1] == 'G' and len(e) > 2],
        'idle_overflow': int(n.get('io') or 0), 'mx': n.get('mx') or 0,
        'sub': sub, 'nsub': sum(1 for e in ev if e[1] == 'SB'),
    }


def _der(ev, n):
    return {'teleports': int(n.get('tp') or 0),
            'teleport_px': [e[2] for e in ev if e[1] == 'TP' and len(e) > 2][:TELEPORT_PX_MAX],
            'teleport_reentry': 0, 'reentry_jumps': int(n.get('rj') or 0),
            'alternations': int(n.get('al') or 0), 'click_no_approach': int(n.get('na') or 0)}


def _inj(sev):
    out, shadow = [], 0
    for e in sev:
        if e[1] != 'J' or len(e) < 3 or not isinstance(e[2], dict):
            continue
        j = e[2]
        r = {'t': e[0], 'how': j.get('how'), 'tag': j.get('tag'), 'id': j.get('id', ''),
             'cls': j.get('cls', ''), 'txt': j.get('txt', ''), 'x': j.get('x'), 'y': j.get('y'),
             'w': j.get('w'), 'h': j.get('h'), 'shadow': bool(j.get('sh')), 'attrs': list(j.get('at') or [])}
        if j.get('tag') in ('link', 'script'):
            script = j.get('tag') == 'script'
            r['href'] = '' if script else j.get('href', '')
            r['src'] = j.get('href', '') if script else ''
            r['rel'] = j.get('rel', '')
        if j.get('par'):
            r['par'] = j['par']
        if j.get('sh'):
            shadow += 1
        if len(out) < INJ_MAX:
            out.append(r)
    return {'n': out, 'overflow': 0, 'shadow': shadow}


def page_watch_entry(ev, sev, page, rx=None, sq=None):
    """pagewatch.js's snapshot of one page load: the input half (hb, path,
    clk, der, the pointer counts) from this stream, the window half (win,
    focus, pres intervals, inj) from the screen recorder's."""
    ev, sev = _events(ev), _events(sev)
    n = _counters(ev)
    t0, dur, seq, via = _meta(ev, page, rx, sq)
    return {'v': 5, 'page': page, 't_epoch': t0, 'dur': dur, 'seq': seq, 'via': via,
            'hb': _hb(ev, n), 'win': _win(sev), 'focus': _focus(sev, ev), 'pres': _pres(sev, n),
            'path': _path(ev, n), 'clk': _clk(ev, n), 'der': _der(ev, n), 'inj': _inj(sev),
            'rx': via}


# ---- routes -------------------------------------------------------------------

def _build_routes():
    from starlette.responses import Response
    from starlette.routing import Route

    async def beacon_endpoint(request):
        try:
            store_beacon(await request.body())
        except Exception:
            pass
        return Response(status_code=204)

    async def legacy_pw(request):
        try:
            legacy_store_beacon(await request.body(), 'snap', PW_FIELD, PW_DROPPED, 'page_watch')
        except Exception:
            pass
        return Response(status_code=204)

    async def legacy_pt(request):
        try:
            legacy_store_beacon(await request.body(), 'trace', PT_FIELD, PT_DROPPED, 'page_trace')
        except Exception:
            pass
        return Response(status_code=204)

    return [Route(BEACON_PATH, beacon_endpoint, name=BEACON_ROUTE_NAME, methods=['POST']),
            Route('/pagewatch_beacon', legacy_pw, name='AIDetectionPageWatchBeacon', methods=['POST']),
            Route('/pagetrace_beacon', legacy_pt, name='AIDetectionPageTraceBeacon', methods=['POST'])]


def install_beacon_route_or_note():
    """POST /inputtrace_beacon (and, one release, the two old beacon routes)
    through core/otree_routes.py. Never raises: without it the live and form
    channels still work."""
    try:
        from core import otree_routes
        return otree_routes.install((BEACON_ROUTE_NAME, 'AIDetectionPageWatchBeacon',
                                     'AIDetectionPageTraceBeacon'),
                                    _build_routes, 'aidetection.inputtrace')
    except Exception as exc:                                   # noqa: BLE001
        print(f'[aidetection] {BEACON_PATH} NOT INSTALLED ({type(exc).__name__}: {exc}); '
              f'the live and form channels still work.', flush=True)
        return 'failed'


# ---- LEGACY: pages still open on the old scripts (one release) ---------------
# The old page watch / page trace sent whole snapshots ('pagewatch' / 'pagetrace'
# live messages, the hidden inputs pagewatch_final / pagetrace_final, the
# /pagewatch_beacon / /pagetrace_beacon routes). Stored as they were: the
# latest snapshot per page load by (dur, seq), keyed 'app/Page#index' ('@n'
# per load by t_epoch). Delete with the next release.

LEGACY_MAX_LOADS = 10


def _legacy_order(snap):
    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    return (num(snap.get('dur')), num(snap.get('seq')))


def _legacy_key(cur, base, t_epoch):
    for i in range(1, LEGACY_MAX_LOADS + 1):
        key = base if i == 1 else f'{base}@{i}'
        old = cur.get(key)
        if not isinstance(old, dict):
            return key
        if t_epoch is None or old.get('t_epoch') in (None, t_epoch):
            return key
    return f'{base}@{LEGACY_MAX_LOADS}'


def legacy_store_snapshot(participant, snap, rx, field, dropped_key):
    try:
        from core import common
        if not isinstance(snap, dict) or not isinstance(snap.get('page', ''), str):
            return False
        snap = dict(snap)
        snap['rx'] = str(rx)[:8]
        if len(json.dumps(snap, separators=(',', ':'))) > SNAP_MAX:
            common.extra_set(participant, dropped_key, int(common.extra_get(participant, dropped_key) or 0) + 1)
            return False
        cur = dict(participant.vars.get(field) or {})
        key = _legacy_key(cur, str(snap.get('page') or 'unknown')[:80], snap.get('t_epoch'))
        old = cur.get(key)
        if (isinstance(old, dict) and not old.get('dropped') and old.get('t_epoch') == snap.get('t_epoch')
                and _legacy_order(old) > _legacy_order(snap)):
            return False
        cur[key] = snap
        if len(json.dumps(cur, separators=(',', ':'))) > LEGACY_TOTAL_MAX:
            cur[key] = {'page': key, 'dropped': True, 'dur': snap.get('dur'), 't_epoch': snap.get('t_epoch')}
            common.extra_set(participant, dropped_key, int(common.extra_get(participant, dropped_key) or 0) + 1)
        setattr(participant, field, cur)
        return True
    except Exception:
        return False


def _legacy_on(config, key):
    try:
        return bool(_cfg(config, key))
    except Exception:
        return False


def legacy_live_pagewatch(player, data):
    try:
        if _legacy_on(player.session.config, 'page_watch'):
            legacy_store_snapshot(player.participant, data.get('snap'), 'live', PW_FIELD, PW_DROPPED)
    except Exception:
        pass
    return None


def legacy_live_pagetrace(player, data):
    try:
        if _legacy_on(player.session.config, 'page_trace'):
            legacy_store_snapshot(player.participant, data.get('trace'), 'live', PT_FIELD, PT_DROPPED)
    except Exception:
        pass
    return None


def legacy_store_post(page):
    """The old hidden inputs pagewatch_final / pagetrace_final, and the old
    telemetry hidden inputs (note_legacy_post). Only a snapshot of THIS page."""
    note_legacy_post(page)
    post = getattr(page, '_form_data', None)
    if post is None:
        return
    for form_field, field, dropped, key in (('pagewatch_final', PW_FIELD, PW_DROPPED, 'page_watch'),
                                            ('pagetrace_final', PT_FIELD, PT_DROPPED, 'page_trace')):
        try:
            vals = post.getlist(form_field) if hasattr(post, 'getlist') else [post.get(form_field)]
            raw = max((v for v in vals if isinstance(v, str) and v), key=len, default='')
            if not raw or len(raw) > SNAP_MAX or not _legacy_on(page.session.config, key):
                continue
            snap = json.loads(raw)
            if isinstance(snap, dict) and str(snap.get('page') or '').endswith(f'#{int(page._index_in_pages)}'):
                legacy_store_snapshot(page.participant, snap, 'form', field, dropped)
        except Exception:
            continue


def legacy_store_beacon(body, snap_key, field, dropped_key, switch):
    try:
        if isinstance(body, (bytes, bytearray)):
            if len(body) > 256_000:
                return False
            body = body.decode('utf-8', 'replace')
        if not isinstance(body, str) or len(body) > 256_000:
            return False
        data = json.loads(body)
        if not isinstance(data, dict):
            return False
        pc, snap = data.get('pc'), data.get(snap_key)
        if not isinstance(pc, str) or not pc or len(pc) > 40 or not isinstance(snap, dict):
            return False
        try:
            idx = int(str(snap.get('page') or '').rsplit('#', 1)[1])
        except (IndexError, ValueError):
            return False
        from otree.models import Participant
        part = Participant.objects_get(code=pc)
        if not _legacy_on(part.session.config, switch) or idx > int(part._index_in_pages or 0):
            return False
        return legacy_store_snapshot(part, snap, 'beacon', field, dropped_key)
    except Exception:
        try:
            from otree.database import db
            db.rollback()
        except Exception:
            pass
        return False


def _register():
    from core import livechannel
    livechannel.register(MSG_TYPE, live)
    livechannel.register('pagewatch', legacy_live_pagewatch)
    livechannel.register('pagetrace', legacy_live_pagetrace)


_register()
