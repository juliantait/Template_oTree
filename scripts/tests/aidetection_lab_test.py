"""THE LAB RULE (the trigger engine's lab cap, aidetection/triggers.py since the
screen recorder; was aidetection/labrecord.py. Julian 2026-12-07: "in the lab
everything is record only"): in a lab session every monitor runs, RECORDS
ONLY, and is invisible to the participant. Enforced in code, so a
misconfigured lab session still cannot warn, remove or tell anyone anything.

Boots oTree in-process in PRODUCTION mode (the iteration-1 harness,
scripts/tests/aidetection_test.py) and drives real pages: GET/POST through
oTree's ASGI app, the page's own live websocket for browser messages.

  A  the lab profile resolves the record-only setup explicitly (tab monitor on,
     focus trace on, LAB_RECORD); the prolific profile is unchanged; the lab
     does NOT go through the tab_record_only tester switch.
  B  the pure rule in triggers.py (levels after the lab cap, tick,
     enforcing_problems).
  C  scripts/prelaunch_check.py: the lab rule is "the tab monitor may not
     ENFORCE in the lab", no longer "may not be on"; it fails if the rule is
     broken and on quiz_comprehension_dq as before.
  D  a lab session as shipped: the page order is unchanged (no agreement
     page); every page carries the hidden note and no visible AI text; the
     `before` pages carry the socket and a record-only watcher; the monitored
     pages run the tab trigger unarmed at 'record' (no overlay, no modal);
     hidden-tab departures past the maximum are
     recorded in tab_observed_*, nobody removed, flag 'observed'.
  E  a MISCONFIGURED lab session (ai_agent_marker 'exclude' / 'warn',
     ai_notice_tick on): the watcher runs in 'record', showings are recorded,
     nobody removed, the tick never renders.
  F  PAIRED PRESENCE: the same misconfiguration on a prolific session still
     warns / removes, shows the agreement page and the tick.

Run:  python scripts/tests/aidetection_lab_test.py       (no server needed)
Exit 0 = all checks passed.
"""
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)

import aidetection_test as base  # noqa: E402  (boots oTree in-process)
from aidetection_test import (DESKTOP, check, js_vars, marker, path_of, page_name_of,  # noqa: E402
                              payload_for, pv, section, send, socket_url)

import settings  # noqa: E402
from aidetection import config as dcfg  # noqa: E402
from aidetection import triggers  # noqa: E402

sys.path.insert(0, os.path.dirname(_TESTS_DIR))   # scripts/ (prelaunch_check)
import prelaunch_check  # noqa: E402

ot = base.ot
BEFORE = ('startpage', 'welcome', 'ConfirmProlificID', 'TabMonitorAgree', 'DotBiGate')
VISIBLE_AI = ('id="ai_notice_visible"', 'name="ai_agree"', 'id="tabmon-overlay"',
              'id="tabmon-modal"')


def lab_session(n=1, **fields):
    s = ot.create_session('lab', num_participants=n, modified_session_config_fields=fields)
    return s, ot.participant_codes(s)


def prolific_session(n=1, **fields):
    s = ot.create_session('prolific', num_participants=n,
                          modified_session_config_fields={'bot_detection': False, **fields})
    return s, ot.participant_codes(s)


def walk(client, code, target, max_steps=60):
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    seen = []
    for _ in range(max_steps):
        page = page_name_of(path_of(resp))
        if page is None or resp.status_code >= 500:
            return resp, seen
        seen.append((page, resp.text))
        if page == target or page in ('Results', 'Ended', 'NeutralReturn'):
            return resp, seen
        resp = client.post(path_of(resp), data=payload_for(page), allow_redirects=True, headers=DESKTOP)
    return resp, seen


def cfg_named(name):
    return next(c for c in settings.SESSION_CONFIGS if c['name'] == name)


