"""THE HOOK FUNCTIONS: what the one-line hooks in core/, the apps and the
templates call.

Every place where aidetection plugs into the template calls ONE function here,
so the template files carry one line each and every decision stays in this
folder. Importing this module registers the live message types
('screenrec', 'inputtrace'; one release for old cached pages: 'agent_marker',
'pagewatch', 'pagetrace') on core/livechannel.py;
core/common.py imports it, so every worker process has them.

All OFF by default (the attestation buttons excepted, default 'hidden': see
attest.py): with the session-config switches at their defaults every function
here returns the value that changes nothing.

  iteration 1
  js_vars(player, ejects)        core/common.monitor_js_vars / _outro
  removed(participant)           core/common.removed_from_study, outro.dq_cause
  DQ_CAUSE                       outro.dq_cause value, outro/Ended.html branch
  return_code_key                outro.completion_link
  install_routes()               outro/__init__.py, next to /health
  iteration 2
  page_context(page, context)    DeviceLockedPage / before.startpage / before.welcome
                                 get_context_data: attest vars, AI tick, ai_notice_shown,
                                 the `before` pages' live socket and watcher config
  page_post(page)                the same three classes' post(): the form channel
                                 of the page watch and the page trace
  before_live                    live_method of every `before` page
  tab_agreement_skipped          before.TabMonitorAgree.is_displayed (lab: no
                                 agreement page, nothing armed)
  iteration 3 (the screen recorder, screenrec.py + triggers.py)
  focus_trace(player)            main.GameStart.before_next_page: the focus
                                 trace derived from the stream
  iteration 4 (the input tracer, inputtrace.py)
  telemetry(player, page_name)   before.welcome / intro.quiz before_next_page:
                                 the behaviour-capture blob derived from the
                                 stream (telemetry_welcome / telemetry_quiz)
  welcome_decoy_active / _armed  before.welcome (decoy split)
  dotbi_variant / dotbi_template_vars / dotbi_retry_message / dotbi_passed
                                 before.DotBiGate (retry + variant log)
  tick_form_fields / tick_error / ai_agree_field
                                 before.TabMonitorAgree, before.ConfirmProlificID,
                                 before.Player (the AI tick)

NEVER RAISES into a page.
"""
import json

from aidetection import (agentmarker, aitick, attest, decoy, dotbi_retry, inputtrace,
                         screenrec, triggers)

DQ_CAUSE = agentmarker.DQ_CAUSE

# The Prolific code a participant removed by the marker rule (-9) carries back.
# The template's existing bot-detection return code: an asked-to-return code,
# not a DQ code (the Experts study made the same choice). Guarded at launch by
# settings._prelaunch_problems already (it is in the prolific branch's list).
return_code_key = 'prolific_bot_return_code'


def js_vars(player, ejects):
    """js_vars pieces for this monitored page: {} when every module is off.
    SCREENREC (the screen recorder's config: what it records, what the tab
    and marker triggers may show here)."""
    out = {}
    try:
        out.update(screenrec.js_vars(player, 'eject' if ejects else 'outro'))
    except Exception:
        pass
    try:
        out.update(inputtrace.js_vars(player, (out.get('SCREENREC') or {}).get('load')))
    except Exception:
        pass
    return out


def removed(participant):
    """True once an aidetection module removed this participant (today: the
    AI-panel marker rule, exit -9). Never raises."""
    return agentmarker.is_disqualified(participant)


def install_routes():
    """The screen recorder's and the input tracer's beacon routes (the
    tracer's install also keeps the two old page watch / page trace routes,
    one release). Never raises."""
    out = screenrec.install_beacon_route_or_note()
    inputtrace.install_beacon_route_or_note()
    return out


# ---- every page: context and POST (iteration 2) ------------------------------

def before_live(player, data):
    """THE live_method of every `before` page: the shared live channel only
    (screenrec, inputtrace, and the old types; each handler checks its own switch).
    The browser has a socket to it only while before_live_on (page_context);
    off, the page renders no live.js, as before."""
    try:
        from core import livechannel
        handled, reply = livechannel.dispatch(player, data)
        return reply if handled else None
    except Exception:
        return None


def before_live_on(page):
    """Does this `before` page open its live socket? Only while a recorder
    that reports over it is on: the input tracer on every page (input_tracer,
    or the old page_watch / page_trace keys), or the pre-agreement marker
    watch. Never on the screen-out page (an ending)."""
    try:
        config = page.session.config
        from core import common
        if common.is_screened_out(page.participant):
            return False
        return inputtrace.before_socket(config) or agentmarker.pre_agreement_on(config)
    except Exception:
        return False


def _read(participant):
    try:
        v = participant._vars
        if v is not None:
            return v
    except Exception:
        pass
    return participant.vars


