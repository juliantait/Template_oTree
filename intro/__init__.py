from otree.api import *
from otree import settings as otree_settings
import json
import time
from core import common
from core import participant_tab_monitor
from settings import INSTITUTION_NAME, STATIC_VERSION
from .quiz_items import QUIZ_ITEMS

# One implementation, in common.flag (raw config.get — see its docstring for
# why it is NOT common.cfg).
_flag = common.flag

doc = """
Intro
"""
class C(BaseConstants):
    # Asset cache-buster for this BUILD (settings.STATIC_VERSION).
    # Templates read C.STATIC_VERSION, never session.config.build_static_version:
    # a session config is frozen at creation, so the template read 500s
    # for in-flight participants when the parameter post-dates them.
    STATIC_VERSION = STATIC_VERSION
    # The institution named in participant COPY. Defined once in
    # settings.INSTITUTION_NAME and re-exported here, exactly as
    # STATIC_VERSION is, because a template can only read page context.
    # NB the logo partials deliberately do NOT use it — see the note in
    # settings.py; the room page renders them with no `C` at all.
    INSTITUTION_NAME = INSTITUTION_NAME
    NAME_IN_URL = 'Introduction'
    # Instructions + quiz are individual; no grouping.
    PLAYERS_PER_GROUP = None
    # Round 1 is the normal instructions + quiz pass. Round 2 is the lab
    # re-read pass (quiz_reread module): reachable only after a participant
    # takes the one-time re-read offer, so for everyone else every round-2
    # page returns is_displayed False (empty export rows, by design).
    NUM_ROUNDS = 2
    # THE EXPERIMENTER MONITOR (optional constants; see core/experimenter_dashboard.py).
    # intro is SPLIT into Instructions and Quiz steps by page name
    # (PAGE_SPLIT_STEPS there), so this label is not a header: it names the
    # phase in the timing pill and the threshold legend ("Intro 8:12").
    # The marker shows the round NUMBER only — "2" is the lab re-read pass —
    # because a total of 2 would read as "half done" to everyone on round 1.
    MONITOR_LABEL = 'Intro'
    MONITOR_ROUNDS = 'number'
    # Example figures referenced by intro/instructions_text.html to demonstrate
    # variable substitution. Replace with your own study's numbers.
    STAG_PAYOFF = 4
    HARE_PAYOFF = 2
    STAG_ALONE = 0



class Subsession(BaseSubsession):
    pass
      
class Group(BaseGroup):
    pass

# THE QUIZ, derived ONCE from QUIZ_ITEMS. make_quiz_item_fields builds a
# Player field for every entry of the same list these two are derived from, so
# every name here has a field by construction.
QUIZ_FIELD_NAMES = [item['field'] for item in QUIZ_ITEMS]
QUIZ_SOLUTIONS = {item['field']: item['answer'] for item in QUIZ_ITEMS}


def make_quiz_item_fields():
    """One radio StringField per QUIZ_ITEMS entry (the dynamic Player fields)."""
    return {
        item['field']: models.StringField(
            label=item['prompt'],
            widget=widgets.RadioSelect,
            choices=item['choices'],
        )
        for item in QUIZ_ITEMS
    }


