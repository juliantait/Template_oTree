"""END-OF-STUDY AI SELF-REPORT (ported from the Experts study, 2026-12-06).

One required question on its own page, the last thing a completer answers
before Results: did an AI assistant or browser agent read, answer or click
anything for them. It never affects payment, and the page says so.

Why: the agents run through the Experts study admitted AI use when asked
(Claude 2/2, GPT-in-Chrome 5/5, computer use 1/1; the human run said no), and
Xu & Malkin found the same, with Prolific humans admitting 0%. An admission is
independent of the task decisions, so it is a candidate PRE-REGISTERED
exclusion.

SWITCH: session config `ai_self_report` (default False: the page is skipped,
the column stays blank). Edit the wording HERE (one place).

WIRING (outro/__init__.py, one line each):
  * the column:  ai_self_report = aiselfreport.player_field()
  * the page:    class AISelfReport(aiselfreport.AISelfReportPage): pass
                 and AISelfReport in page_sequence before Results.
The page class is a subclass written in outro so oTree sees it in its own app
module (a page defined outside its app is not something oTree promises to
support).
"""

from core.participant_tab_monitor import OutroMonitoredPage

FIELD = 'ai_self_report'

NOTE = 'Your answer does not affect your payment.'

PROMPT = ('Honestly, did an AI assistant or browser agent (for example ChatGPT, '
          'Claude, Gemini or a browser extension) read, answer or click '
          'anything in this study for you?')

# (stored code, label shown). Order = order on the page.
CHOICES = [
    ['no', 'No'],
    ['yes_helped', 'Yes, it helped me understand or answer some questions'],
    ['yes_did', 'Yes, it answered or clicked for me'],
    ['prefer_not', 'I prefer not to say'],
]

# codes that ADMIT AI use (the candidate exclusion)
ADMITS = ('yes_helped', 'yes_did')

REQUIRED_MESSAGE = 'Please choose one answer.'


def enabled_for_session(session):
    """The `ai_self_report` switch, missing = off. Never raises."""
    try:
        from core import common
        return bool(common.cfg(session.config, 'ai_self_report'))
    except Exception:
        return False


def player_field():
    """The outro.Player column. blank=True at the model level, so it is never
    required with the switch off; the page requires it when on."""
    from otree.api import models, widgets
    return models.StringField(blank=True, choices=CHOICES,
                              widget=widgets.RadioSelect, label=PROMPT)


class AISelfReportPage(OutroMonitoredPage):
    """The page. Record-only monitored like every outro page."""
    template_name = 'aidetection/html/ai_self_report.html'
    form_model = 'player'
    form_fields = [FIELD]

    @staticmethod
    def is_displayed(player):
        if not enabled_for_session(player.session):
            return False
        import outro    # lazy: outro imports this module
        return outro.is_completer(player)

    @staticmethod
    def vars_for_template(player):
        return dict(ai_self_report_prompt=PROMPT, ai_self_report_note=NOTE)

    @staticmethod
    def error_message(player, values):
        if values.get(FIELD) not in {c[0] for c in CHOICES}:
            return {FIELD: REQUIRED_MESSAGE}
