"""THE SCREEN RECORDER, server half (AI detection iteration 3, 2026-12-07;
spec `_ai/screen_recorder_spec.md`, Julian's decisions of 7 Dec).

ONE recorder for what happens to the page as a WINDOW, one compact event
stream, one participant field. Browser half: `_static/aidetection/screenrec.js`.
The triggers that act on the stream (tab, side panel, AI-panel marker) live in
`aidetection/triggers.py`; this module stores, transports and derives.

WHAT IS RECORDED (sections, all on whenever the recorder runs)
--------------------------------------------------------------
  focus     window blur / focus, tab hidden / visible, a departure that
            crossed the tab threshold (`D`), the page exit (`X`)
  pointer   the pointer leaving the page, with the exit edge, and coming back
            (no path, no clicks: those are the input tracer's, inputtrace.py)
  viewport  window / screen / viewport at load and every change
  ai        the four agent markers (agentmarker.py) and injected foreign nodes
Never: key identities, field values, clipboard, positions of clicks.

THE STREAM (one record per page LOAD; `t` = ms since that load)
  [0,'L',{iw,ih,ow,oh,sx,sy,sw,sh,al,at,dpr,vis,foc,hov,t0}]   load
  [t,'B'] / [t,'B','g']   window blur ('g': within the in-page click guard)
  [t,'F']                 window focus
  [t,'H'] / [t,'V'(,f)]   tab hidden / visible (f 1/0: the window has focus;
                          iteration 4, the page watch's departure rule)
  [t,'D',id,ms,k,n(,f)]   a departure crossed the threshold: k 'h' hidden tab,
                          'b' focus lost with the tab visible (side panel,
                          second screen, OS dialog); n the client's running
                          count of counted tab violations; f 'm' = the warning
                          modal was open (not counted, the old monitor's rule)
  [t,'O',edge,x,y] / [t,'I'(,'m')]  pointer left by edge r / l / t / b, came
                          back ('m': the first move of a pointer already over
                          the page at load opened it)
  [t,'R',iw,ih,ow,oh,sx,sy]   viewport / window changed
  [t,'S',iw,ih,ow,oh,sx,sy,sw,sh,al,at,dpr]   ... and the screen too
  [t,'M+',id,marker] / [t,'M-',id,marker]     one agent marker appeared / went
  [t,'MS'|'MC'|'MK'|'MR',id,markers,ms]       a marker showing started /
                          cleared / stuck / "Reload page" pressed
  [t,'J',{tag,id,cls,how,x,y,w,h,href,rel,par,txt,sh,at}]   foreign DOM node
                          (cap 40; txt / sh / at since iteration 4: text
                          snippet, shadow root, attribute names); `how`
                          'scan' = found by the 2 s body scan
  [t,'X',via]             page exit: submit / script / link / pagehide
  [t,'Z',n]               n events over the per-load cap were not recorded
  [t,'T',trigger,level,action,epoch]   SERVER: a trigger decision (triggers.py),
                          so the stream alone explains every verdict

TRANSPORT (three channels, one batch format; dedup on (load, seq))
  live    {'type':'screenrec', pi, load, pg, seq, ev} on the page's live
          socket (core/livechannel.py dispatches it here); replies
          {'type':'screenrec', 'ack': seq, 'acts': [...]}. Monitored pages
          always; the `before` pages only while their socket is on
          (hooks.before_live_on: the page_watch / page_trace keys, i.e. the
          lab, or the pre-agreement marker watch), so a Prolific `before`
          page keeps no socket and Enter in its ID field keeps submitting.
  form    every unacknowledged batch rides the page's POST in the hidden
          input `screenrec_final` ({load, pi, pg, b: [[seq, ev], ...]}),
          stored by hooks.page_post BEFORE oTree handles the form (oTree drops
          live messages that arrive after the POST; a rejected quiz keeps its
          stream).
  beacon  POST /screenrec_beacon {pc, load, pi, pg, b} on pagehide / hidden
          tab / link click (Results' "Back to Prolific", a closed tab).

STORED: participant field `screen_log` = {load key: record}, keys like the
page watch ('app/Page#index', '@n' for the n-th load of the same index):
  {'page','app','round','pi','load','rx':[channels],'sq':[seqs],'ev':[...]}
Caps: EV_MAX events per load (client and server), TOTAL_MAX characters per
participant (past it a load keeps a stub, participant_extra['screen_log_dropped']
counts). A few hundred bytes per page; tens of kB per participant.

THE STORE IS SHARED with the input tracer (inputtrace.py, iteration 4): it
passes its own `spec()` to ingest / store_post / store_beacon, and the browser
halves share one transport (window.AIDStream, top of screenrec.js).

NEVER RAISES into a page.
"""
import json
import secrets
import time

