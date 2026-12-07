"""THE INPUT TRACER, server half (AI detection iteration 4, 2026-12-07; the
screen recorder spec `_ai/screen_recorder_spec.md`, "iteration B"; iteration
4b the same day: every page on both profiles, the summary columns, the old
columns built at export, the one-release compatibility removed).

ONE recorder for what the participant (or an agent) does INSIDE the page: the
pointer path, clicks, keystroke times, value changes, paste / copy, hand-back
timing. Browser half: `_static/aidetection/inputtrace.js`. It replaced three
recorders, and their outputs are now DERIVED here from its one stream (pure
functions below; scripts/tests/inputtrace_legacy_equivalence_test.py holds
them equal to what the old scripts wrote):

  page watch (pagewatch.js / pagewatch.py)      the `page_watch` export column
      its input half (path, clk, der, hb) from this stream; its window half
      (win, focus, pres, inj) from the screen recorder's (screenrec.py)
  page trace (pagetrace.js / pagetrace.py)      the `page_trace` export column
  behaviour capture (telemetry_capture.js)      before.Player.telemetry_welcome,
      intro.Player.telemetry_quiz and their participant copies (the bot_*
      columns of scripts/format_session_data.py read these, unchanged)

`page_watch` / `page_trace` are BUILT AT EXPORT (Julian, 7 Dec), never stored
during the study: `install_export_derivation` wraps oTree's
otree.export.get_rows_for_wide_csv, the one row source of /ExportWide,
/api/export_wide (scripts/export_data.py, then format_session_data.py) and
Download data (core/data_download.py). A participant row that already holds a
stored copy (a session run on iteration 4) keeps it; otherwise the column is
built from input_log + screen_log while the session's `page_watch` /
`page_trace` key is on. telemetry_welcome / telemetry_quiz stay written at the
page's POST (Player columns, read by the bot_* derivation).

RECORD-ONLY: nothing here decides or shows anything, online or in the lab;
recording never depends on arming. Never key identities, typed values or
clipboard contents.

WHERE IT RUNS (`scope`): every page while `input_tracer` (on in BOTH
recruitment profiles since 2026-12-07, Julian: "input is tracked from start to
finish"), or one of the old keys `page_watch` / `page_trace`, is on (they are
COMPAT ALIASES: each also asks for its export column); only the welcome and
the quiz page while just `telemetry_behaviour_capture` is on (a session frozen
before `input_tracer`: its old footprint, never widened after the fact). Off
everywhere else. A config that runs the tracer runs the screen recorder too
(screenrec.runs_on), since the window half of the derived fields lives there;
both use the same page-load id and clock origin. The `before` pages open a
live socket for it only under the old keys (`before_socket`: the lab); on
Prolific its stream rides the page's POST and the beacon, so Enter in a field
keeps submitting.

THE SUMMARY COLUMNS (`INPUT_COLUMNS`, refreshed on every stored batch, like
the screen recorder's screen_*): input_paste_count, input_copy_count,
input_value_no_pointer, input_value_no_event, input_teleports,
input_reentry_jumps, input_click_no_approach, input_untrusted,
input_fast_keys, and input_suspect ('' | 'suspect', a DRAFT rule for the
owner: `input_columns`). Readings, never verdicts: nothing reads them live.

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
ev}}, the input_* summary columns, and telemetry_welcome / telemetry_quiz at
those pages' POST. Nothing else: page_watch / page_trace are built at export.

NO COMPATIBILITY LAYER (removed 2026-12-07, iteration 4b): the old live types
'pagewatch' / 'pagetrace', the routes /pagewatch_beacon / /pagetrace_beacon
and the posted hidden inputs pagewatch_final / pagetrace_final /
telemetry_welcome / telemetry_quiz are no longer read. Only the CONFIG keys
stay (aliases above), because frozen session configs and the prelaunch checks
read them.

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

# the export columns built from the stream (their old store's caps; the old
# drop counters page_watch_dropped / page_trace_dropped are no longer written)
PW_FIELD = 'page_watch'
PT_FIELD = 'page_trace'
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
    telemetry_behaviour_capture, i.e. a session frozen before input_tracer,
    whose footprint is never widened after the fact), or '' (off). Missing
    keys read as off. Never raises."""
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
    """Does the tracer want the `before` pages' live socket? Only under the
    old keys page_watch / page_trace (the lab and AGENT_TEST, through
    RECORD_ALL: their recorders always reported over it, and the lab accepts
    that Enter in a text input no longer submits). `input_tracer` alone (the
    Prolific profile since 2026-12-07) runs on the `before` pages WITHOUT a
    socket: the stream rides the page's POST and the beacon, so the Prolific
    `before` pages keep submitting on Enter, as they always did. The tracer
    needs no live reply (record-only), so the socket only shortens how long a
    batch waits. Never raises."""
    try:
        return bool(_cfg(config, 'page_watch') or _cfg(config, 'page_trace'))
    except Exception:
        return False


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
    """Once new events are stored: refresh the input_* summary columns
    (page_watch / page_trace are no longer stored: built at export)."""
    try:
        refresh_input_columns(participant)
    except Exception:
        pass
    return []