class Player(BasePlayer):
    # True on the quiz POST that takes the lab's one-time re-read offer.
    redoinstructions = models.BooleanField(initial=0, blank=True)
    # Wrong quiz submissions THIS ROUND (the participant-level total lives in
    # participant.comprehension_failed_attempts; see quiz_modal_state for why both exist).
    num_failed_attempts = models.IntegerField(initial=0)
    # EVERY GRADED QUIZ SUBMISSION, as a JSON list (see log_quiz_attempt and
    # docs/CODEBOOK.md for the shape). It answers "which items do people get
    # wrong a lot", which the failure COUNT cannot. A real named field
    # rather than a participant var — a participant var reaches the export
    # only via PARTICIPANT_FIELDS, and participant_extra would mix this in
    # with everything else in that bucket — and rather than a spare column:
    # the spares exist to avoid a schema change on a LIVE study, and this
    # template has no data yet. Being a PER-ROUND player field, it separates
    # the first pass from the post-re-read pass (round 2) for free.
    quiz_attempt_log = models.LongStringField(blank=True)
    # B3 BEHAVIOUR CAPTURE carrier for the QUIZ page (bucket B, §D). The raw
    # blob is copied verbatim to participant.telemetry_quiz in
    # quiz.before_next_page; the AI-likelihood flags are derived EX-POST in
    # scripts/format_session_data.py. blank=True — a no-JS submit leaves it empty.
    telemetry_quiz = models.LongStringField(blank=True)
    # Spare columns (future-proofing) — never rename in place; see docs/CODEBOOK.md.
    spare_str_1 = models.LongStringField(blank=True)
    spare_str_2 = models.LongStringField(blank=True)
    # One radio field per quiz item, from the same list the solutions above
    # are derived from.
    locals().update(make_quiz_item_fields())


# FUNCTIONS
def comprehension_threshold(cfg) -> int:
    """`quiz_comprehension_max_failures` as an int, via the safe accessor."""
    return int(common.cfg(cfg, 'quiz_comprehension_max_failures'))


def _quiz_failure_message(cfg, participant) -> str:
    """The wrong-answer message on the online (DQ) path, AFTER the failure has
    been counted but BEFORE it reaches the ejection threshold.

    Called only from quiz.error_message, only when quiz_comprehension_dq is on
    and the participant is NOT yet at the threshold. It states how many graded
    attempts remain, and — on the last tolerated failure (one attempt left) —
    warns that the next wrong submission ends the study, naming the Prolific
    return request when is_prolific. The count is `common.max_quiz_attempts`, the
    same value the caller ejects on, so the countdown and the ejection agree by
    construction. Kept as a plain function of (config, participant) so a test can
    assert the exact wording per attempt without driving a page.
    """
    total = common.max_quiz_attempts(cfg)
    remaining = total - participant.comprehension_failed_attempts
    if remaining <= 1:
        if common.is_prolific(cfg):
            return (
                "One or more quiz answers are wrong. This was your last attempt "
                "before removal: if your next submission is not fully correct, "
                "the study will end and you will be asked to return your "
                "submission on Prolific. This is a return request, not a "
                "rejection.")
        return (
            "One or more quiz answers are wrong. This was your last attempt: if "
            "your next submission is not fully correct, the study will end.")
    return (
        f"One or more quiz answers are wrong. You have {remaining} attempts "
        f"remaining out of {total}.")


def at_will_reread_available(player) -> bool:
    """True where the instructions are ALWAYS one click away, in a dialog on
    the quiz page — the ONLINE re-read.

    ======================================================================
    THERE ARE TWO RE-READ MECHANISMS IN THIS APP AND THEY ARE NOT ONE
    CONCEPT DECIDED TWICE. DO NOT MERGE THEM.
    ======================================================================
    They look mergeable — same words, adjacent code, and two different
    predicates (`quiz_reread` here, `recruitment` there) — which is exactly the
    shape CLAUDE.md's inverted rule tells you to go looking at. It was looked
    at, on 2026-08-21, and the answer is that these are two mechanisms:

      * `reread_available` — THE LAB'S ONE-TIME RE-READ **PASS**. Gated by the
        `quiz_reread` MODULE FLAG, opened only by crossing the comprehension
        threshold, consumed once, and it costs a ROUND: the participant is sent
        back through `instructing` and takes the quiz again (round 2), which is
        why `comprehension_reread_used` exists and why the attempt log separates
        the passes. A study can switch it off.

      * this one — THE ONLINE AT-WILL **DIALOG**. A modal on the quiz page
        holding `intro/instructions_text.html`. It submits nothing, consumes no
        round, needs no failure, and cannot advance anybody: the button is
        `type="button"` and the dialog contains no form control at all.

    So the flags DISAGREEING (`quiz_reread` True for lab, False for prolific,
    while this is False for lab and True for prolific) is not drift — it is the
    design, and it is Julian's (2026-08-11, recorded in `quiz_modal_state` and
    in .claude/decisions/quiz_and_instructions.md's "The lab comprehension rule is help, not ejection"). Each
    modality gets exactly ONE way to see the instructions again: in the lab the
    supervised second pass, plus a human to raise a hand to; online, where there
    is no such human, an always-available dialog. Two on one page would read as
    a contradiction.

    KEYED ON THE STUDY TYPE, AND ON `not is_lab` RATHER THAN `is_prolific`. The
    question this asks is "is there an experimenter in the room to ask?", and
    the answer is no for every modality except the lab — a session running under
    some future third `recruitment` value must get the dialog, not silently lose
    the only way it has to re-read. `is_prolific` would answer a narrower
    question than the one being asked.
    """
    return not common.is_lab(player.session.config)