def test_config():
    section('A. the lab profile: record-only, explicit; prolific unchanged; not the tester switch')
    lab = cfg_named('lab')
    want = dict(tab_monitor=True, telemetry_focus_trace=True, ai_agent_marker='record',
                ai_agent_marker_pre_agreement=True, page_watch=True, page_trace=True,
                ai_notice=True, ai_attest_buttons='hidden', ai_notice_tick=False,
                ai_self_report=False, dotbi_retry=False, screen_recorder=True)
    got = {k: lab.get(k) for k in want}
    check(got == want, f'the lab config carries every record-only value explicitly ({got})')
    check(lab.get('quiz_comprehension_dq') is False and not lab.get('bot_detection'),
          'the lab still has no comprehension DQ and no bot ejectors')
    check('tab_record_only' not in lab, 'the lab does not set the tab_record_only tester switch')
    sw = next(t for t in settings.TESTER_SWITCHES if t['key'] == 'tab_record_only')
    check('lab' not in settings._tester_switch_configs(sw),
          'the tab_record_only tester switch is not tripped by the lab (no waiver needed)')
    pro = cfg_named('prolific')
    # every detection key at its default, but the screen recorder and the
    # input tracer, which both profiles switch on (2026-12-07)
    check(pro.get('input_tracer') is True and pro.get('screen_recorder') is True,
          'prolific: the screen recorder and the input tracer on (every page, record-only)')
    defaults = {k: v for k, v in dcfg.flat_defaults().items() if k not in ('screen_recorder', 'input_tracer')}
    pro_det = {k: pro.get(k, settings.SESSION_CONFIG_DEFAULTS.get(k)) for k in defaults}
    check(pro_det == defaults,
          f'prolific: every detection key still at its default ({[k for k in defaults if pro_det[k] != defaults[k]]})')
    check(pro.get('screen_recorder') is True and lab.get('screen_recorder') is True,
          'both profiles switch the screen recorder on')
    check(pro.get('tab_monitor') is True and pro.get('telemetry_focus_trace') is True,
          'prolific: tab monitor and focus trace on, as before')
    check(set(dcfg.LAB_RECORD) <= set(dcfg.flat_defaults()), 'LAB_RECORD names only detection keys')


def test_pure():
    section('B. the pure rule (triggers.py)')
    lab, pro = {'recruitment': 'lab'}, {'recruitment': 'prolific'}
    check(triggers.is_lab(lab) and not triggers.is_lab(pro) and not triggers.is_lab({}),
          'is_lab reads recruitment raw (missing = not lab)')
    modes = ('off', 'record', 'warn', 'remove', 'exclude')
    check([triggers.levels(dict(lab, ai_agent_marker=m))['ai_marker'] for m in modes]
          == ['off', 'record', 'record', 'record', 'record'], "lab: 'warn' / 'remove' / 'exclude' read as 'record'")
    check([triggers.levels(dict(pro, ai_agent_marker=m))['ai_marker'] for m in modes]
          == ['off', 'record', 'warn', 'remove', 'remove'], "prolific: levels unchanged ('exclude' = remove)")
    check(not triggers.tick_allowed(lab) and triggers.tick_allowed(pro), 'the tick is Prolific-only')
    bad = dict(recruitment='lab', tab_monitor=True, ai_agent_marker='exclude', ai_notice_tick=True,
               trigger_tab='remove')
    check(triggers.enforcing_problems(bad) == [],
          'a misconfigured lab config: the rule still holds (nothing can enforce)')
    check(triggers.levels(dict(pro, tab_monitor=True))['tab'] == 'remove'
          and triggers.levels(dict(pro, tab_monitor=True, tab_record_only=True))['tab'] == 'record',
          'prolific: the tab monitor enforces unless tab_record_only (paired presence)')