# ---- page_watch / page_trace, built at export --------------------------------

def _find(log, load):
    for key, rec in (log or {}).items():
        if isinstance(rec, dict) and rec.get('load') == load:
            return key, rec
    return None, None


def _screen_record(participant, load):
    from aidetection import screenrec
    return _find(_read(participant).get(screenrec.FIELD) or {}, load)[1]


EXPORT_FIELDS = (PW_FIELD, PT_FIELD)


def build_export_field(field, input_log, screen_log):
    """page_watch or page_trace of one participant, built from their two
    streams (pure). The same entry per page load that iteration 4 wrote into
    participant.vars as the batches arrived (refresh_derived, gone): key = the
    old scripts' (the app's name in the URL, 'Introduction/quiz#7', '@n' per
    load), one entry per input record not dropped, the window half from the
    screen record of the same load; the old store's caps (an entry over
    SNAP_MAX left out, past LEGACY_TOTAL_MAX a stub). None when there is no
    input record (the column stays blank, as before)."""
    make = page_watch_entry if field == PW_FIELD else page_trace_entry
    out = {}
    for key, rec in (input_log or {}).items():
        if not isinstance(rec, dict) or rec.get('dropped'):
            continue
        srec = _find(screen_log or {}, rec.get('load'))[1]
        snap = make(rec.get('ev') or [], (srec or {}).get('ev') or [], _page_name(key, rec),
                    rec.get('rx'), rec.get('sq'))
        if len(json.dumps(snap, separators=(',', ':'))) > SNAP_MAX:
            continue
        k = url_key(key)
        out[k] = snap
        if len(json.dumps(out, separators=(',', ':'))) > LEGACY_TOTAL_MAX:
            out[k] = {'page': k, 'dropped': True, 'dur': snap.get('dur'), 't_epoch': snap.get('t_epoch')}
    return out or None


def export_value(field, stored, input_log, screen_log, config):
    """What the export shows in participant.<field> (page_watch /
    page_trace): the STORED copy when the row has one (a session run on
    iteration 4, which wrote them during the study), else built from the
    streams while the session's key is on, else None (blank)."""
    if isinstance(stored, dict) and stored:
        return stored
    if not _cfg(config, field):
        return stored if stored not in ('', None) else None
    if not isinstance(input_log, dict) or not input_log:
        return None
    return build_export_field(field, input_log, screen_log if isinstance(screen_log, dict) else {})


def add_export_fields(rows):
    """Fill participant.page_watch / participant.page_trace in oTree's wide
    rows (header + one row per participant, already sanitised: None is '').
    Rows are changed in place and returned. Any failure leaves the rows as
    oTree made them (the export must never break)."""
    try:
        if not rows or len(rows) < 2 or not rows[0]:
            return rows
        head = {name: i for i, name in enumerate(rows[0])}
        want = [(f, head[f'participant.{f}']) for f in EXPORT_FIELDS if f'participant.{f}' in head]
        i_in, i_sc = head.get(f'participant.{FIELD}'), head.get('participant.screen_log')
        i_code = head.get('session.code')
        if not want or i_in is None or i_code is None:
            return rows
        # the session's switches: from the row's own session.config.* columns
        # (no extra query: Download data counts its SQL), else the Session row
        i_cfg = {f: head.get(f'session.config.{f}') for f in EXPORT_FIELDS}
        configs = {}
        for row in rows[1:]:
            try:
                code = row[i_code]
                if all(i is not None for i in i_cfg.values()):
                    cfg = {f: row[i] for f, i in i_cfg.items()}
                else:
                    if code not in configs:
                        from otree.models import Session
                        configs[code] = dict(Session.objects_get(code=code).config or {})
                    cfg = configs[code]
                for field, idx in want:
                    val = export_value(field, row[idx], row[i_in],
                                       row[i_sc] if i_sc is not None else None, cfg)
                    row[idx] = '' if val is None else val
            except Exception:
                continue
        return rows
    except Exception:
        return rows


