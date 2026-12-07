"""PER-PAGE TRACE, server half (ported from the Experts study, pagetrace.py +
telemetrycapture.js, 2026-11-26; template port 2026-12-07, iteration 2).
Browser half `_static/aidetection/pagetrace.js`. RECORD-ONLY.

WHAT IT ADDS (the honest comparison, aidetection/README.md "Per-page trace"):
  * the template's own behaviour capture (`telemetry_behaviour_capture`,
    _static/global/js/telemetry_capture.js) records counts, key times, paste /
    copy and the largest input jump on TWO pages (welcome, quiz);
  * the page watch records the window, focus, pointer, clicks and hand-back
    timing on every page;
  * this trace is the Experts extension of the template's capture: the same
    blob PLUS per-field detail (keydowns / input / change per field, value
    set without a keydown on that field, choice changed without a pointer
    just before), the end-state scan (zero_keydown_values,
    value_without_event, with server-prefilled and carried-over answers kept
    apart), on EVERY page from the first to the last. It is what caught an
    AI extension filling a questionnaire by SETTING values in Experts.
  The Experts cursor-exit / presence / resize / focus parts of the trace are
  NOT ported: the page watch already records those.
  The template's telemetry_welcome / telemetry_quiz are untouched (another
  switch, another column; both can run together).

CHANNELS (the page watch's three, shared code in pagewatch.py):
  live    {'type': 'pagetrace', 'trace': {...}} on the page's live socket
          (monitored pages; `before` pages while page_trace is on)
  form    hidden input `pagetrace_final` on the page's own POST
          (hooks.page_post)
  beacon  POST /pagetrace_beacon on pagehide / hidden tab / link click

STORED in participant.page_trace {page-load key: latest trace} (the page
watch's keying: 'app/Page#index', '@n' for a re-load). Caps as the page watch;
drops counted in participant_extra['page_trace_dropped'].

SWITCH: session config `page_trace` (default False: no script, nothing
stored, the `before` pages get no socket for it).
"""
from aidetection import pagewatch

FIELD = 'page_trace'
DROPPED_KEY = 'page_trace_dropped'
MSG_TYPE = 'pagetrace'
FORM_FIELD = 'pagetrace_final'
BEACON_PATH = '/pagetrace_beacon'
BEACON_ROUTE_NAME = 'AIDetectionPageTraceBeacon'


def enabled_for_session(session):
    try:
        from core import common
        return bool(common.cfg(session.config, 'page_trace'))
    except Exception:
        return False


def live(player, data):
    """The 'pagetrace' handler on core/livechannel.py. No reply."""
    try:
        if enabled_for_session(player.session):
            pagewatch.store_snapshot(player.participant, data.get('trace'), 'live',
                                     FIELD, DROPPED_KEY)
    except Exception:
        pass
    return None


def store_from_post(page):
    return pagewatch.store_from_post(page, FORM_FIELD, FIELD, DROPPED_KEY, enabled_for_session)


def store_beacon(body):
    return pagewatch.store_beacon(body, 'trace', FIELD, DROPPED_KEY, enabled_for_session)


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
    try:
        from core import otree_routes
        return otree_routes.install((BEACON_ROUTE_NAME,), _build_routes, 'aidetection.pagetrace')
    except Exception as exc:                                   # noqa: BLE001
        print(f'[aidetection] {BEACON_PATH} NOT INSTALLED ({type(exc).__name__}: {exc}); '
              f'the live and form channels still work.', flush=True)
        return 'failed'


def _register():
    from core import livechannel
    livechannel.register(MSG_TYPE, live)


_register()
