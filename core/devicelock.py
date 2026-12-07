"""THE DEVICE LOCK AFTER CONSENT (ported from the Experts study, 2026-12-03).

THE GAP IT CLOSES. The entry device check (`prolific_allowed_devices`, the soft
wall in `before._apply_device_gate`) decides on the consent page's own request
and, by design, never touches a participant again once consent is submitted.
So somebody who consents on a laptop and then opens the study link (or the
`/p/<code>/` page link) on a phone lands on their current page and carries on,
mid-task, on exactly the device the study said it cannot use.

WHAT IT DOES. After consent every page request is classified with the SAME
classifier and the SAME predicate as the entry check
(`common.classify_device`, `common.device_screens_out`). A device the allow-list
excludes:

  * is NOT screened out, ended or excluded: no exit code, no `screenout_*`
    field, no screen-out history entry, nothing terminal is written. The soft
    wall's rule "after consent the check never applies again" still holds for
    the SCREEN-OUT; this is a different, non-terminal mechanism;
  * gets, INSTEAD of the study page, a minimal page whose only content is the
    shared blocking overlay (`blockov`, variant 'device'): "Please continue on
    the device you started on". No page form (on Prolific only the one-button
    leave form below), no live socket, no page script of its own, so the
    excluded device cannot submit a page, start the round clock or send a
    tab-monitor report. A POST is answered the same way and NEVER reaches the
    page's form handling. Works with JavaScript off;
  * the same link on the allowed device works again at once: the check is per
    request and stores nothing that blocks.

THE SAME ASYMMETRY AS THE ENTRY CHECK: blocking needs POSITIVE evidence of an
excluded type. An UNDETERMINED request (no usable User-Agent) is served
normally, as on entry. With the shipped allow-list (all four types) nothing is
ever excluded, so the lock has no participant-visible effect until a study
narrows the list. It never blocks a participant whose exit code is no longer 0
(finished, ended, removed): they may read their ending on any device.

A WAY OFF THE PAGE, ON PROLIFIC ONLY (Julian, 2026-12-06; until then there was
none, deliberately). Somebody who genuinely cannot get back to the device they
started on was stuck: no way to tell Prolific, their place held until it timed
out. So when the session is a Prolific study with a real `prolific_device_code`,
the overlay also says "If you cannot use that device" and carries one button,
"End the study and go back to Prolific". It is a plain POST form (works with
JavaScript off) whose only field is LEAVE_FIELD; `leave_response` records exit
code -10 (`device_lock_left`) and a 'left' entry in the log, then redirects
(303) to the completion URL from `common.prolific_screenout_return_url`, the ONE
builder of the device code's URL, which the screen-out page's way out uses too.
The device code because the reason on Prolific's side is the same (this device
cannot do the study); the exit code keeps the two populations apart in the data.
No option in the lab, nor while the code is blank or still the placeholder: a
participant must never be sent to a URL that pays nobody. The button is the
quiet `.exit-button` and the copy says it is final, as on the screen-out page.
The leave is honoured ONLY on a request the lock is blocking: a stray field on
the allowed device's POST is ignored and the page proceeds normally.

RECORDED (seeded in `common.init_participant`; nothing is a reason to exclude):
  device_lock_switched      True once a usable User-Agent after consent differs
                            from the first usable one seen after consent (a
                            second device, or a browser that changed its string)
  device_lock_block_count   page requests answered with the overlay (the
                            leave POST is one of them)
  exit_code -10             `device_lock_left`: took the way out above
  participant_extra['device_lock_log']
                            the first User-Agent after consent and every change:
                            [{ts, ua, device, page, action: 'first'|'change'
                              |'left', blocked}], capped at 30, the first entry kept

SWITCH: session config `prolific_device_lock` (shipped True). Read with
`common.flag`, so a session created before the key existed runs WITHOUT the lock
(the behaviour it was created with).

NEVER RAISES: on any failure the request is served normally.
"""
import time
import types

from otree.api import Page

from core import common
from aidetection import hooks as aidetection_hooks  # AI detection: page context / POST hooks

CONFIG_KEY = 'prolific_device_lock'
LOG_KEY = 'device_lock_log'
_LOG_MAX = 30
_UA_TRUNC = common.SCREENOUT_UA_TRUNC

TITLE = 'Please continue on the device you started on'
TEXT2 = 'Close this page and open the study again on the device you started on.'

# The way out (Prolific only; see the module docstring).
LEAVE_FIELD = 'devicelock_leave'
LEAVE_NOTE = ('If you cannot use that device, press the button below. This ends '
              'the study for you and takes you back to Prolific, where you will be '
              'asked to return your submission. Once you return it you cannot take '
              'part again, even on the device you started on.')
LEAVE_LABEL = 'End the study and go back to Prolific'


def text_for(detected):
    """The overlay's first sentence, naming the detected type. 'unknown' reads
    'this device' (common.DEVICE_TYPE_LABELS). No platform is named, so the copy
    is the same for the lab and for Prolific."""
    label = common.DEVICE_TYPE_LABELS.get(detected, 'this device')
    return f'This study does not work on {label}. Your place is kept.'


def init_participant_fields(participant):
    participant.device_lock_switched = False
    participant.device_lock_block_count = 0


def applies(participant):
    """Past consent and still in the study (exit code 0)."""
    if not common.consent_submitted(participant):
        return False
    return participant.vars.get('exit_code') in (0, None)


