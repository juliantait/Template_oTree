"""WELCOME DECOY SPLIT (ported from the Experts study, aidetect.welcome_decoy_active
/ welcome_decoy_armed, 2026-12-02; template port 2026-12-07, iteration 2).

The template's welcome decoy (the CSS-concealed consent checkbox on
before.welcome, field honeypot_welcome) runs with the bot-detection module
(`bot_detection`, Prolific only) and ejects when `bot_detection_armed` is on.
That ties it to DOT-BI: no way to record the invisible decoy without showing
the visible DOT-BI page, or to record it while DOT-BI stays armed.

Two keys split it off (aidetection/config.py):
  welcome_decoy        None (default) = follow common.bot_detection_active;
                       True / False = the decoy alone, on a Prolific session
  welcome_decoy_armed  None (default) = follow bot_detection_armed (missing =
                       armed, the template's safe direction); True / False set
                       explicitly; only meaningful while the decoy is active
With both None the two functions return exactly common.bot_detection_active /
common.bot_detection_armed, so the template is unchanged.

PROLIFIC ONLY, like the rest of bucket A: welcome_decoy=True on a lab session
does nothing (the lab is inert and invisible by design).

The verdict, ending and fields are the template's own: honeypot_welcome_failed,
bot_return (-5) cause honeypot_welcome, outro.NeutralReturn. Never raises
(False on error: no decoy, the safe direction for a participant).
"""


def _explicit(player, key):
    """The key's value: None (follow) or a bool."""
    from core import common
    try:
        value = common.cfg(player.session.config, key)
    except Exception:
        return None
    return None if value is None else bool(value)


def active(player):
    """The decoy is placed and recorded on this participant's welcome page."""
    from core import common
    try:
        own = _explicit(player, 'welcome_decoy')
        if own is None:
            return common.bot_detection_active(player)
        return own and common.is_prolific(player.session.config)
    except Exception:
        return False


def armed(player):
    """A ticked decoy ejects (bot_return -5)."""
    from core import common
    try:
        if not active(player):
            return False
        own = _explicit(player, 'welcome_decoy_armed')
        if own is None:
            return bool(common.cfg(player.session.config, 'bot_detection_armed'))
        return own
    except Exception:
        return False