def reread_available(player) -> bool:
    """True while the one-time lab re-read offer is open to this participant.

    THE LAB'S MECHANISM. Its online counterpart is the at-will DIALOG
    (`at_will_reread_available`, just above), which is a different thing keyed
    on a different axis on purpose — read that docstring before concluding the
    two disagree by accident.

    Open means: the quiz_reread module is on, the participant has crossed the
    comprehension failure threshold, there is still a re-read round left, and
    the offer has not been consumed yet. Consumption happens the moment the
    participant enters the second pass (quiz.before_next_page), NOT when the
    offer modal is shown — dismissing the modal keeps the offer open.
    """
    cfg = player.session.config
    if not _flag(player, 'quiz_reread'):
        return False
    if player.round_number >= C.NUM_ROUNDS:
        return False  # no re-read round left to enter
    # Participant fields via .vars.get(), never getattr() (KeyError trap).
    if player.participant.vars.get('comprehension_reread_used'):
        return False
    failed = player.participant.vars.get('comprehension_failed_attempts', 0) or 0
    return failed >= comprehension_threshold(cfg)


def log_quiz_attempt(player, answers, wrong_fields):
    """Append one graded quiz submission to this round's log. NEVER raises.

    Records what was answered per item, WHICH ITEMS WERE WRONG **as judged at
    the time**, the attempt number and a timestamp. Correctness is stored, not
    recomputed later, because `intro/quiz_items.py` changes between studies (and
    can change between sessions of one study): a re-grade against a different
    item set would be silently wrong, with nothing to notice it by.

    INSTRUMENTATION MUST NEVER BREAK A PAGE (CLAUDE.md). Everything below is
    wrapped: if the log cannot be written — a value that will not serialise, a
    corrupted column — the participant still gets their answer graded and still
    proceeds, and the only loss is one row of measurement.

    Not every POST to the quiz is an attempt: the re-read shortcut and the
    DEBUG clickthrough both return before grading, so neither is logged.

    EVERY attempt is stored, however many there are — deliberately UNCAPPED
    (Julian, 2026-08-12), even though lab attempts are themselves unlimited.
    The log exists for occasional curiosity about which items people get wrong,
    not as routine analysis data, so completeness matters more than column size.
    """
    try:
        raw = player.field_maybe_none('quiz_attempt_log') or ''
        entries = json.loads(raw) if raw else []
        if not isinstance(entries, list):
            entries = []
        entries.append({
            'n': len(entries) + 1,
            't': round(time.time(), 3),
            # Truncated: these are radio choices from our own item set, but the
            # column must not be shapeable by a hand-crafted POST.
            'answers': {f: str(v)[:80] for f, v in answers.items()},
            'wrong': list(wrong_fields),
        })
        player.quiz_attempt_log = json.dumps(entries)
    except Exception:
        pass  # measurement only: never block the participant


def in_reread_pass(player) -> bool:
    """True on round-2 pages, which only the lab re-read pass reaches."""
    if player.round_number == 1:
        return False
    return bool(player.participant.vars.get('comprehension_reread_used'))