def _log(participant, ua, device, page, blocked):
    """Append the first User-Agent after consent and each change. Returns True
    when this request is a SWITCH: a usable header that differs from the last
    usable one. An undetermined header is logged but is not a switch (no
    evidence of another device, the entry check's asymmetry)."""
    log = list(common.extra_get(participant, LOG_KEY) or [])
    ua = str(ua)[:_UA_TRUNC]
    usable = [e for e in log if isinstance(e, dict) and e.get('device') != common.UNDETERMINED]
    last = log[-1] if log and isinstance(log[-1], dict) else None
    if last is not None and last.get('ua') == ua:
        if blocked and not last.get('blocked'):
            log[-1] = dict(last, blocked=True)
            common.extra_set(participant, LOG_KEY, log)
        return False
    action = 'first' if not log else 'change'
    log.append(dict(ts=int(time.time()), ua=ua, device=device, page=page,
                    action=action, blocked=bool(blocked)))
    if len(log) > _LOG_MAX:
        log = log[:1] + log[-(_LOG_MAX - 1):]
    common.extra_set(participant, LOG_KEY, log)
    return (device != common.UNDETERMINED and bool(usable)
            and usable[-1].get('ua') != ua)


def check(page):
    """True if this request must get the overlay page instead of `page`.
    Logs User-Agent changes after consent. Never raises (False on failure)."""
    try:
        participant = page.participant
        request = page.request
        if participant is None or request is None or not applies(participant):
            return False
        ua = request.headers.get('user-agent', '') or ''
        device = common.classify_device(ua)
        config = page.session.config
        blocked = (common.flag(page, CONFIG_KEY)
                   and common.device_screens_out(config, device))
        if _log(participant, ua, device, type(page).__name__, blocked):
            participant.device_lock_switched = True
        if blocked:
            participant.device_lock_block_count = int(
                participant.vars.get('device_lock_block_count') or 0) + 1
        return bool(blocked)
    except Exception:
        return False


def leave_url(config) -> str:
    """Where the way out goes, or '' when this session offers none: not a
    Prolific study, or `prolific_device_code` blank or still the placeholder.
    Never raises ('' on failure: no option is the safe direction)."""
    try:
        from settings import is_placeholder
        if not common.is_prolific(config):
            return ''
        code = str(common.cfg(config, 'prolific_device_code') or '').strip()
        if not code or is_placeholder(code):
            return ''
        return common.prolific_screenout_return_url(config)
    except Exception:
        return ''


def leave_response(page):
    """On a BLOCKED POST carrying LEAVE_FIELD in a session that offers the way
    out: record the leave and return the redirect to Prolific. Otherwise None
    (the caller serves the overlay). The URL is decided BEFORE anything is
    written, so a session without one never records a leave."""
    data = page._form_data
    if data is None or not data.get(LEAVE_FIELD):
        return None
    url = leave_url(page.session.config)
    if not url:
        return None
    from starlette.responses import RedirectResponse
    participant = page.participant
    common.set_exit_code(participant, common.EXIT_CODES['device_lock_left'])
    try:
        ua = str(page.request.headers.get('user-agent', '') or '')[:_UA_TRUNC]
        log = list(common.extra_get(participant, LOG_KEY) or [])
        log.append(dict(ts=int(time.time()), ua=ua, device=common.classify_device(ua),
                        page=type(page).__name__, action='left', blocked=True))
        if len(log) > _LOG_MAX:
            log = log[:1] + log[-(_LOG_MAX - 1):]
        common.extra_set(participant, LOG_KEY, log)
    except Exception:
        pass   # the exit code is the record; the log entry is detail
    # 303, NOT starlette's default 307: a 307 would repeat the POST at Prolific.
    return RedirectResponse(url, status_code=303)


def blocked_response(page):
    """The minimal overlay page (an HTMLResponse)."""
    from otree.templating import render
    from settings import STATIC_VERSION
    device = common.classify_device(page.request.headers.get('user-agent', ''))
    can_leave = bool(leave_url(page.session.config))
    return render('_static/global/html/device_lock_page.html', dict(
        # css_bundle.html reads C.STATIC_VERSION; this page has no app C.
        C=types.SimpleNamespace(STATIC_VERSION=STATIC_VERSION),
        device_title=TITLE, device_text=text_for(device), device_text2=TEXT2,
        # Empty strings switch the partial's form off (lab, placeholder code).
        leave_field=LEAVE_FIELD if can_leave else '',
        leave_note=LEAVE_NOTE if can_leave else '',
        leave_label=LEAVE_LABEL if can_leave else ''))


class DeviceLockedPage(Page):
    """The base that puts a page under the lock. Every monitored page inherits
    it through participant_tab_monitor.MonitoredPage; the `before` pages after
    consent subclass it directly. Pages at or before consent do not need it
    (the lock only applies past consent), and the consent page itself stays a
    plain Page: its own request is the entry check's."""

    def inner_dispatch(self, request):
        # Before ANY page hook or form handling, GET or POST: an excluded
        # device can never submit. check() never raises; False = serve normally.
        if check(self):
            try:
                if request.method == 'POST':
                    left = leave_response(self)
                    if left is not None:
                        return left
                return blocked_response(self)
            except Exception:
                pass   # the overlay page failed to render: serve the page
        return super().inner_dispatch(request)

    # AI DETECTION (aidetection/README.md, iteration 2): every page after
    # consent passes its context and its POST through one hook each; with the
    # modules off they change nothing (the attestation vars, 'hidden' by
    # default, are read only by the decision buttons' templates).
    def get_context_data(self, **context):
        return aidetection_hooks.page_context(self, super().get_context_data(**context))

    def post(self):
        aidetection_hooks.page_post(self)   # page watch / page trace / screen recorder: the final batches on the POST
        return super().post()
