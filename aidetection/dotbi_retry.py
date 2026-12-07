"""DOT-BI RETRY AND VARIANT LOG (ported from the Experts study, dotbi.py +
before.DotBiGate, 2026-11-27; template port 2026-12-07, iteration 2).

The template's DOT-BI gate (core/dot_bi.py, before.DotBiGate) gives ONE try:
a wrong answer under working JavaScript is graded in before_next_page and, on
an armed session, is the gentle bot return (-5, cause dot_bi). Experts added
one retry because a human (Julian) failed 1 of 2 tries: a wrong FIRST answer
re-shows the page with a FRESH variant; passed = either try right.

SWITCH: session config `dotbi_retry` (default False). Off, every function here
returns exactly what the template computed before (the same variant, no
message, dot_bi.check) and writes nothing new.

ON:
  * try 1 shows dot_bi.choose_variant(code) (the template's variant); try 2 a
    different one, again deterministic per participant so a reload shows the
    same image (variant_for_try);
  * a wrong try 1 is graded in error_message (the only place oTree can
    re-render a page) and logged; the page comes back with the new image and
    "This is a new image, and your last try.";
  * the final try is graded in before_next_page, logged, and passed = any
    logged try right. What happens to a fail is the template's unchanged rule
    (bot_detection_armed: -5; disarmed: recorded only).

RECORDED (participant fields, blank unless on):
  bot_dotbi_variant   the variant of the last graded try
  bot_dotbi_log       [{t, variant, answer, ms, correct}], one per graded try
  bot_dotbi_attempts / _answer / _ms keep their template meaning (the last try)

SECURITY unchanged: the answer key stays in core/dot_bi.py; only opaque ids
reach the page; the server grades against the variant IT showed for the try.

NEVER RAISES into the page: on an error the template behaviour applies.
"""
import hashlib

from core import dot_bi

MAX_TRIES = 2          # the Experts value; the retry is ONE more try, not a knob
CONFIG_KEY = 'dotbi_retry'
RETRY_MESSAGE = ("That was not the number. Here is a new image: "
                 "please watch it for a moment and try once more.")


def on(player):
    try:
        from core import common
        return bool(common.cfg(player.session.config, CONFIG_KEY))
    except Exception:
        return False


def variant_for_try(seed, attempt):
    """The variant for graded try `attempt` (1 or 2). Try 1 is
    dot_bi.choose_variant (unchanged); try 2 a different variant,
    deterministic per seed."""
    first = dot_bi.choose_variant(seed)
    if int(attempt or 1) <= 1:
        return first
    key = f'{seed}:retry'
    alt = dot_bi.VARIANTS[int(hashlib.sha256(key.encode('utf-8')).hexdigest(), 16)
                          % len(dot_bi.VARIANTS)]
    if alt == first:
        alt = dot_bi.VARIANTS[(dot_bi.VARIANTS.index(first) + 1) % len(dot_bi.VARIANTS)]
    return alt


def check_variant(variant, submitted):
    """Is `submitted` the hidden number of `variant`? Never raises."""
    expected = dot_bi.answer_for(variant)
    if expected is None:
        return False
    raw = str(submitted or '').strip().lstrip('+')
    return raw.isdigit() and int(raw) == expected


def _attempts(participant):
    try:
        return int(participant.vars.get('bot_dotbi_attempts') or 0)
    except Exception:
        return 0


def current_try(participant):
    """The try the participant is on now (1, or 2 after a wrong first)."""
    return min(_attempts(participant) + 1, MAX_TRIES)


def variant(player):
    """The variant to show now. Off: the template's choose_variant."""
    code = player.participant.code
    if not on(player):
        return dot_bi.choose_variant(code)
    try:
        return variant_for_try(code, current_try(player.participant))
    except Exception:
        return dot_bi.choose_variant(code)


def template_vars(player):
    """{'dotbi_retry': True} on the second try; {} otherwise (and off)."""
    try:
        if on(player) and current_try(player.participant) > 1:
            return {'dotbi_retry': True}
    except Exception:
        pass
    return {}


def _ms(raw):
    try:
        raw = str(raw or '').strip()
        return float(raw) if raw else None
    except Exception:
        return None


def _log(participant, attempt, var, answer, ms, correct):
    log = list(participant.vars.get('bot_dotbi_log') or [])
    log.append(dict(t=attempt, variant=var, answer=str(answer or '')[:20],
                    ms=ms, correct=bool(correct)))
    participant.bot_dotbi_log = log[-MAX_TRIES:]
    participant.bot_dotbi_variant = var


def retry_message(player, values):
    """error_message hook: on a wrong FIRST try (JS ran, an answer given),
    log it and return the message that re-shows the page with a new image.
    None otherwise, and always None when off."""
    try:
        if not on(player):
            return None
        from core import common
        if not common.bot_detection_active(player):
            return None
        if (values.get('bot_dotbi_js') or '') != '1':
            return None
        answer = str(values.get('bot_dotbi_answer') or '').strip()
        if not answer:
            return None
        part = player.participant
        attempt = _attempts(part) + 1
        if attempt >= MAX_TRIES:
            return None                  # the last try: before_next_page grades
        var = variant_for_try(part.code, attempt)
        correct = check_variant(var, answer)
        if correct:
            return None                  # right: before_next_page grades and logs it
        _log(part, attempt, var, answer, _ms(values.get('bot_dotbi_ms')), False)
        part.bot_dotbi_attempts = attempt
        part.bot_dotbi_answer = answer[:20]
        part.bot_dotbi_ms = _ms(values.get('bot_dotbi_ms'))
        return RETRY_MESSAGE
    except Exception:
        return None


def passed(player, answer):
    """before_next_page hook, called AFTER the template counted this try in
    bot_dotbi_attempts. Off: dot_bi.check (the template's own grade). On:
    grade the try against the variant shown for it, log it, passed = any
    logged try right. Never raises (False on error, as a wrong answer)."""
    part = player.participant
    if not on(player):
        return dot_bi.check(part.code, answer)
    try:
        attempt = max(1, min(_attempts(part), MAX_TRIES))
        var = variant_for_try(part.code, attempt)
        correct = check_variant(var, answer)
        _log(part, attempt, var, answer, part.vars.get('bot_dotbi_ms'), correct)
        return any(t.get('correct') for t in (part.vars.get('bot_dotbi_log') or []))
    except Exception:
        return False