def intro_page_visible(player) -> bool:
    """The ONE `is_displayed` predicate for both intro pages.

    Round 1: everyone. Round 2: only a lab participant who took the one-time
    re-read offer (Prolific never reaches it) — everyone else's round-2 pages
    return False (empty export rows, by design; see C.NUM_ROUNDS).

    Never a participant with a recorded removal — `common.removed_from_study`,
    the ONE downstream belt (whole-app review A1; this used to check
    `screenout_active` alone). The tab-monitor half is LIVE, not a belt: these
    pages are monitored (participant_tab_monitor.MonitoredPage), so a mid-quiz
    disqualification's reload must land on the ending, not back on the quiz.
    The screen-out half stays the belt to the soft wall's brace — the gate
    HOLDS such a participant on before.welcome, so they never reach this app.
    """
    if common.removed_from_study(player.participant):
        return False
    return player.round_number == 1 or in_reread_pass(player)


def instructions_context(player) -> dict:
    """Every variable intro/instructions_text.html renders — the ONE builder.

    TWO pages show that file: the instructions page, and the quiz's at-will
    re-read dialog. A key present for one and missing for the other renders
    SILENTLY as a blank (no error, no failing test), so both pages must build
    this dict here and nowhere else.

    MONEY IS FORMATTED ONCE, THE SAME WAY, EVERYWHERE (improvement_suggestions
    item 4, Julian 2026-08-12). The consent and results pages render currency
    through oTree's cu(), so the instructions must too — a participant who was
    promised "2.5 EUR" and is paid "€2.50" is comparing two spellings of the
    same money. The templates therefore print `{{ payment_show_up }}` with NO
    hand-written unit after it: the unit comes from the currency formatting,
    and a study that changes REAL_WORLD_CURRENCY_CODE gets it everywhere.

    Everything is read through common.cfg so a frozen session config falls
    back to the shipped default instead of 500-ing (or, for
    num_experimental_rounds, rendering the word "None" into the page).

    The Stag Hunt keys are the shipped demonstration of variable substitution
    and treatment-conditional content — replace them when you swap in your own
    instructions.
    """
    cfg = player.session.config
    return {
        # BARE READS, DELIBERATELY — no `or 0` (B4, Julian 2026-08-13). These
        # used to be guarded with `or 0`, which silently promised €0.00 for a
        # config that set the value to None while the PAYMENT side read the
        # same key bare and crashed at Results — the worst split of one value.
        # One policy now, and it is the payment path's own: failing loudly
        # beats silently promising somebody nothing.
        'payment_show_up': cu(common.cfg(cfg, 'payment_show_up')),
        'payment_quiz_bonus': cu(common.cfg(cfg, 'payment_quiz_bonus')),
        'num_experimental_rounds': common.cfg(cfg, 'num_experimental_rounds'),
        # Participant fields via .vars.get(), never getattr() (KeyError trap).
        # The cell was assigned at the START of intro (instructing.get ->
        # treatment_assignment.assign_on_arrival), so it is already set by the
        # time this renders — on the instructions page AND on the quiz's re-read
        # dialog, both of which are reached only after instructing. '' would mean
        # the participant somehow reached here without passing instructing, in
        # which case the treatment-conditional content simply falls back to its
        # no-treatment form rather than erroring.
        'treatment': player.participant.vars.get('treatment_group', ''),
        'stag_payoff': C.STAG_PAYOFF,
        'hare_payoff': C.HARE_PAYOFF,
        'stag_alone': C.STAG_ALONE,
        # THE QUIZ-ATTEMPTS DISCLOSURE, Prolific only. Built here (the ONE
        # builder for intro/instructions_text.html) so the sentence renders both
        # on the instructions page AND in the quiz's at-will re-read dialog, which
        # also includes that file; a key present for one and missing for the other
        # would render a silent blank. intro/prequiz_text.html also reads these,
        # through instructing.vars_for_template which spreads this dict. Copy that
        # names the platform branches on `is_prolific` (never a module flag — the
        # rule above common.is_lab); the count comes from the ONE helper the quiz
        # ejects on, so the promise and the ejection cannot disagree.
        'is_prolific': common.is_prolific(cfg),
        'max_quiz_attempts': common.max_quiz_attempts(cfg),
    }


