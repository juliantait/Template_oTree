"""Monitored-by-default page bases — the tab monitor's page wiring, ONCE.

THE INVERSION (Julian, 2026-08-13; whole-app review B1, generalising TaskPage's
J2 reasoning). The monitor used to be OPT-IN per page: `main.TaskPage` carried
the wiring and everything else had none — which is how the instructions and
the quiz spent months documented as monitored while no monitoring existed on
them, with no error anywhere to say so. The model is now INVERTED:

    **Everything after the agreement screen (`before.TabMonitorAgree`) is
    monitored BY DEFAULT. A page that must not be monitored has to say so
    EXPLICITLY (`monitored = False`). You can only get an unmonitored page by
    asking for one.**

Forgetting is made impossible twice over:

  * every page class in `intro`, `main` and `outro` subclasses a base here, so
    a new page inherits the wiring by existing;
  * `assert_monitored_page_sequence` runs at IMPORT at the bottom of each of
    those three apps and REFUSES TO BOOT over a page that is neither — failing
    the boot, never a participant's page (the identity.py guard's placement
    reasoning).

The `before` app is deliberately NOT under the rule: its pages sit at or
before the agreement, where there is nothing armed to monitor.

Everything here is inert unless the `tab_monitor` session flag is on — a lab
session (module off) inherits all of this and none of it does anything.

THE FOUR PIECES TRAVEL TOGETHER — the partial wiring that caused the original
gap is the failure mode this file exists to prevent:

  1. `live_method`  — the shared live channel (core/livechannel.py) FIRST:
                      the screen recorder's 'screenrec' batches go to
                      aidetection/screenrec.py and its trigger engine
                      (aidetection/triggers.py: the tab counting core); then
                      the old 'focus_loss' message (common.focus_live_method /
                      _outro, a one-release shim for the old cached script);
  2. `js_vars`      — the recorder's config SCREENREC (common.monitor_js_vars
                      / _outro; {} when nothing runs, and the client REQUIRES
                      it — no defaults fallback in the JS);
  3. the script     — _static/aidetection/screenrec.js (since 2026-12-07; it
                      replaced tab_monitor.js), shipped through css_bundle.html
                      -> aidetection/html/assets.html wherever (2) is present;
  4. the stylesheet — tabmonitor.css, linked from css_bundle.html.

TWO PHASES, ONE DELIBERATE ASYMMETRY (same monitor, same counting, different
consequence — the full why is at common._apply_focus_loss):

  MonitoredPage       intro + main: violations EJECT at the threshold.
  OutroMonitoredPage  outro: violations are RECORDED ONLY (their own column,
                      tab_monitor_focus_loss_count_outro) and NEVER eject — the task is
                      over and the data collected; disqualifying a completer
                      would cost a real participant for no benefit.

GOTCHAS, inherited from TaskPage's docstring and still true:

  * oTree resolves page attributes at IMPORT — a page cannot unbind by
    omitting; the ONE sanctioned opt-out is `monitored = False`, which unbinds
    live_method AND replaces js_vars in the same stroke (so the four pieces
    cannot be half-disarmed). Do NOT set `js_vars = None` to opt out: oTree
    CALLS js_vars unconditionally at render, so None is a 500, not an unbind.
  * a page that defines its OWN js_vars takes over the whole payload — spread
    `common.monitor_js_vars(player)` (or `_outro`) into it or that page's
    client monitor silently loses its config;
  * a page that defines its OWN live_method takes over the whole channel —
    delegate non-own message types to `monitored_live_method` /
    `outro_live_method` below (NOT to common.focus_live_method* directly, which
    would skip the shared live channel), as `outro.results_live_method` does.
"""
from core import common, livechannel
from core.devicelock import DeviceLockedPage


def _with_livechannel(monitor_handler):
    """The live method a monitored page actually binds: the SHARED LIVE
    CHANNEL first (core/livechannel.py: message types other features register,
    answered there and going no further), then the tab monitor's handler for
    everything else, exactly as before. One wrapper for both phases, so a
    registered type reaches the ejecting and the record-only pages alike."""
    def live(player, data):
        handled, reply = livechannel.dispatch(player, data)
        if handled:
            return reply
        if drop_stale(player, data):
            return None
        return monitor_handler(player, data)
    live.__name__ = getattr(monitor_handler, '__name__', 'live')
    return live


# ===========================================================================
# STALE TABS (ported from the Experts study, 2026-12-03; tabmonitor.drop_stale)
# ===========================================================================
# oTree routes a live message by page CLASS NAME only (otree/live.py), so a tab
# left open on an earlier page of the same class (round 1's GameStart while the
# participant is on round 2's, or the intro's instructions page of the first
# pass while they read it again) reaches the participant's CURRENT row, and its
# focus losses COUNTED against them. A focus loss in such a tab is not even a
# departure from the study: it fires when they leave the old tab, typically to
# go BACK to the live one. The browser sends the page index the tab was
# rendered at (SCREENREC.pi since 2026-12-07; the old tab_monitor.js sent
# TAB_MONITOR_CONFIG.page_index); a report naming another index is NOT
# counted, in either phase, and is logged in
# participant_extra['tab_monitor_stale'] (capped, first entry kept). The
# screen recorder's batches are checked in aidetection/triggers.evaluate;
# drop_stale below handles the old 'focus_loss' message (one release).
#
# THE STALE TAB IS NOT TOLD: oTree sends a live reply only to the sockets of the
# participant's CURRENT page index (otree/live.py _live_send_back), so a reply
# could not reach the stale tab and would land on the live one.
# A report WITHOUT an index (a cached old script) is counted as before: absence
# of evidence is not evidence of a stale tab.
# No switch: counting a stale tab's report is a defect, not a design choice.

