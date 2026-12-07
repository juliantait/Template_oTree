"""THE HOOK FUNCTIONS: what the one-line hooks in core/, the apps and the
templates call.

Every place where aidetection plugs into the template calls ONE function here,
so the template files carry one line each and every decision stays in this
folder. Importing this module registers the live message types
('agent_marker', 'pagewatch', 'pagetrace') on core/livechannel.py;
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
  tab_record_only / tab_observe / tab_observed
                                 core/common.py tab monitor (record-only switch;
                                 also every lab session, labrecord.py)
  tab_agreement_skipped          before.TabMonitorAgree.is_displayed (lab: no
                                 agreement page, the monitor records only)
  welcome_decoy_active / _armed  before.welcome (decoy split)
  dotbi_variant / dotbi_template_vars / dotbi_retry_message / dotbi_passed
                                 before.DotBiGate (retry + variant log)
  tick_form_fields / tick_error / ai_agree_field
                                 before.TabMonitorAgree, before.ConfirmProlificID,
                                 before.Player (the AI tick)

NEVER RAISES into a page.
"""
import json

from aidetection import (agentmarker, aitick, attest, decoy, dotbi_retry, pagetrace,
                         pagewatch, tabrecord)

DQ_CAUSE = agentmarker.DQ_CAUSE

# The Prolific code a participant removed by the marker rule (-9) carries back.
# The template's existing bot-detection return code: an asked-to-return code,
# not a DQ code (the Experts study made the same choice). Guarded at launch by
# settings._prelaunch_problems already (it is in the prolific branch's list).
return_code_key = 'prolific_bot_return_code'


def js_vars(player, ejects):
    """js_vars pieces for this monitored page: {} when every module is off.
    Plus TAB_MONITOR_ARMED in the lab (tabrecord.js_vars: no agreement page
    to arm the record-only monitor)."""
    out = {}
    try:
        out.update(agentmarker.js_vars(player, ejects))
    except Exception:
        pass
    try:
        out.update(tabrecord.js_vars(player))
    except Exception:
        pass
    return out


def removed(participant):
    """True once an aidetection module removed this participant (today: the
    AI-panel marker rule, exit -9). Never raises."""
    return agentmarker.is_disqualified(participant)


def install_routes():
    """The page watch's and the page trace's beacon routes. Never raises."""
    out = pagewatch.install_beacon_route_or_note()
    pagetrace.install_beacon_route_or_note()
    return out


# ---- every page: context and POST (iteration 2) ------------------------------

def before_live(player, data):
    """THE live_method of every `before` page: the shared live channel only
    (agent_marker, pagewatch, pagetrace; each handler checks its own switch).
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
    that reports over it is on: page watch, page trace, or the pre-agreement
    marker watch. Never on the screen-out page (an ending)."""
    try:
        config = page.session.config
        from core import common
        if common.is_screened_out(page.participant):
            return False
        return (pagewatch.enabled_for_session(page.session)
                or pagetrace.enabled_for_session(page.session)
                or agentmarker.pre_agreement_on(config))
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
            if on:
                extra = agentmarker.js_vars_before(page.player)
                if extra:
                    from otree.common2 import json_dumps
                    try:
                        base = json.loads(context.get('js_vars') or '{}') or {}
                    except Exception:
                        base = {}
                    if isinstance(base, dict):
                        base.update(extra)
                        context['js_vars'] = json_dumps(base)
    except Exception:
        pass
    return context


def page_post(page):
    """post() hook: store the final page-watch / page-trace snapshot that
    rode this POST, BEFORE oTree handles the form. Never raises."""
    try:
        pagewatch.store_from_post(page)
    except Exception:
        pass
    try:
        pagetrace.store_from_post(page)
    except Exception:
        pass


# ---- tab_record_only (tabrecord.py) ------------------------------------------

def tab_record_only(player):
    return tabrecord.on(player)


def tab_observe(player, data):
    return tabrecord.observe(player, data)


def tab_observed(pvars):
    return tabrecord.observed(pvars)


def tab_agreement_skipped(player):
    """before.TabMonitorAgree.is_displayed: False in the lab (labrecord.py)."""
    return tabrecord.agreement_skipped(player)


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