MSG_TYPE = 'screenrec'
FIELD = 'screen_log'
FORM_FIELD = 'screenrec_final'
DROPPED_KEY = 'screen_log_dropped'
BEACON_PATH = '/screenrec_beacon'
BEACON_ROUTE_NAME = 'AIDetectionScreenRecBeacon'
BEACON_MAX = 64_000
POST_MAX = 200_000
EV_MAX = 400
TOTAL_MAX = 300_000
MAX_LOADS = 10
VERSION = 1
EV_CHARS = 1000          # one event, serialised (a J record with its attribute names)


def spec():
    """THE STREAM SPEC of the screen recorder. The store below (ingest,
    store_post, store_beacon) is shared with the input tracer
    (aidetection/inputtrace.py, iteration 4), which passes its own: one
    keying, one dedup rule (load, seq), one cap logic for both streams."""
    return dict(field=FIELD, form=FORM_FIELD, dropped=DROPPED_KEY, ev_max=EV_MAX,
                total_max=TOTAL_MAX, post_max=POST_MAX, beacon_max=BEACON_MAX,
                ev_chars=EV_CHARS, active=store_active, after=_after)


def runs_on(config, page_name):
    """Does the recorder run on this page? Wherever it is active, and also on
    every page where the input tracer runs (iteration 4): the tracer's derived
    columns read their window half from this stream (blur / hidden for
    telemetry_*, the page watch's win / focus / pres / inj), so the welcome and
    the quiz carry it under telemetry_behaviour_capture alone."""
    try:
        if active(config):
            return True
        from aidetection import inputtrace
        return inputtrace.page_active(config, page_name)
    except Exception:
        return False


def store_active(config):
    """Is a batch of this session stored at all (any page the recorder may
    have run on)?"""
    try:
        if active(config):
            return True
        from aidetection import inputtrace
        return inputtrace.any_active(config)
    except Exception:
        return False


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


def active(config):
    """Does the recorder run for this session? `screen_recorder` (both
    recruitment profiles turn it on), or any trigger that reads the stream
    (the tab monitor, the focus trace, the AI-panel markers): those cannot
    work without it, so a config that asks for them gets the recorder too.
    Missing keys read as off (a session frozen before them). Never raises."""
    try:
        if _cfg(config, 'screen_recorder'):
            return True
        from aidetection import triggers
        return triggers.needs_recorder(config)
    except Exception:
        return False


# ---- the page's config (js_vars) ------------------------------------------

def new_load_id():
    """A fresh id per RENDER of a page: a reload, a rejected submit, a second
    tab each get their own record. Epoch ms + 4 random hex digits."""
    return f'{int(time.time() * 1000)}{secrets.token_hex(2)}'


def page_key(participant):
    """'app/Page#index' from the server's own record of where they are."""
    try:
        return (f'{participant._current_app_name}/{participant._current_page_name}'
                f'#{int(participant._index_in_pages)}')
    except Exception:
        return 'unknown'


def js_vars(player, phase):
    """{'SCREENREC': {...}} for screenrec.js, or {} (recorder off, or the
    participant is on the screen-out page). `phase` 'eject' | 'outro' |
    'before' (the page base that asks). Never raises."""
    try:
        config = player.session.config
        part = player.participant
        if not runs_on(config, part._current_page_name):
            return {}
        from core import common, livechannel
        if common.is_screened_out(part):
            return {}
        out = dict(v=VERSION, pi=livechannel.current_index(player), load=new_load_id(),
                   pg=page_key(part), thr=int(_cfg(config, 'tab_monitor_threshold_ms') or 4000),
                   cap=EV_MAX)
        try:
            from aidetection import triggers
            out['trig'] = triggers.client_config(player, phase)
        except Exception:
            out['trig'] = {}
        return {'SCREENREC': out}
    except Exception:
        return {}


# ---- the store -------------------------------------------------------------

def _clean_events(ev, room, ev_chars=EV_CHARS):
    """Only well-formed events: a list starting with an int t and a short
    kind string; server-side 'T' events are never accepted from a client."""
    out = []
    if not isinstance(ev, list):
        return out
    for e in ev:
        if len(out) >= room:
            break
        if (isinstance(e, list) and len(e) >= 2 and isinstance(e[0], (int, float))
                and not isinstance(e[0], bool) and isinstance(e[1], str)
                and 0 < len(e[1]) <= 2 and e[1] != 'T'):
            e = [int(e[0]), *e[1:]]
            if len(json.dumps(e, separators=(',', ':'))) <= ev_chars:
                out.append(e)
    return out