def quiz_modal_state(player) -> dict:
    """Which quiz-failure help THIS render of the quiz shows (lab modals and
    the online at-will dialog). Server-side, in one place, because the template
    must only ever reveal what the server decided.

    The lab modals are rendered only on a re-render that follows a wrong
    submission IN THIS ROUND (num_failed_attempts is a per-round player field,
    so entering round 2 never pops a stale modal). offer_reread: the one-time
    re-read offer is open. show_experimenter: no offer is open — a dismissible
    "raise your hand" notice; nothing is recorded for it (comprehension_failed_attempts is
    the experimenter's record).

    THE NOTICE IS KEYED ON THE THRESHOLD AND THE STUDY TYPE, NOT ON THE
    quiz_reread MODULE (Julian, 2026-08-12). It used to require quiz_reread
    AND comprehension_reread_used, which meant a lab session that turned the
    re-read module off got NO help at all: no offer, no at-will dialog
    (suppressed for lab below) and no notice — just the inline error, forever,
    with the experimenter never called. The lab rule is "crossing
    quiz_comprehension_max_failures starts the study helping", so the notice
    appears whenever the threshold has been crossed and no re-read offer is
    currently open. Prolific never shows it: there is no experimenter to raise
    a hand to.

    ESCALATION, derived from the SAME threshold — no new setting. At twice
    quiz_comprehension_max_failures the notice also names the number of attempts.
    experimenter_attempts is 0 for "not escalated"; the template shows the
    extra line only when it is non-zero.

    THE AT-WILL RE-READ DIALOG (change_requests item 17). ONLINE ONLY. Online
    there is no experimenter to ask, so the instructions are always one click
    away, in a dialog on the quiz page, whether or not the participant has
    failed. The LAB deliberately has NO at-will re-read (Julian, 2026-08-11):
    a lab participant gets the failure-driven offer (the quiz_reread module)
    up to the allowed number of attempts and then raises their hand. Two
    re-read mechanisms on one page would also read as a contradiction. Keyed
    on the study type, not on quiz_reread, so a lab session that never enabled
    that module still gets the lab rule.
    """
    cfg = player.session.config
    failed_this_round = player.num_failed_attempts >= 1
    offer_reread = failed_this_round and reread_available(player)
    threshold = comprehension_threshold(cfg)
    # Participant fields via .vars.get(), never getattr() (KeyError trap).
    failed_total = player.participant.vars.get('comprehension_failed_attempts', 0) or 0
    show_experimenter = (
        failed_this_round
        and common.is_lab(cfg)
        and failed_total >= threshold
        and not offer_reread
    )
    return {
        'offer_reread': offer_reread,
        'show_experimenter': show_experimenter,
        'experimenter_attempts':
            failed_total if failed_total >= 2 * threshold else 0,
        # THE ONLINE AT-WILL DIALOG — a DIFFERENT mechanism from the lab's
        # one-time re-read PASS above (`offer_reread`), not a second decision
        # about the same thing. The whole argument, and the instruction not to
        # merge the two, is on `at_will_reread_available`.
        'show_reread_dialog': at_will_reread_available(player),
    }


# QUIZ WRONG-ANSWER MARKING (the quiz_show_wrong tester switch; settings.py,
# .claude/decisions/quiz_and_instructions.md). The fields a just-graded
# submission got wrong, handed from quiz.error_message to the error re-render
# of the SAME request (oTree re-renders the page inside the POST that failed
# validation), keyed by participant code and popped by vars_for_template. In
# memory only, on purpose: nothing new is stored (quiz_attempt_log already holds
# the answers and which were wrong), and a plain GET, a reload or the round-2
# retry quiz marks nothing, because only the failed POST itself put an entry here.
_WRONG_FIELDS = {}


def show_wrong_answers(player) -> bool:
    """Is the quiz_show_wrong tester switch on for this session? Through
    common.cfg, so a session frozen before the key reads the shipped False.
    Never raises: off on any problem (it is feedback, never a gate)."""
    try:
        return bool(common.cfg(player.session.config, 'quiz_show_wrong'))
    except Exception:
        return False