def test_prelaunch():
    section('C. prelaunch_check: "may not ENFORCE in the lab", not "may not be on"')
    probs = prelaunch_check.lab_module_problems()
    check(probs == [], f'the shipped lab configs (tab monitor ON) pass ({probs})')
    real = triggers.cap, triggers.tab_agreement_skipped
    try:   # the rule broken: no lab cap, and the agreement page shown
        triggers.cap = lambda level, top: level
        triggers.tab_agreement_skipped = lambda config: False
        probs = prelaunch_check.lab_module_problems()
    finally:
        triggers.cap, triggers.tab_agreement_skipped = real
    names = sorted({p[0] for p in probs})
    check(any("'lab'" in n for n in names) and any('ENFORCE' in str(p[1]) for p in probs),
          f'with the lab rule broken, the lab config fails the check ({names})')
    saved = list(settings.SESSION_CONFIGS)
    try:
        settings.SESSION_CONFIGS.append(dict(cfg_named('lab'), name='lab_dq', quiz_comprehension_dq=True,
                                             ai_agent_marker='exclude', ai_notice_tick=True))
        probs = prelaunch_check.lab_module_problems()
    finally:
        settings.SESSION_CONFIGS[:] = saved
    labels = [p[0] for p in probs]
    check(labels == ["config 'lab_dq' quiz_comprehension_dq (lab session)"],
          f'quiz_comprehension_dq still fails in the lab; exclude + tick do not (enforced in code) ({labels})')


def test_lab_shipped(client):
    section('D. a lab session as shipped: unchanged pages, every recorder on, invisible')
    s, codes = lab_session(1)
    code = codes[0]
    resp, seen = walk(client, code, 'instructing')
    pages = [p for p, _ in seen]
    check(pages == ['startpage', 'welcome', 'instructing'],
          f'page order unchanged: no agreement page in the lab ({pages})')
    for page, html in seen:
        check('id="ai_notice_note"' in html and 'class="ai-notice-sr"' in html,
              f'{page}: the hidden AI note (visually hidden class)')
        check(not any(v in html for v in VISIBLE_AI), f'{page}: no visible AI statement, tick, overlay or modal')
    for page, html in seen[:-1]:
        jv = base.am(html)
        check(socket_url(html) and jv.get('level') == 'record' and jv.get('ui') is False
              and 'aidetection/inputtrace.js' in html and (js_vars(html).get('INPUTTRACE') or {}).get('load'),
              f'{page}: socket, record-only watcher, the input tracer (page trace + page watch since iteration 4)')
    html = resp.text
    sr = js_vars(html).get('SCREENREC') or {}
    tm = (sr.get('trig') or {}).get('tab') or {}
    check(tm.get('level') == 'record' and tm.get('ui') is False and tm.get('mon') is True
          and 'aidetection/screenrec.js' in html and 'global/js/tab_monitor.js' not in html,
          f'instructing: tab trigger unarmed, record-only, no UI ({tm})')
    check(base.am(html).get('level') == 'record', 'instructing: watcher in record mode')
    url = socket_url(html)
    mx = int(tm.get('max') or 2)
    for i in range(mx + 1):
        send(client, url, {'type': 'screenrec', 'pi': sr.get('pi'), 'load': sr.get('load'), 'seq': i + 1,
                           'ev': [[5000 * (i + 1), 'D', f'lab-{i}', 4000, 'h', i + 1]]}, timeout=0.7)
    v = pv(code)
    check(v.get('exit_code') == 0 and not v.get('tab_monitor_disqualified'),
          f'{mx + 1} focus losses: nobody removed (exit {v.get("exit_code")})')
    check(v.get('tab_observed_count') == mx + 1 and int(v.get('tab_monitor_focus_loss_count') or 0) == 0
          and len(v.get('tab_observed_log') or []) == mx + 1,
          f'recorded in tab_observed_count / _log, not the removal counter ({v.get("tab_observed_count")})')
    check(v.get('tab_monitor_flag') == 'observed' and 'instructing' in str(v.get('tab_monitor_where')),
          f'flag observed, where names the page ({v.get("tab_monitor_flag")}, {v.get("tab_monitor_where")})')
    r = send(client, url, marker('lab-m1', idx=sr.get('pi')))
    r2 = send(client, url, marker('lab-m2', idx=sr.get('pi')))
    v = pv(code)
    check(r and r.get('action') == 'recorded' and r2 and r2.get('action') == 'recorded'
          and v.get('exit_code') == 0 and not v.get('agent_marker_disqualified'),
          f'AI-panel showings on a monitored lab page: recorded, nobody removed ({r}, {r2})')
    check(all(e.get('mode') == 'record' for e in v.get('agent_marker_log') or []),
          'the marker log says record')


