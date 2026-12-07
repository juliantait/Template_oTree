"""TAB MONITOR RECORD-ONLY SWITCH (ported from the Experts study,
aidetect.tab_record_only / tab_live / tab_vars, 2026-11-27; template port
2026-12-07, iteration 2).

Session config `tab_record_only` (default False = the template unchanged). True
for runs of our own AI agents: an AI browser extension whose side panel takes
window focus (Claude in Chrome) would otherwise be warned and removed by the
tab monitor mid-study, and the run would end before it shows anything.

ON, on every ENFORCING monitored page (intro, main):
  * the browser is told the page does not eject (TAB_MONITOR_CONFIG.ejects
    False): no red overlay, no warning modal (common.monitor_js_vars);
  * a focus loss is deduped as usual and RECORDED here, in its own fields:
    tab_observed_count and tab_observed_log [{page, app, round, page_index, ts}];
    never in tab_monitor_focus_loss_count (that column means "counted toward
    removal"), never a removal, never an exit code;
  * the reader-facing pair says so: tab_monitor_flag 'observed' (seen, not
    warned) and tab_monitor_where gains 'task' (common.derive_tab_monitor_*).
The outro is record-only anyway and is untouched. Off: none of this runs and
the two fields stay blank.

THE LAB (labrecord.py, Julian 2026-12-07: "in the lab everything is record
only"). A lab session with `tab_monitor` on runs exactly this record-only
path WITHOUT the tester switch: `on` is True for it, the agreement page is
skipped (`agreement_skipped`, before.TabMonitorAgree.is_displayed), and the
browser is told to arm without an agreement (`js_vars`: TAB_MONITOR_ARMED,
read by tab_monitor.js, which otherwise arms only after "I agree"). The
`tab_record_only` key stays a Prolific tester switch with its ALLOW_* waiver;
the lab path never reads it and never needs the waiver.

Never raises (False / None on error: the monitor's own behaviour applies).
"""
import time

KEY = 'tab_record_only'
COUNT_FIELD = 'tab_observed_count'
LOG_FIELD = 'tab_observed_log'
_LOG_MAX = 200


def on(player):
    """Enforcing pages record only: the tester switch, or a lab session."""
    try:
        from core import common
        from aidetection import labrecord
        config = player.session.config
        return bool(common.cfg(config, KEY)) or labrecord.tab_record(config)
    except Exception:
        return False


def agreement_skipped(player):
    """The tab-monitor agreement page is not shown (a lab session)."""
    try:
        from aidetection import labrecord
        return labrecord.tab_agreement_skipped(player.session.config)
    except Exception:
        return False


ARMED_KEY = 'TAB_MONITOR_ARMED'


def js_vars(player):
    """{'TAB_MONITOR_ARMED': True} on a monitored page of a lab session with
    the monitor on (there is no agreement page to arm it), else {}."""
    try:
        config = player.session.config
        if config.get('tab_monitor') and agreement_skipped(player):
            return {ARMED_KEY: True}
    except Exception:
        pass
    return {}


def observed(pvars):
    """Any record-only observation on an enforcing page (pure: a vars-like
    mapping, an exported row, a fixture)."""
    try:
        return int(pvars.get(COUNT_FIELD) or 0) > 0
    except Exception:
        return False


def observe(player, data):
    """Record one (already deduped) focus loss. Never removes; no reply."""
    try:
        from core import common, livechannel
        part = player.participant
        part.tab_observed_count = int(part.vars.get(COUNT_FIELD) or 0) + 1
        log = list(part.vars.get(LOG_FIELD) or [])
        log.append(dict(page=str(part._current_page_name or '')[:60],
                        app=str(part._current_app_name or '')[:20],
                        round=getattr(player, 'round_number', None),
                        page_index=livechannel.current_index(player),
                        ts=int(time.time())))
        if len(log) > _LOG_MAX:
            log = log[:1] + log[-(_LOG_MAX - 1):]
        part.tab_observed_log = log
        common.refresh_tab_monitor_flag(part)
    except Exception:
        pass
    return None

