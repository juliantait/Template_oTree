"""PAGE WATCH, server half (ported from the Experts study, 2026-12-06):
stores the every-page trace sent by `_static/aidetection/pagewatch.js`.
RECORD-ONLY; never raises, never blocks a page. Switch: session config
`page_watch` (default False; off = no script, nothing stored).

CHANNELS (all three of the Experts study since iteration 2, 2026-12-07)
  live    {'type': 'pagewatch', 'snap': {...}} on the page's live socket
          (core/livechannel.py dispatches it here): the monitored pages
          always, the `before` pages while page_watch is on (their live
          socket exists only then: hooks.page_context).
  form    the FINAL snapshot rides the page's own POST in the hidden input
          `pagewatch_final` (pagewatch.js writes it synchronously at the submit
          click, the submit event and form.submit()); store_from_post, called
          from hooks.page_post: core/devicelock.DeviceLockedPage.post (every
          page after consent) and before.startpage / before.welcome. It cannot
          be dropped (oTree drops live messages that arrive after the POST) and
          has no beacon size limit. Stored BEFORE oTree handles the form, so a
          rejected submit (a wrong quiz) keeps its trace too.
  beacon  navigator.sendBeacon to POST /pagewatch_beacon on pagehide / hidden
          tab / link click: the backup for a page left without a POST (a closed
          tab, Results' "Back to Prolific" link). Size-limited (BEACON_MAX).

STORED in participant.page_watch: {page key ('app/Page#index'): latest
snapshot}. A page loaded again under the same URL (a rejected quiz submit, a
reload, a DOT-BI retry) is a new LOAD (its own t_epoch) and gets
`app/Page#index@n`. Merge: latest snapshot per load by (dur, seq), whichever
channel brought it. Caps: one snapshot <= SNAP_MAX characters, all <= TOTAL_MAX
(past it a page keeps only a stub; participant_extra['page_watch_dropped']
counts the drops).

The store (store_snapshot / store_from_post / store_beacon) is shared with the
per-page trace (aidetection/pagetrace.py, field `page_trace`): one keying and
merge rule for both recorders.
"""
import json

SNAP_MAX = 200_000
TOTAL_MAX = 2_500_000
FIELD = 'page_watch'
DROPPED_KEY = 'page_watch_dropped'
MAX_LOADS = 10
MSG_TYPE = 'pagewatch'

BEACON_PATH = '/pagewatch_beacon'
BEACON_ROUTE_NAME = 'AIDetectionPageWatchBeacon'
BEACON_MAX = 256_000


def enabled_for_session(session):
    """The `page_watch` switch, missing = off (a session frozen before the
    key). Never raises."""
    try:
        from core import common
        return bool(common.cfg(session.config, 'page_watch'))
    except Exception:
        return False