def install_export_derivation():
    """Wrap otree.export.get_rows_for_wide_csv ONCE, so every wide export
    (/ExportWide, /api/export_wide, Download data, which reads the same
    function) carries page_watch / page_trace built from the streams. Never
    raises; returns 'installed', 'already' or 'failed'."""
    try:
        from otree import export
        orig = export.get_rows_for_wide_csv
        if getattr(orig, '_aidetection_export', False):
            return 'already'

        def get_rows_for_wide_csv(session_code):
            return add_export_fields(orig(session_code))
        get_rows_for_wide_csv._aidetection_export = True
        get_rows_for_wide_csv.__wrapped__ = orig
        get_rows_for_wide_csv.__doc__ = orig.__doc__
        export.get_rows_for_wide_csv = get_rows_for_wide_csv
        return 'installed'
    except Exception as exc:                                   # noqa: BLE001
        print(f'[aidetection] page_watch / page_trace export derivation NOT INSTALLED '
              f'({type(exc).__name__}: {exc}); input_log / screen_log still export.', flush=True)
        return 'failed'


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

def telemetry_for_page(player, page_name):
    """The behaviour-capture blob (telemetry_capture.js's exact JSON) of the
    load of this page that submitted, from the stream; else '' (no
    JavaScript, or no event arrived: "not measured", as before). A blob the
    browser POSTs under the old hidden-input name is never read (the
    one-release compatibility ended 2026-12-07). Never raises."""
    try:
        from aidetection import screenrec
        from core import livechannel
        part = player.participant
        idx = livechannel.current_index(player)
        rec = screenrec.latest_load(part, idx, FIELD)
        if rec is not None and rec.get('ev'):
            srec = _screen_record(part, rec.get('load'))
            blob = telemetry_blob(rec['ev'], (srec or {}).get('ev') or [], page_name)
            return json.dumps(blob, separators=(',', ':'), ensure_ascii=False)
        return ''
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


# ---- the input_* summary columns (record-only readings, like screen_*) ------

INPUT_COLUMNS = ('input_paste_count', 'input_copy_count', 'input_value_no_pointer',
                 'input_value_no_event', 'input_teleports', 'input_reentry_jumps',
                 'input_click_no_approach', 'input_untrusted', 'input_fast_keys', 'input_suspect')

NEAR_MS = 300          # a value change with no pointer AND no key this close: no hand on it
KEY_RELAY_MS = 100     # an untrusted click this soon after a trusted key: the template's
                       # own keyboard shortcut (global.js Enter, instructions.js arrows)
FAST_KEY_MS = 15       # two trusted keydowns closer than this: faster than a typist's rollover
# THE DRAFT SUSPECT RULE (for the owner; record-only): one page load shows at
# least SUSPECT_MIN_SIGNS of these distinct signs
SIGN_UNTRUSTED = 1     # an untrusted click (not relayed from a key) or submit
SIGN_NO_EVENT = 1      # a value set with no input / change event at all (script)
SIGN_NO_POINTER = 3    # value changes (input / change events) with no pointer or key near
SIGN_JUMPS = 2         # teleports + clicks without approach
SIGN_FAST_KEYS = 10    # trusted keydown gaps under FAST_KEY_MS
SUSPECT_MIN_SIGNS = 2


def _load_input_summary(ev):
    """The summary of ONE page load's stream (pure)."""
    ev = _events(ev)
    n = _counters(ev)
    hn = n.get('hn') if isinstance(n.get('hn'), dict) else {}
    keys = [e[0] for e in ev if e[1] == 'k' and len(e) > 3 and e[3]]
    no_ptr = 0
    for e in ev:
        if e[1] in ('i', 'c') and len(e) >= 6:
            pm, kd = e[4], e[5]
            if (pm is None or pm > NEAR_MS) and (kd is None or kd > NEAR_MS):
                no_ptr += 1
    untrusted = 0
    for e in ev:
        if len(e) < 3 or not isinstance(e[2], dict):
            continue
        if e[1] == 'CC' and e[2].get('tr') is False:
            if not any(0 <= e[0] - k <= KEY_RELAY_MS for k in keys):
                untrusted += 1
        elif e[1] == 'SB' and e[2].get('tr') == 0:      # 0 untrusted; None = unknown, not counted
            untrusted += 1
    ks = sorted(keys)
    fast = sum(1 for a, b in zip(ks, ks[1:]) if b - a < FAST_KEY_MS)
    return dict(paste=sum(1 for e in ev if e[1] == 'PA'), copy=sum(1 for e in ev if e[1] == 'CO'),
                no_pointer=no_ptr, no_event=int(hn.get('v') or 0), teleports=int(n.get('tp') or 0),
                reentry=int(n.get('rj') or 0), no_approach=int(n.get('na') or 0),
                untrusted=untrusted, fast=fast)