def _find_record(log, load):
    for key, rec in log.items():
        if isinstance(rec, dict) and rec.get('load') == load:
            return key, rec
    return None, None


def _new_key(log, base):
    for n in range(1, MAX_LOADS + 1):
        key = base if n == 1 else f'{base}@{n}'
        if key not in log:
            return key
    return f'{base}@{MAX_LOADS}'


def _note_dropped(participant, key=DROPPED_KEY):
    try:
        from core import common
        common.extra_set(participant, key,
                         int(common.extra_get(participant, key) or 0) + 1)
    except Exception:
        pass


def ingest(participant, player, batches, load, pi, pg, rx, current_index, sp=None):
    """Store batches [(seq, events)] of one page load arriving by `rx`
    ('live' | 'form' | 'beacon'). Returns (record, new_events, stale) or
    (None, [], stale) when nothing was stored. `player` is the participant's
    CURRENT player (None for a beacon): triggers act only through it. `sp`:
    the stream spec (default the screen recorder's; the input tracer passes
    its own)."""
    sp = sp or spec()
    field = sp['field']
    load = str(load or '')[:24]
    if not load:
        return None, [], False
    try:
        pi_int = int(pi) if pi is not None and not isinstance(pi, bool) else None
    except (TypeError, ValueError):
        pi_int = None
    stale = pi_int is not None and current_index is not None and pi_int != current_index
    log = dict(_read(participant).get(field) or {})
    key, rec = _find_record(log, load)
    if rec is None:
        if pi_int is not None and current_index is not None and pi_int == current_index:
            base = page_key(participant)
        else:
            base = str(pg or 'unknown')[:80]
        key = _new_key(log, base)
        rec = dict(pi=pi_int, load=load, rx=[], sq=[], ev=[])
        if not stale and player is not None:
            try:
                rec.update(page=str(participant._current_page_name or '')[:60],
                           app=str(participant._current_app_name or '')[:20],
                           round=int(player.round_number))
            except Exception:
                pass
        else:
            rec['page'] = str(pg or '')[:80]
    else:
        rec = dict(rec)
        rec['ev'] = list(rec.get('ev') or [])
        rec['sq'] = list(rec.get('sq') or [])
        rec['rx'] = list(rec.get('rx') or [])
    if rec.get('dropped'):
        return None, [], stale
    new = []
    for seq, ev in batches:
        try:
            seq = int(seq)
        except (TypeError, ValueError):
            continue
        if seq in rec['sq']:
            continue
        room = sp['ev_max'] - sum(1 for e in rec['ev'] if e and e[1] != 'T') - len(new)
        got = _clean_events(ev, max(room, 0), sp['ev_chars'])
        rec['sq'].append(seq)
        new.extend(got)
    if not new and rx in rec['rx']:
        return None, [], stale
    if rx not in rec['rx']:
        rec['rx'].append(rx)
    rec['ev'].extend(new)
    rec['ev'].sort(key=lambda e: e[0])          # stable: same-t order kept
    log[key] = rec
    if len(json.dumps(log, separators=(',', ':'))) > sp['total_max']:
        log[key] = dict(pi=pi_int, load=load, page=rec.get('page'), dropped=True,
                        rx=rec['rx'], sq=rec['sq'], ev=[])
        _note_dropped(participant, sp['dropped'])
        setattr(participant, field, log)
        return None, [], stale
    setattr(participant, field, log)
    return rec, new, stale


def append_server_events(participant, load, events):
    """Append server 'T' events to a load's record (triggers.py)."""
    try:
        log = dict(_read(participant).get(FIELD) or {})
        key, rec = _find_record(log, load)
        if rec is None:
            return
        rec = dict(rec)
        rec['ev'] = list(rec.get('ev') or []) + list(events)
        rec['ev'].sort(key=lambda e: e[0])
        log[key] = rec
        participant.screen_log = log
    except Exception:
        pass


def _after(player, participant, rec, new, rx, stale):
    """Everything that reads the stream once new events are stored: the
    triggers (only with a current player) and the reader columns. (Iteration
    4 also refreshed the stored page_watch here; since 4b it is built at
    export, inputtrace.add_export_fields.)"""
    acts = []
    try:
        from aidetection import triggers
        acts = triggers.evaluate(player, participant, rec, new, rx, stale) or []
    except Exception:
        acts = []
    try:
        refresh_reader_columns(participant)
    except Exception:
        pass
    return acts


