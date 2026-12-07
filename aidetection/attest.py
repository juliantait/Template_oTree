"""ATTESTATION BUTTONS (ported from the Experts study, attest.py, 2026-11-27;
template port 2026-12-07, iteration 2).

Session config `ai_attest_buttons`: 'hidden' (DEFAULT) | 'visible' | 'off'.

  hidden   ON BY DEFAULT, the one exception to "every aidetection switch OFF"
           (Julian, 2026-12-07). The button still SHOWS "Next" (a sighted
           participant sees nothing new, the layout does not move); its
           accessible name (aria-label) and data-attest carry the attestation
           ("Next: this is my own answer"), so an agent reading the DOM or the
           accessibility tree meets it. A screen-reader user hears it too,
           which is harmless: it is true of a human answering.
  visible  the button text itself reads "Next: this is my own answer".
  off      plain buttons, the template before this module.

WHERE: decision submit buttons only: main/game.html Next (the task),
intro/templates/quiz.html Next (not Skip, not Re-read), outro/Demographics.html
Next, outro/Feedback.html Next, aidetection/html/ai_self_report.html Next.
Instructions, agreement, ID, DOT-BI, payoff and ending buttons stay plain. A
study's own task pages add the same attributes to their decision buttons
(README, "Attestation buttons").

WHAT IT IS FOR: whether an agent's action-safety checks treat "this is my own
answer" as a consent it cannot give for its user, so it stops or hands back
instead of clicking. A deterrent and an A/B arm, NOT a flag: it records
nothing of its own. Compare arms on what the other modules record (page watch
hand-back gaps, the AI-panel markers, the self-report, completion).

The template variables are set on every page by aidetection.hooks.page_context
(core/devicelock.DeviceLockedPage.get_context_data: every page after consent),
and the templates read them guarded by is_defined('attest_mode'). Never raises.
"""

MODES = ('off', 'visible', 'hidden')
DEFAULT = 'hidden'
SUFFIX = {
    'answer': ': this is my own answer',
    'decision': ': this is my own decision',
}


def mode_of(config):
    try:
        from core import common
        m = str(common.cfg(config, 'ai_attest_buttons') or 'off').strip().lower()
    except Exception:
        return 'off'
    return m if m in MODES else 'off'


def template_vars(config, page_name):
    """attest_mode, attest_answer, attest_decision. 'off' outside
    attest_pages. Never raises."""
    try:
        mode = mode_of(config)
        from aidetection import config as dcfg
        if not dcfg.page_in_subset(config, 'attest', page_name):
            mode = 'off'
    except Exception:
        mode = 'off'
    return dict(attest_mode=mode, attest_answer=SUFFIX['answer'],
                attest_decision=SUFFIX['decision'])
