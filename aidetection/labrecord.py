"""THE LAB RULE: in the lab every monitor runs, RECORDS ONLY, and is invisible
to the participant (Julian, 2026-12-07: "in the lab everything is record
only"; .claude/decisions/screening_and_integrity.md).

WHY. The lab is where we learn how often HUMANS trip the detectors (false
positives): a seated, paid participant with an experimenter in the room is
never warned, never removed and never told anything. So in the lab:

  * the tab monitor runs without its agreement page (before.TabMonitorAgree is
    not shown) and records only: focus losses land in tab_observed_count /
    tab_observed_log through the tab_record_only machinery (tabrecord.py), the
    browser is told the page does not eject (no overlay, no warning modal),
    nobody is removed. This is NOT the `tab_record_only` tester switch (that
    stays a Prolific AI-test switch with its ALLOW_* waiver); it is the
    normal lab setup;
  * the AI-panel marker rule: 'warn' / 'exclude' are read as 'record'
    (agentmarker.mode_of), so no overlay and nobody removed;
  * the AI tick is Prolific-only: it never renders in the lab, even switched
    on (aitick.tick_on; a RUNTIME GUARD rather than a boot check, so a lab
    session created with it on through the admin's editable fields is covered
    too, not only the configs in settings.py).

ENFORCED IN CODE, not only in the lab profile: a misconfigured lab session
(warn / exclude, the tick, tab_record_only off) still cannot warn, remove or
tell a participant anything. scripts/prelaunch_check.py asks
`enforcing_problems` of every lab config, so a launch fails if this rule ever
stops holding.

WHAT IS A LAB SESSION: the session config's `recruitment` is 'lab' (resolved
into every config at import, settings.resolve_recruitment_profile; oTree
merges SESSION_CONFIG_DEFAULTS, whose value is the default study type, under
every session). Read RAW, never through common.cfg: the rule must not invent
a study type.

Import-free (no oTree, no core) so prelaunch_check.py and settings.py can use
it. Every function takes a plain mapping and never raises.
"""

ENFORCING_MARKER_MODES = ('warn', 'exclude')


def is_lab(config):
    """True for a lab session config (a mapping). Never raises."""
    try:
        return str(config.get('recruitment') or '').strip().lower() == 'lab'
    except Exception:
        return False


def marker_mode(mode, config):
    """The AI-panel marker mode that applies: 'record' for 'warn' /
    'exclude' in the lab, else `mode` unchanged."""
    if mode in ENFORCING_MARKER_MODES and is_lab(config):
        return 'record'
    return mode


def tab_record(config):
    """The tab monitor records only (never enforces) for this session because
    it is a lab session. The `tab_record_only` tester switch is separate
    (tabrecord.on reads both)."""
    return is_lab(config)


def tab_agreement_skipped(config):
    """before.TabMonitorAgree is not shown: in the lab the monitor records
    without an agreement (the participant sees exactly what they saw before
    it ran)."""
    return is_lab(config)


def tick_allowed(config):
    """The AI tick may render (Prolific only)."""
    return not is_lab(config)


def tab_enforces(config):
    """Pure: would the tab monitor ENFORCE (warn / remove) in this effective
    config? Mirrors the runtime decision (tabrecord.on + the tab_monitor
    flag)."""
    try:
        return (bool(config.get('tab_monitor')) and not tab_record(config)
                and not bool(config.get('tab_record_only')))
    except Exception:
        return True


def enforcing_problems(config):
    """For a LAB effective config: every way a monitor could still warn,
    remove or show something, as short strings ([] = the rule holds). Called
    by scripts/prelaunch_check.py. Fails closed (a problem) on error."""
    try:
        if not is_lab(config):
            return []
        out = []
        if tab_enforces(config):
            out.append('tab_monitor would ENFORCE (warn / remove)')
        mode = str(config.get('ai_agent_marker') or 'off').strip().lower()
        if marker_mode(mode, config) in ENFORCING_MARKER_MODES:
            out.append(f'ai_agent_marker {mode!r} would warn / remove')
        if config.get('ai_notice_tick') and tick_allowed(config):
            out.append('ai_notice_tick would render the visible AI tick')
        if config.get('tab_monitor') and not tab_agreement_skipped(config):
            out.append('the tab-monitor agreement page would be shown')
        return out
    except Exception as exc:
        return [f'the lab rule could not be checked ({type(exc).__name__})']
