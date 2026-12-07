"""THE SHARED LIVE CHANNEL: message types that ride a monitored page's live
socket beside the tab monitor (ported from the Experts study, 2026-12-03).

WHY
---
oTree gives a page ONE ``live_method``. On every page after the agreement
screen that is the tab monitor's (core/participant_tab_monitor.py), and a page
that needs a message of its own has had to take over the whole channel and
delegate the rest (outro.results_live_method, page_clock.TimedPage). That is
fine for a feature that belongs to ONE page. A feature that belongs to EVERY
monitored page (a client-side integrity notice that reports back, say) would
otherwise need a branch in every live method. Instead it registers here:

    from core import livechannel
    livechannel.register('my_type', handler)     # handler(player, data) -> reply | None

and the monitored bases' live methods (participant_tab_monitor.monitored_live_method
and outro_live_method, which every monitored page and Results' dispatcher end
in) call ``dispatch`` FIRST. A message whose ``type`` has a handler is
answered by that handler and goes no further; anything else continues to the
tab monitor exactly as before. Register at import (module level), so every
worker process has the same registry.

WHAT IS NOT ROUTED HERE, deliberately: the round clock (``page_clock``). Its
handler needs the page CLASS (the limit key, the per-page state), which a
global registry keyed on the message type does not have, so TimedPage keeps its
per-class wrapper. It shares the page-index helpers below instead, so "which
page is this message from" has one implementation.

A page that opted out (``monitored = False``) has no live method and no live
socket at all, so nothing registered here reaches it.

THE PAGE INDEX (stale tabs)
---------------------------
oTree routes a live message by the page CLASS NAME only (otree/live.py): a tab
left on an earlier page of the same class reaches the participant's CURRENT
row. Pages put the index they were rendered at into js_vars and the browser
sends it back as ``page_index``; ``is_stale`` compares it with where the
participant is now. A message with no index (an old cached script) is never
called stale. Used by page_clock (a stale tab cannot start a clock) and by the
tab monitor (a stale tab's focus loss is not counted,
participant_tab_monitor.drop_stale).

NEVER RAISES: a handler failure is swallowed and the message counts as handled
(dropped), so a broken handler can never break the tab monitor behind it.
"""

_HANDLERS = {}


def register(msg_type, handler):
    """Route messages ``{'type': msg_type, ...}`` to ``handler(player, data)``.

    The tab monitor's own type ('focus_loss') and the round clock's
    ('page_clock') are refused: registering them would silently take the
    message away from the code that owns it."""
    msg_type = str(msg_type)
    if msg_type in _RESERVED:
        raise ValueError(f'live message type {msg_type!r} belongs to '
                         f'{_RESERVED[msg_type]}; register a type of your own')
    _HANDLERS[msg_type] = handler


def unregister(msg_type):
    """Remove a handler (tests; a study that swaps one out)."""
    _HANDLERS.pop(str(msg_type), None)


_RESERVED = {
    'focus_loss': 'the tab monitor (the old message: common.focus_live_method, one release)',
    'page_clock': 'the round clock (core/page_clock.py)',
}


def handles(data):
    return isinstance(data, dict) and str(data.get('type')) in _HANDLERS


def dispatch(player, data):
    """(handled, reply). handled False = not ours, carry on as before."""
    if not handles(data):
        return False, None
    try:
        return True, _HANDLERS[str(data.get('type'))](player, data)
    except Exception:
        return True, None


def current_index(player):
    """The participant's current page index, or None if unreadable."""
    try:
        return int(player.participant._index_in_pages)
    except Exception:
        return None


def is_stale(player, data):
    """True only when the message names a page index and it is not the one the
    participant is on now. Absent / unparsable index = not stale."""
    if not isinstance(data, dict):
        return False
    sent = data.get('page_index')
    if sent is None or sent == '' or isinstance(sent, bool):
        return False
    try:
        sent = int(sent)
    except (TypeError, ValueError):
        return False
    now = current_index(player)
    return now is not None and sent != now