# PAGES
class instructing(participant_tab_monitor.MonitoredPage):
    # MONITORED (participant_tab_monitor.MonitoredPage): the agreement page the
    # participant just passed warns against consulting an AI assistant during
    # exactly this reading — the pages it protects must be the pages it watches.
    template_name = 'intro/templates/instructing.html'
    # NO form_model/form_fields: this page only advances. redoinstructions is
    # a QUIZ field (the POST that takes the re-read offer); declaring it here
    # rendered no control and stored nothing.
    is_displayed = staticmethod(intro_page_visible)

    def get(self):
        """Assign the treatment cell — and stamp the build — HERE, at the first
        instructions page.

        This is the very start of intro and the LATEST point before anything
        reads treatment_group — this page's own vars_for_template reads it (via
        instructions_context), so the cell must exist by the time super().get()
        renders. Assigning on arrival (rather than at session creation) means a
        participant who abandoned at consent or was screened out by the device
        gate never took a cell; the assignment balances the session's cells on
        arrival, is permanent, and is race-safe per session — the whole argument
        lives in before/treatment_assignment.py.

        THE SAME CALL STAMPS BUILD PROVENANCE (`participant.build_sha` /
        `build_number`) for the same reason: this is the first moment the
        participant is really in the study, so it is the moment that says which
        deployed code they were actually served. A session outlives redeploys,
        so stamping at creation would claim every participant ran the
        creation-time build. The two jobs FAIL DIFFERENTLY on purpose — see the
        next paragraph, and `assign_on_arrival`.

        NOT WRAPPED in a swallowing try/except, deliberately. This is core
        experimental assignment, not instrumentation: a silent failure here would
        leave every participant unassigned ('') while the page still rendered —
        exactly the "silent refusal to run reads as success" trap CLAUDE.md warns
        against. If it can fail it must fail loudly, and the treatment test
        asserts arrivals actually receive balanced cells. It is called only on a
        real page GET (never during oTree's request-less skip-chain walk), and it
        is idempotent, so the re-read pass (round 2) simply re-confirms the cell.

        The BUILD STAMP inside that call is the opposite policy and swallows its
        own exceptions, because it is instrumentation rather than experimental
        assignment: an unstamped participant is a documentation gap, an
        unassigned one is a broken experiment. Both are write-once, so a refresh
        or the re-read pass changes neither.
        """
        from before import treatment_assignment
        treatment_assignment.assign_on_arrival(self.player)
        return super().get()

    @staticmethod
    def vars_for_template(player):
        return {
            **instructions_context(player),
            # WHICH PASS THIS IS, for intro/prequiz_text.html (Julian,
            # 2026-08-13). The re-read pass must not repeat the bonus/first-
            # attempt sentence: whoever reaches it has already failed, so the
            # bonus is gone and there is no second "first attempt". Passed as a
            # server-side fact rather than letting the template compare round
            # numbers — in_reread_pass is the one definition of "this is the
            # second pass" and every reader of it must go through it.
            'is_reread_pass': in_reread_pass(player),
            # Testing-only skip button; False whenever OTREE_PRODUCTION is set.
            'is_debug': otree_settings.DEBUG,
        }

    @staticmethod
    def before_next_page(player, timeout_happened):
        stage = (common.STAGE_INSTRUCTIONS_DONE if player.round_number == 1
                 else common.STAGE_INSTRUCTIONS_REREAD_DONE)
        common.stamp_stage(player.participant, stage)