def live(player, data):
    """The 'screenrec' handler on core/livechannel.py. Replies with the ack
    and whatever the triggers decided."""
    try:
        if not store_active(player.session.config) or not isinstance(data, dict):
            return None
        from core import livechannel
        part = player.participant
        rec, new, stale = ingest(part, player, [(data.get('seq'), data.get('ev'))],
                                 data.get('load'), data.get('pi'), data.get('pg'),
                                 'live', livechannel.current_index(player))
        acts = _after(player, part, rec, new, 'live', stale) if rec is not None else []
        if stale:
            return None          # oTree would deliver the reply to the CURRENT tab
        return {player.id_in_group: dict(type=MSG_TYPE, ack=data.get('seq'), acts=acts)}
    except Exception:
        return None


def _batches(payload):
    out = []
    for item in (payload.get('b') or []):
        if isinstance(item, (list, tuple)) and len(item) == 2:
            out.append((item[0], item[1]))
    return out


def store_post(page, sp=None):
    """The FORM channel: the batches that rode this page's POST. Only for a
    load of THIS page index. Returns True if something was stored."""
    try:
        sp = sp or spec()
        post = getattr(page, '_form_data', None)
        if post is None:
            return False
        vals = post.getlist(sp['form']) if hasattr(post, 'getlist') else [post.get(sp['form'])]
        raw = max((v for v in vals if isinstance(v, str) and v), key=len, default='')
        if not raw or len(raw) > sp['post_max']:
            return False
        if not sp['active'](page.session.config):
            return False
        payload = json.loads(raw)
        idx = int(page._index_in_pages)
        if not isinstance(payload, dict) or payload.get('pi') != idx:
            return False
        player = page.player
        part = page.participant
        rec, new, stale = ingest(part, player, _batches(payload), payload.get('load'),
                                 payload.get('pi'), payload.get('pg'), 'form', idx, sp)
        if rec is None:
            return False
        sp['after'](player, part, rec, new, 'form', stale)
        return True
    except Exception:
        return False


def store_beacon(body, sp=None):
    """One beacon body {pc, load, pi, pg, b}. Stored only for an existing
    participant whose session runs the recorder, for a page they have
    reached. A beacon from the page they are ON may act (a trigger); one from
    an earlier page is recorded only. Returns True if stored."""
    try:
        sp = sp or spec()
        if isinstance(body, (bytes, bytearray)):
            if len(body) > sp['beacon_max']:
                return False
            body = body.decode('utf-8', 'replace')
        if not isinstance(body, str) or len(body) > sp['beacon_max']:
            return False
        data = json.loads(body)
        if not isinstance(data, dict):
            return False
        pc = data.get('pc')
        if not isinstance(pc, str) or not pc or len(pc) > 40:
            return False
        from otree.models import Participant
        part = Participant.objects_get(code=pc)
        if not sp['active'](part.session.config):
            return False
        current = int(part._index_in_pages or 0)
        try:
            idx = int(data.get('pi'))
        except (TypeError, ValueError):
            return False
        if idx > current:
            return False
        rec, new, stale = ingest(part, None, _batches(data), data.get('load'), idx,
                                 data.get('pg'), 'beacon', current, sp)
        if rec is None:
            return False
        sp['after'](None, part, rec, new, 'beacon', stale)
        return True
    except Exception:
        try:
            from otree.database import db
            db.rollback()
        except Exception:
            pass
        return False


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
    """POST /screenrec_beacon through core/otree_routes.py. Never raises:
    without it the live and form channels still work."""
    try:
        from core import otree_routes
        return otree_routes.install((BEACON_ROUTE_NAME,), _build_routes, 'aidetection.screenrec')
    except Exception as exc:                                   # noqa: BLE001
        print(f'[aidetection] {BEACON_PATH} NOT INSTALLED ({type(exc).__name__}: {exc}); '
              f'the live and form channels still work.', flush=True)
        return 'failed'


# ---- derivations (pure: events in, numbers out) -----------------------------

def _live_events(events):
    """The events up to the page exit: what happens after X is navigation,
    never a departure."""
    out = []
    for e in events or []:
        if not isinstance(e, (list, tuple)) or len(e) < 2:
            continue
        out.append(e)
        if e[1] == 'X':
            break
    return out


def focus_trace(events):
    """(departures, unfocused_ms) of one page load: the old focus_trace.js
    rules on the stream. A departure is a window blur outside the in-page
    click guard, or the tab going hidden; a blur + hidden pair counts once
    (an open interval absorbs the second); it ends at focus or visible; an
    interval still open at the exit counts up to the exit. Navigation (after
    X) is not a departure."""
    count, away, since, end_t = 0, 0.0, None, 0
    for e in _live_events(events):
        t, k = e[0], e[1]
        end_t = t
        if k == 'B':
            if since is None and not (len(e) > 2 and e[2] == 'g'):
                since = t
                count += 1
        elif k == 'H':
            if since is None:
                since = t
                count += 1
        elif k in ('F', 'V'):
            if since is not None:
                away += t - since
                since = None
    if since is not None:
        away += max(0, end_t - since)
    return count, round(float(away), 1)


