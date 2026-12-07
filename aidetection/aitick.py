"""AI TICK: the AI line as a REQUIRED checkbox (ported from the Experts study,
ainotice.py TICK_FIELD 'ai_agree', 2026-11-27; template port 2026-12-07,
iteration 2).

Iteration 1 put the AI line ("I will not use AI assistance ...") into the
tab-monitor agreement's statement list, confirmed by "I agree" like the other
statements, so nothing separate was recorded. With `ai_notice_tick` on (and
`ai_notice` on, mode 'forbid') the line is instead its own required tick:

  * WHERE: the first page of `ai_notice_visible_pages` (default
    ['TabMonitorAgree']) the participant is shown; when NONE of those will be
    shown to this participant (e.g. tab_monitor off: no agreement page), a page
    of `ai_notice_fallback_pages` (default ['ConfirmProlificID']). "Will be
    shown" is the visible page's own is_displayed, asked live, so a fallback
    that comes BEFORE the visible page in the sequence (as the default does)
    still never doubles the line. Only TICK_PAGES can be named (they place the
    checkbox and the field); settings.py's boot check refuses anything else.
  * REQUIRED: the page does not submit without it (error_message). No
    JavaScript needed.
  * RECORDED: before.Player.ai_agree (True once ticked; blank on every page
    and session without the tick); participant.ai_notice_shown (any page
    rendered the notice; hooks.page_context).
  * 'allow' mode (a researcher-run AI test) keeps the plain line: there is
    nothing to promise.
Off (the default): nothing changes; the column stays blank.

The wording is in aidetection/html/ai_notice_line.html (one place).
"""

FIELD = 'ai_agree'
TICK_PAGES = ('TabMonitorAgree', 'ConfirmProlificID')   # = config.TICK_PAGES
ERROR = 'Please tick the box to confirm that you will not use AI assistance.'


def _cfg(config, key):
    from core import common
    return common.cfg(config, key)


def _names(value):
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(value)


def tick_on(config):
    """The tick renders for this session. PROLIFIC ONLY: never in the lab,
    even switched on (labrecord.tick_allowed; a runtime guard, Julian
    2026-12-07)."""
    try:
        from aidetection import labrecord
        return (bool(_cfg(config, 'ai_notice')) and bool(_cfg(config, 'ai_notice_tick'))
                and str(_cfg(config, 'ai_notice_mode') or 'forbid') != 'allow'
                and labrecord.tick_allowed(config))
    except Exception:
        return False


def _shown(player, page_name):
    """Will the `before` page `page_name` be shown to this participant? Its
    own is_displayed (a staticmethod of the player). False if unknown."""
    try:
        import importlib
        cls = getattr(importlib.import_module('before'), page_name)
        fn = getattr(cls, 'is_displayed', None)
        return True if fn is None else bool(fn(player))
    except Exception:
        return False


def tick_here(player, page_name):
    """Does THIS page carry the tick for this participant? Never raises."""
    try:
        config = player.session.config
        if not tick_on(config) or page_name not in TICK_PAGES:
            return False
        visible = _names(_cfg(config, 'ai_notice_visible_pages'))
        if page_name in visible:
            return True
        fallback = _names(_cfg(config, 'ai_notice_fallback_pages'))
        if page_name not in fallback:
            return False
        return not any(_shown(player, v) for v in visible if v in TICK_PAGES)
    except Exception:
        return False


def form_fields(player, page_name):
    """['ai_agree'] on the page that carries the tick, else []."""
    return [FIELD] if tick_here(player, page_name) else []


def error(player, values, page_name):
    """The required-tick check: ERROR if the tick is here and not given."""
    try:
        if tick_here(player, page_name) and not values.get(FIELD):
            return ERROR
    except Exception:
        pass
    return None


def player_field():
    """before.Player.ai_agree: a plain checkbox, blank=True (required-ness is
    error() above, only where the tick is shown)."""
    from otree.api import models, widgets
    return models.BooleanField(
        blank=True, widget=widgets.CheckboxInput,
        label='I will not use AI assistance (such as an AI chat assistant or browser agent) for this study.')