STALE_LOG_KEY = 'tab_monitor_stale'
_STALE_MAX = 50


def drop_stale(player, data):
    """True if this is a focus_loss from a stale tab: logged, not counted.
    Never raises (False on any failure: the report is handled as before)."""
    try:
        if not isinstance(data, dict) or data.get('type') != 'focus_loss':
            return False
        if not livechannel.is_stale(player, data):
            return False
        part = player.participant
        log = list(common.extra_get(part, STALE_LOG_KEY) or [])
        log.append(dict(event_id=str(data.get('event_id') or '')[:40],
                        ts=data.get('timestamp'),
                        page=getattr(part, '_current_page_name', None) or '',
                        sent_index=data.get('page_index'),
                        current_index=livechannel.current_index(player)))
        if len(log) > _STALE_MAX:
            log = log[:1] + log[-(_STALE_MAX - 1):]
        common.extra_set(part, STALE_LOG_KEY, log)
        return True
    except Exception:
        return False


# The two live methods the monitored bases bind (and that a page with its own
# dispatcher, like outro.results_live_method, must DELEGATE to rather than to
# common.focus_live_method* directly, or registered types never reach it).
monitored_live_method = _with_livechannel(common.focus_live_method)
outro_live_method = _with_livechannel(common.focus_live_method_outro)


def unmonitored_js_vars(player):
    """js_vars for an explicitly opted-out page: no monitor config, so the
    (still-shipped) client script refuses to start. A named function rather
    than None because oTree calls js_vars unconditionally at render — None
    would 500 the page, which the old unbind advice ("js_vars = None") never
    noticed because nothing ever rendered an unbound page."""
    return {}


class MonitoredPage(DeviceLockedPage):
    """The default base for every page after the agreement screen — the
    EJECTING phase (intro + main). It is also under the DEVICE LOCK after
    consent (core/devicelock.DeviceLockedPage): an excluded device gets the
    "continue on the device you started on" overlay instead of the page. Subclass it and write content; the monitor
    wiring is inherited, and forgetting it is structurally impossible.

    To opt a page out of monitoring, say so explicitly::

        class Recap(MonitoredPage):
            monitored = False   # the ONLY sanctioned opt-out — see the
                                # module docstring for why not js_vars = None

    which unbinds the live handler and empties the client config together.
    """

    # THE EXPLICIT OPT-OUT SWITCH. False disarms the page: __init_subclass__
    # below nulls live_method and swaps js_vars for the empty builder in one
    # stroke, so the four pieces cannot be half-disarmed.
    monitored = True

    live_method = staticmethod(monitored_live_method)
    js_vars = staticmethod(common.monitor_js_vars)

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if not cls.monitored:
            # Only fill what the class did not define itself: an opted-out
            # page may legitimately carry its OWN (non-monitor) live feature
            # or js_vars, and those are its business.
            if 'live_method' not in cls.__dict__:
                cls.live_method = None
            if 'js_vars' not in cls.__dict__:
                cls.js_vars = staticmethod(unmonitored_js_vars)


class OutroMonitoredPage(MonitoredPage):
    """The outro's base: monitored, but violations are RECORDED ONLY — never a
    disqualification, never an exit-code write, never a broadcast (Julian,
    2026-08-13). Post-task violations land in `tab_monitor_focus_loss_count_outro`, their
    own column, so the export can tell a completed-with-violations participant
    from a nearly-ejected one. The client is told (`ejects: false`) and shows
    no overlay and no warning modal — the modal's threat would be a lie here.
    The full reasoning: common._apply_focus_loss."""

    live_method = staticmethod(outro_live_method)
    js_vars = staticmethod(common.monitor_js_vars_outro)


def assert_monitored_page_sequence(app_name, page_sequence):
    """REFUSE TO BOOT over a page that dodged the monitored-by-default rule.

    Called at import from the bottom of `intro`, `main` and `outro` (never
    `before` — its pages precede the arming). A page class that is not a
    MonitoredPage subclass has not asked to be unmonitored — it has silently
    dodged the rule, which is exactly the failure the inversion exists to
    make impossible — so this raises AT BOOT, where the author is looking,
    rather than serving an unwatched page to a participant.
    """
    for page in page_sequence:
        if not (isinstance(page, type) and issubclass(page, MonitoredPage)):
            raise TypeError(
                f"{app_name}.{page.__name__} is in page_sequence but is not a "
                f"participant_tab_monitor.MonitoredPage subclass. Every page "
                f"after the agreement screen is monitored BY DEFAULT: subclass "
                f"MonitoredPage (or OutroMonitoredPage in the outro), or opt "
                f"out EXPLICITLY with `monitored = False` on such a subclass. "
                f"A plain Page here would be silently unwatched, which is the "
                f"failure this check exists to prevent."
            )