def _order(snap):
    def n(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    return (n(snap.get('dur')), n(snap.get('seq')))


def load_key(pw, base, t_epoch):
    """`base` for the first load of a page, `base@n` for the n-th."""
    for n in range(1, MAX_LOADS + 1):
        key = base if n == 1 else f'{base}@{n}'
        old = pw.get(key)
        if not isinstance(old, dict):
            return key
        if t_epoch is None or old.get('t_epoch') in (None, t_epoch):
            return key
    return f'{base}@{MAX_LOADS}'


def _note_dropped(participant, key=DROPPED_KEY):
    try:
        from core import common
        common.extra_set(participant, key,
                         int(common.extra_get(participant, key) or 0) + 1)
    except Exception:
        pass


def store_snapshot(participant, snap, rx, field=FIELD, dropped_key=DROPPED_KEY):
    """Store one snapshot of one page load (rx: 'live' | 'form' | 'beacon').
    Latest wins per load key by (dur, seq), not by arrival. Returns True if
    stored. `field` / `dropped_key`: the recorder (page watch by default)."""
    try:
        if not isinstance(snap, dict) or not isinstance(snap.get('page', ''), str):
            return False
        snap = dict(snap)
        snap['rx'] = str(rx)[:8]
        raw = json.dumps(snap, separators=(',', ':'))
        if len(raw) > SNAP_MAX:
            _note_dropped(participant, dropped_key)
            return False
        pw = dict(participant.vars.get(field) or {})
        key = load_key(pw, str(snap.get('page') or 'unknown')[:80], snap.get('t_epoch'))
        old = pw.get(key)
        if (isinstance(old, dict) and not old.get('dropped')
                and old.get('t_epoch') == snap.get('t_epoch')
                and _order(old) > _order(snap)):
            return False
        pw[key] = snap
        if len(json.dumps(pw, separators=(',', ':'))) > TOTAL_MAX:
            pw[key] = {'page': key, 'dropped': True, 'dur': snap.get('dur'),
                       't_epoch': snap.get('t_epoch')}
            _note_dropped(participant, dropped_key)
        setattr(participant, field, pw)
        return True
    except Exception:
        return False


def live(player, data):
    """The 'pagewatch' handler on core/livechannel.py. No reply."""
    try:
        if enabled_for_session(player.session):
            store_snapshot(player.participant, data.get('snap'), 'live')
    except Exception:
        pass
    return None


FORM_FIELD = 'pagewatch_final'


def store_from_post(page, form_field=FORM_FIELD, field=FIELD, dropped_key=DROPPED_KEY,
                    enabled=None):
    """Store the snapshot that rode this page's POST (hidden input
    `form_field`, not an oTree form field: wtforms ignores it). Only a
    snapshot of THIS page (its key ends in this page's index). Returns True
    if stored; never raises."""
    try:
        post = getattr(page, '_form_data', None)
        if post is None:
            return False
        vals = post.getlist(form_field) if hasattr(post, 'getlist') else [post.get(form_field)]
        raw = max((v for v in vals if isinstance(v, str) and v), key=len, default='')
        if not raw or len(raw) > SNAP_MAX:
            return False
        if not (enabled or enabled_for_session)(page.session):
            return False
        snap = json.loads(raw)
        if not isinstance(snap, dict) or not str(snap.get('page') or '').endswith(
                f'#{int(page._index_in_pages)}'):
            return False
        return store_snapshot(page.participant, snap, 'form', field, dropped_key)
    except Exception:
        return False


def store_beacon(body, snap_key='snap', field=FIELD, dropped_key=DROPPED_KEY, enabled=None):
    """One beacon body {"pc": participant code, "snap": {...}}. Stored only for
    an existing participant whose session has page_watch on, for a page they
    have reached. The participant code is what their own page URLs carry, so
    this opens no new capability. Returns True if stored; never raises."""
    try:
        if isinstance(body, (bytes, bytearray)):
            if len(body) > BEACON_MAX:
                return False
            body = body.decode('utf-8', 'replace')
        if not isinstance(body, str) or len(body) > BEACON_MAX:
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
        if not (enabled or enabled_for_session)(part.session):
            return False
        if idx > int(part._index_in_pages or 0):
            return False
        return store_snapshot(part, snap, 'beacon', field, dropped_key)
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
    """POST /pagewatch_beacon through core/otree_routes.py (the one route
    installer). Installed whatever the switch says (the handler checks it per
    request, so a session created later can turn it on). NEVER raises: without
    it the live channel still works."""
    try:
        from core import otree_routes
        return otree_routes.install((BEACON_ROUTE_NAME,), _build_routes, 'aidetection.pagewatch')
    except Exception as exc:                                   # noqa: BLE001
        print(f'[aidetection] {BEACON_PATH} NOT INSTALLED ({type(exc).__name__}: {exc}); '
              f'the live channel still works.', flush=True)
        return 'failed'


def _register():
    from core import livechannel
    livechannel.register(MSG_TYPE, live)


_register()