def _load_summary(events):
    """Per load: tab / side-panel threshold crossings, right-edge exits,
    width shrinks with the outer window unchanged, and blur-only departures."""
    tab = side = right = shrinks = blur_only = 0
    init = None
    last_iw = last_ow = None
    hidden_now = False
    since_b = None
    for e in _live_events(events):
        k = e[1]
        if k == 'L' and len(e) > 2 and isinstance(e[2], dict):
            init = e[2]
            last_iw, last_ow = init.get('iw'), init.get('ow')
            hidden_now = init.get('vis') is False
        elif k == 'D' and len(e) > 4:
            if e[4] == 'h':
                tab += 1
            elif e[4] == 'b':
                side += 1
        elif k == 'O' and len(e) > 2 and e[2] == 'r':
            right += 1
        elif k in ('R', 'S') and len(e) > 5:
            iw, ow = e[2], e[4]
            if (isinstance(iw, (int, float)) and isinstance(last_iw, (int, float))
                    and last_iw - iw >= 200 and ow == last_ow):
                shrinks += 1
            last_iw, last_ow = iw, ow
        elif k == 'H':
            hidden_now = True
            since_b = None
        elif k == 'V':
            hidden_now = False
        elif k == 'B' and not (len(e) > 2 and e[2] == 'g'):
            if not hidden_now:
                since_b = True
        elif k == 'F':
            if since_b:
                blur_only += 1
            since_b = None
    return dict(tab=tab, side=side, right=right, shrinks=shrinks, blur_only=blur_only)


READER_COLUMNS = ('screen_tab_count', 'screen_side_panel_count', 'screen_right_exits',
                  'screen_viewport_shrinks', 'screen_side_panel')


def reader_columns(log):
    """The record-only reader columns from a whole screen_log (pure):
      screen_tab_count         departures past the tab threshold with the
                               tab HIDDEN, every page, armed or not (what the
                               tab trigger fired or would have fired on)
      screen_side_panel_count  departures past the threshold with the tab
                               VISIBLE (focus in a side panel, another
                               window, an OS dialog): the side-panel trigger,
                               record-only (Julian, 7 Dec)
      screen_right_exits       pointer exits by the right edge
      screen_viewport_shrinks  the page width dropped by >= 200 px while the
                               outer window kept its width (a panel opened)
      screen_side_panel        'suspect' when one load has a shrink AND a
                               visible-tab focus loss or a right-edge exit;
                               else ''. A reading, never a verdict."""
    tot = dict(tab=0, side=0, right=0, shrinks=0)
    suspect = False
    for rec in (log or {}).values():
        if not isinstance(rec, dict):
            continue
        s = _load_summary(rec.get('ev') or [])
        for k in tot:
            tot[k] += s[k]
        if s['shrinks'] and (s['side'] or s['blur_only'] or s['right']):
            suspect = True
    return dict(screen_tab_count=tot['tab'], screen_side_panel_count=tot['side'],
                screen_right_exits=tot['right'], screen_viewport_shrinks=tot['shrinks'],
                screen_side_panel='suspect' if suspect else '')


def refresh_reader_columns(participant):
    """Recompute the reader columns from screen_log; writes only changed
    values."""
    v = _read(participant)
    cols = reader_columns(v.get(FIELD) or {})
    for name, value in cols.items():
        if v.get(name) != value:
            setattr(participant, name, value)


def latest_load(participant, page_index, field=FIELD):
    """The newest record of this page index (the load that submitted)."""
    best = None
    for rec in (_read(participant).get(field) or {}).values():
        if isinstance(rec, dict) and rec.get('pi') == page_index and not rec.get('dropped'):
            if best is None or str(rec.get('load')) > str(best.get('load')):
                best = rec
    return best


def focus_trace_for_page(player):
    """(departures, unfocused_ms) of the load of the participant's current
    page that submitted, or (None, None) when no event of it arrived (no
    JavaScript: the old hidden inputs stayed blank then too)."""
    try:
        from core import livechannel
        rec = latest_load(player.participant, livechannel.current_index(player))
        if rec is None or not rec.get('ev'):
            return None, None
        return focus_trace(rec['ev'])
    except Exception:
        return None, None


def _register():
    from core import livechannel
    livechannel.register(MSG_TYPE, live)


_register()