def test_lab_misconfigured(client):
    section('E. a MISCONFIGURED lab session (exclude / warn, tick on): still record only')
    for mode in ('exclude', 'warn'):
        s, codes = lab_session(1, ai_agent_marker=mode, ai_notice_tick=True, ai_notice=True)
        code = codes[0]
        resp, seen = walk(client, code, 'instructing')
        pages = [p for p, _ in seen]
        check(pages == ['startpage', 'welcome', 'instructing'], f'{mode}: no agreement page ({pages})')
        check(not any('name="ai_agree"' in h or 'id="ai_notice_visible"' in h for _, h in seen),
              f'{mode}: the AI tick never renders in the lab')
        jv = base.am(resp.text)
        check(jv.get('level') == 'record', f"{mode}: the monitored page's watcher runs in 'record' ({jv.get('level')})")
        url, idx = socket_url(resp.text), jv.get('page_index')
        replies = [send(client, url, marker(f'{mode}-{i}', idx=idx)) for i in range(3)]
        v = pv(code)
        check(all(r and r.get('action') == 'recorded' for r in replies)
              and v.get('exit_code') == 0 and not v.get('agent_marker_disqualified'),
              f'{mode}: 3 distinct showings recorded, nobody removed ({[r and r.get("action") for r in replies]})')
        check(all(e.get('mode') == 'record' for e in v.get('agent_marker_log') or []),
              f'{mode}: logged as record')
    s, codes = lab_session(1, tab_record_only=False)
    resp, _ = walk(client, codes[0], 'instructing')
    check((((js_vars(resp.text).get('SCREENREC') or {}).get('trig') or {}).get('tab') or {}).get('ui') is False,
          'tab_record_only explicitly False in the lab: the monitor still records only')


def test_prolific_paired(client):
    section('F. paired presence: the same switches on PROLIFIC still enforce and show')
    s, codes = prolific_session(1, tab_monitor=True, ai_agent_marker='exclude', ai_notice=True,
                                ai_notice_tick=True)
    code = codes[0]
    resp, seen = walk(client, code, 'TabMonitorAgree')
    check(page_name_of(path_of(resp)) == 'TabMonitorAgree' and 'name="ai_agree"' in resp.text,
          'prolific: the agreement page is shown and carries the tick')
    resp = client.post(path_of(resp), data={'ai_agree': 'True'}, allow_redirects=True, headers=DESKTOP)
    check(page_name_of(path_of(resp)) == 'instructing', f'on to instructing ({page_name_of(path_of(resp))})')
    tab = ((js_vars(resp.text).get('SCREENREC') or {}).get('trig') or {}).get('tab') or {}
    check(tab.get('ui') is True and tab.get('level') == 'remove',
          f'prolific: the monitor ejects, armed through the agreement ({tab})')
    am = base.am(resp.text)
    check(am.get('level') == 'remove' and am.get('max') == 1, f"prolific: 'exclude' applies ({am})")
    r = send(client, socket_url(resp.text), marker('pro-1', idx=am.get('page_index')))
    check(r and r.get('action') == 'disqualified' and pv(code).get('exit_code') == -9,
          f'prolific: the first showing removes (-9) ({r})')


def main():
    client = ot.client()
    test_config()
    test_pure()
    test_prelaunch()
    for fn in (test_lab_shipped, test_lab_misconfigured, test_prolific_paired):
        try:
            fn(client)
        except Exception as exc:            # a crash is a failure of that section, not the run
            import traceback
            traceback.print_exc()
            check(False, f'{fn.__name__} crashed: {type(exc).__name__}: {exc}')
    section('SUMMARY')
    if base._failures:
        print(f'  {len(base._failures)} CHECK(S) FAILED:')
        for f in base._failures:
            print(f'    - {f}')
        return 1
    print('  all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
