"""THE HOOK FUNCTIONS: what the one-line hooks in core/ and outro/ call.

Every place where aidetection plugs into the template calls ONE function here,
so the template files carry one line each and every decision stays in this
folder. Importing this module registers the live message types
('agent_marker', 'pagewatch') on core/livechannel.py; core/common.py imports
it, so every worker process has them.

All OFF by default: with the session-config switches at their defaults every
function here returns the value that changes nothing ({} / False / '').

  js_vars(player, ejects)   core/common.monitor_js_vars / _outro
  removed(participant)      core/common.removed_from_study, outro.dq_cause
  DQ_CAUSE                  outro.dq_cause value, outro/Ended.html branch
  return_code_key           outro.completion_link
  install_routes()          outro/__init__.py, next to /health

NEVER RAISES into a page.
"""
from aidetection import agentmarker, pagewatch

DQ_CAUSE = agentmarker.DQ_CAUSE

# The Prolific code a participant removed by the marker rule (-9) carries back.
# The template's existing bot-detection return code: an asked-to-return code,
# not a DQ code (the Experts study made the same choice). Guarded at launch by
# settings._prelaunch_problems already (it is in the prolific branch's list).
return_code_key = 'prolific_bot_return_code'


def js_vars(player, ejects):
    """js_vars pieces for this monitored page: {} when every module is off."""
    try:
        return dict(agentmarker.js_vars(player, ejects))
    except Exception:
        return {}


def removed(participant):
    """True once an aidetection module removed this participant (today: the
    AI-panel marker rule, exit -9). Never raises."""
    return agentmarker.is_disqualified(participant)


def install_routes():
    """The page watch's beacon route. Never raises."""
    return pagewatch.install_beacon_route_or_note()