def page_context(page, context):
    """get_context_data hook (core/devicelock.DeviceLockedPage, i.e. every page
    after consent, plus before.startpage and before.welcome). Returns the
    context, changed only by switched-on modules (and the attestation vars,
    'hidden' by default, read only by the decision buttons). Never raises."""
    try:
        config = page.session.config
        name = type(page).__name__
        # attestation buttons (attest.py)
        try:
            context.update(attest.template_vars(config, name))
        except Exception:
            pass
        # the AI tick (aitick.py): this page carries it?
        try:
            context['ai_notice_tick_here'] = aitick.tick_here(page.player, name)
        except Exception:
            context['ai_notice_tick_here'] = False
        # ai_notice_shown: written once, read without dirtying the row
        # (oTree's participant.vars marks the row changed on every access)
        try:
            from core import common
            if common.cfg(config, 'ai_notice'):
                part = page.participant
                if not _read(part).get('ai_notice_shown'):
                    part.ai_notice_shown = True
        except Exception:
            pass
        # the `before` pages' live socket: only while a recorder uses it
        if getattr(type(page), 'live_method', None) is before_live:
            on = before_live_on(page)
            context['has_live_method'] = on
            extra = {}
            # the screen recorder runs on the `before` pages with or without
            # their socket (form + beacon carry it when there is none)
            extra.update(screenrec.js_vars(page.player, 'before'))
            extra.update(inputtrace.js_vars(page.player, (extra.get('SCREENREC') or {}).get('load')))
            if extra:
                from otree.common2 import json_dumps
                try:
                    base = json.loads(context.get('js_vars') or '{}') or {}
                except Exception:
                    base = {}
                if isinstance(base, dict):
                    base.update(extra)
                    context['js_vars'] = json_dumps(base)
        # screenrec.js is loaded only where the server configured it
        # (aidetection/html/assets.html reads this)
        context['screenrec_on'] = '"SCREENREC"' in str(context.get('js_vars') or '')
        context['inputtrace_on'] = '"INPUTTRACE"' in str(context.get('js_vars') or '')
    except Exception:
        pass
    return context


def page_post(page):
    """post() hook: store the screen recorder's and the input tracer's unsent
    batches that rode this POST (and, one release, what an old cached page
    posts), BEFORE oTree handles the form. Never raises."""
    try:
        screenrec.store_post(page)
    except Exception:
        pass
    try:
        inputtrace.store_post(page)
    except Exception:
        pass
    try:
        inputtrace.legacy_store_post(page)
    except Exception:
        pass


# ---- the focus trace from the stream (screenrec.py) ---------------------------

def focus_trace(player):
    """main.GameStart.before_next_page (telemetry_focus_trace on): the
    passive focus trace of this task page, derived from the stream of the
    load that submitted (screenrec.focus_trace: the old focus_trace.js rules)
    into main.Player.focus_trace_departures / _unfocused_ms. Left blank when
    no event of the page arrived (no JavaScript), as the old hidden inputs
    were. Never raises."""
    try:
        dep, ms = screenrec.focus_trace_for_page(player)
        if dep is not None:
            player.focus_trace_departures = min(int(dep), 10_000)
            player.focus_trace_unfocused_ms = float(ms)
    except Exception:
        pass


# ---- the behaviour capture from the stream (inputtrace.py) ---------------------

def telemetry(player, page_name):
    """before.welcome / intro.quiz before_next_page (telemetry_behaviour_capture
    on): the behaviour-capture blob of the load that submitted, derived from
    the input tracer's stream (inputtrace.telemetry_blob: the old
    telemetry_capture.js JSON, key for key), written into the page's Player
    field (telemetry_welcome / telemetry_quiz) and returned for the caller's
    participant copy. '' when no event of the page arrived (no JavaScript:
    "not measured", as the old hidden input was). Never raises."""
    try:
        blob = inputtrace.telemetry_for_page(player, page_name)
        setattr(player, inputtrace.TELEMETRY_PAGES[page_name], blob)
        return blob
    except Exception:
        return ''


# ---- the tab trigger (triggers.py) ---------------------------------------------

def tab_agreement_skipped(player):
    """before.TabMonitorAgree.is_displayed: False in the lab (nothing is armed
    there, so there is nothing to agree to; triggers.tab_agreement_skipped)."""
    try:
        return triggers.tab_agreement_skipped(player.session.config)
    except Exception:
        return False


# ---- welcome decoy split (decoy.py) ------------------------------------------

def welcome_decoy_active(player):
    return decoy.active(player)


def welcome_decoy_armed(player):
    return decoy.armed(player)


# ---- DOT-BI retry (dotbi_retry.py) -------------------------------------------

def dotbi_variant(player):
    return dotbi_retry.variant(player)


def dotbi_template_vars(player):
    return dotbi_retry.template_vars(player)


def dotbi_retry_message(player, values):
    return dotbi_retry.retry_message(player, values)


def dotbi_passed(player, answer):
    return dotbi_retry.passed(player, answer)


# ---- the AI tick (aitick.py) -------------------------------------------------

def tick_form_fields(player, page_name):
    return aitick.form_fields(player, page_name)


def tick_error(player, values, page_name):
    return aitick.error(player, values, page_name)


def ai_agree_field():
    return aitick.player_field()