def _signs(s):
    return sum((s['untrusted'] >= SIGN_UNTRUSTED, s['no_event'] >= SIGN_NO_EVENT,
                s['no_pointer'] >= SIGN_NO_POINTER,
                s['teleports'] + s['no_approach'] >= SIGN_JUMPS,
                s['fast'] >= SIGN_FAST_KEYS))


def input_columns(log):
    """The record-only summary columns from a whole input_log (pure), summed
    over every page load:
      input_paste_count        paste events (never the contents)
      input_copy_count         copy events
      input_value_no_pointer   value changes reported by an input / change
                               event with no pointer and no key within
                               NEAR_MS before (autofill, a password manager,
                               a script that fires events, an agent's fill)
      input_value_no_event     values that changed with NO event at all,
                               found by the tracer's poll (set by a script)
      input_teleports          pointer jumps > 300 px with no path between
                               (on a move, or at a press)
      input_reentry_jumps      the same jump right after the pointer left the
                               page or the window lost focus (usually human)
      input_click_no_approach  presses with no approach path (at most one
                               move in the 300 ms before, that move > 100 px)
      input_untrusted          untrusted clicks (isTrusted false; one within
                               KEY_RELAY_MS after a trusted key is the
                               template's own keyboard shortcut and is left
                               out) and untrusted submits
      input_fast_keys          trusted keydowns closer than FAST_KEY_MS to the
                               one before
      input_suspect            'suspect' when ONE page load shows at least
                               SUSPECT_MIN_SIGNS of: an untrusted click or
                               submit; a value set with no event; >= 3 value
                               changes with no pointer or key near; >= 2
                               teleports + clicks without approach; >= 10 fast
                               keydown gaps. Else ''. A DRAFT rule for the
                               owner (no human base rate yet): a reading,
                               never a verdict; nothing reads it live.
    A load whose record was dropped by the caps counts nothing."""
    tot = dict(paste=0, copy=0, no_pointer=0, no_event=0, teleports=0, reentry=0,
               no_approach=0, untrusted=0, fast=0)
    suspect = False
    for rec in (log or {}).values():
        if not isinstance(rec, dict) or rec.get('dropped'):
            continue
        s = _load_input_summary(rec.get('ev') or [])
        for k in tot:
            tot[k] += s[k]
        if _signs(s) >= SUSPECT_MIN_SIGNS:
            suspect = True
    return dict(input_paste_count=tot['paste'], input_copy_count=tot['copy'],
                input_value_no_pointer=tot['no_pointer'], input_value_no_event=tot['no_event'],
                input_teleports=tot['teleports'], input_reentry_jumps=tot['reentry'],
                input_click_no_approach=tot['no_approach'], input_untrusted=tot['untrusted'],
                input_fast_keys=tot['fast'], input_suspect='suspect' if suspect else '')


def refresh_input_columns(participant):
    """Recompute the summary columns from input_log; writes only changed
    values (screenrec.refresh_reader_columns' pattern)."""
    v = _read(participant)
    for name, value in input_columns(v.get(FIELD) or {}).items():
        if v.get(name) != value:
            setattr(participant, name, value)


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

    return [Route(BEACON_PATH, beacon_endpoint, name=BEACON_ROUTE_NAME, methods=['POST'])]


def install_beacon_route_or_note():
    """POST /inputtrace_beacon through core/otree_routes.py. Never raises:
    without it the live and form channels still work."""
    try:
        from core import otree_routes
        return otree_routes.install((BEACON_ROUTE_NAME,), _build_routes, 'aidetection.inputtrace')
    except Exception as exc:                                   # noqa: BLE001
        print(f'[aidetection] {BEACON_PATH} NOT INSTALLED ({type(exc).__name__}: {exc}); '
              f'the live and form channels still work.', flush=True)
        return 'failed'


def _register():
    from core import livechannel
    livechannel.register(MSG_TYPE, live)
    install_export_derivation()


_register()