class quiz(participant_tab_monitor.MonitoredPage):
    # MONITORED (participant_tab_monitor.MonitoredPage): this is the very check
    # that gates entry to the study — the page the 2026-08-12 agreement-page move
    # existed to protect. A violation here ejects exactly as on a task page.
    template_name = 'intro/templates/quiz.html'
    form_model = 'player'
    is_displayed = staticmethod(intro_page_visible)

    @staticmethod
    def get_form_fields(player):
        fields = QUIZ_FIELD_NAMES + ['redoinstructions']
        # B3 BEHAVIOUR CAPTURE carrier — present wherever the capture module is on
        # (both profiles resolve it on, so everywhere including the lab).
        if _flag(player, 'telemetry_behaviour_capture'):
            fields = fields + ['telemetry_quiz']
        return fields

    @staticmethod
    def js_vars(player):
        # OWN js_vars, so it MUST spread the monitor config or this page's tab
        # monitor silently loses it (core/participant_tab_monitor.py's gotcha). Then
        # add the behaviour-capture config for telemetry_capture.js: the quiz
        # passes EXTRA config naming its own controls (the per-item radios and the
        # re-read button) so the log can label them — structure the welcome page
        # does not have.
        v = dict(common.monitor_js_vars(player))
        if _flag(player, 'telemetry_behaviour_capture'):
            v['TELEMETRY_CONFIG'] = dict(
                target='telemetry_quiz', page='quiz',
                fields=QUIZ_FIELD_NAMES + ['redoinstructions'])
        return v

    @staticmethod
    def error_message(player, values):
        # quiz_verify=False is a DEBUG loosening (clickthrough), honoured only
        # while DEBUG is on — in production validation always runs, whatever
        # the config says.
        if otree_settings.DEBUG and not common.cfg(player.session.config, 'quiz_verify'):
            return
        # A participant taking the re-read offer is not submitting answers, so
        # don't validate them. Honoured ONLY while the offer is actually open
        # (lab flow, threshold crossed, not yet consumed) — a hand-crafted POST
        # of redoinstructions=1 cannot bypass validation in any other state.
        if values.get('redoinstructions') and reread_available(player):
            return
        wrong = [
            key for key in QUIZ_SOLUTIONS
            if values.get(key, '') != QUIZ_SOLUTIONS[key]
        ]
        # Log EVERY graded submission, passing ones included — so the last entry
        # is the passing attempt for anyone who got through, and a failure for
        # anyone disqualified or abandoning mid-quiz (docs/CODEBOOK.md).
        log_quiz_attempt(player, {k: values.get(k, '') for k in QUIZ_SOLUTIONS}, wrong)
        if wrong:
            # Tester switch: remember which items to mark on this re-render.
            # Wrapped: feedback must never break the graded submit.
            try:
                if show_wrong_answers(player):
                    _WRONG_FIELDS[player.participant.code] = list(wrong)
            except Exception:
                pass
            player.num_failed_attempts += 1
            player.participant.comprehension_failed_attempts += 1
            cfg = player.session.config
            # COMPREHENSION-FAILURE DISQUALIFICATION (module, off by default).
            # When enabled, a participant who fails too many times is not blocked
            # again — they are flagged and allowed through to the disqualified
            # ending (see app_after_this_page and the outro Disqualified page).
            if _flag(player, 'quiz_comprehension_dq'):
                if player.participant.comprehension_failed_attempts >= comprehension_threshold(cfg):
                    player.participant.comprehension_disqualified = True
                    common.set_exit_code(
                        player.participant, common.EXIT_CODES['comprehension'])
                    return  # no error -> the page advances to the ending
                # NOT YET EJECTED, and DQ is on (the online path): tell the
                # participant how many graded attempts remain, and on the LAST
                # tolerated failure warn that the next wrong submission ends the
                # study with a return request. `max_quiz_attempts` IS the count
                # the ejection above uses (the threshold), so one wrong short of
                # it here means exactly one attempt left — the countdown cannot
                # disagree with the eviction. Prolific is named only when
                # is_prolific: this branch needs DQ on, which a valid config pairs
                # with a Prolific study (scripts/prelaunch_check.py forbids DQ for
                # a lab session), but the guard keeps the wording honest for any
                # other configuration too.
                return _quiz_failure_message(cfg, player.participant)
            return "One or more quiz answers are wrong."

    @staticmethod
    def vars_for_template(player):
        # Solutions reach the browser only under settings.DEBUG (i.e. when
        # OTREE_PRODUCTION is unset), where they power the testing skip
        # button. In production nothing is sent.
        is_debug = otree_settings.DEBUG
        solution_pairs = []
        if is_debug:
            solution_pairs = [
                dict(name=field, value=solution)
                for field, solution in QUIZ_SOLUTIONS.items()
            ]
        try:
            wrong_fields = _WRONG_FIELDS.pop(player.participant.code, None) or []
        except Exception:
            wrong_fields = []
        return {
            # quiz_show_wrong: the items to mark on THIS render (empty except on
            # the error re-render of a failed attempt with the switch on).
            'wrong_fields': wrong_fields,
            # The at-will re-read dialog includes the REAL
            # intro/instructions_text.html, so this page needs exactly the
            # variables the instructions page passes it — both go through
            # instructions_context, the one builder, so the recap cannot
            # silently render blanks where the numbers should be.
            **instructions_context(player),
            **quiz_modal_state(player),
            'quiz_solutions_json': json.dumps(solution_pairs),
            'is_debug': is_debug,
            # B3 BEHAVIOUR CAPTURE: render the hidden telemetry carrier + script.
            'telemetry_behaviour_capture': _flag(player, 'telemetry_behaviour_capture'),
        }

    @staticmethod
    def before_next_page(player, timeout_happened):
        common.stamp_stage(player.participant, common.STAGE_QUIZ_DONE)
        # Never carry a quiz_show_wrong entry past the quiz (a DQ'd submit
        # graded wrong and advanced without a re-render).
        try:
            _WRONG_FIELDS.pop(player.participant.code, None)
        except Exception:
            pass
        # B3 BEHAVIOUR CAPTURE: copy the raw blob VERBATIM (no live derivation),
        # wrapped so a malformed blob never breaks the page. A no-JS submit leaves
        # it blank ("not measured"). Only the FIRST pass is captured to the
        # participant field; a round-2 re-read pass would overwrite it, so guard
        # on round 1 — the welcome+quiz capture is about the standard first pass.
        if _flag(player, 'telemetry_behaviour_capture') and player.round_number == 1:
            try:
                player.participant.telemetry_quiz = (
                    player.field_maybe_none('telemetry_quiz') or '')
            except Exception:
                pass
        # Taking the re-read offer: consume it HERE — the moment the
        # participant leaves for the second pass — not when the modal opened.
        # (field_maybe_none: redoinstructions is blank=True and may arrive empty.)
        if player.field_maybe_none('redoinstructions') and reread_available(player):
            player.participant.comprehension_reread_used = True
            common.stamp_stage(player.participant, common.STAGE_REREAD_TAKEN)

    @staticmethod
    def app_after_this_page(player, upcoming_apps):
        # Route a comprehension-disqualified participant straight to the ending
        # app, skipping the task entirely.
        if player.participant.vars.get('comprehension_disqualified'):
            return upcoming_apps[-1]


# THE TAB-MONITOR AGREEMENT PAGE IS NOT HERE ANY MORE — it moved to the
# `before` app on 2026-08-12, and it must not move back. It used to sit LAST in
# this sequence (instructing, quiz, TabMonitorAgree), which armed the monitor
# only AFTER the comprehension quiz — leaving the instructions and the quiz
# itself unmonitored, so a participant could consult an AI assistant during the
# very check that gates entry to the study, which is exactly what that page's
# text warns against. It now sits after the consent/ID pages in `before`, AND
# — since 2026-08-13 — these pages really are monitored (they subclass
# participant_tab_monitor.MonitoredPage), so everything a participant is asked to
# do alone is covered. Between those two dates the previous sentence was a claim
# the code did not honour: the agreement page had moved but no monitor wiring
# existed here, so the quiz stayed unwatched with nothing to say so — see the
# 2026-08-13 .claude/decisions/screening_and_integrity.md entry. `before.TabMonitorAgree` has the arming story.
page_sequence = [instructing, quiz]

# MONITORED BY DEFAULT — every page above must be a
# participant_tab_monitor.MonitoredPage subclass or explicitly opted out; a page
# that dodged the rule fails the BOOT here, never a participant (see
# core/participant_tab_monitor.py).
participant_tab_monitor.assert_monitored_page_sequence(__name__, page_sequence)

