#!/usr/bin/env python
"""A session whose config PREDATES the current code must not 500.

WHY THIS EXISTS
---------------
oTree copies the session config onto the Session row when the session is CREATED
and never refreshes it. A parameter you add to `settings.SESSION_CONFIG_DEFAULTS`
in a later deploy therefore does not exist in the config of a session that is
already running. Reading it with square brackets — `player.session.config['x']` —
then raises KeyError, which reaches the participant as an HTTP 500, mid-study,
visible only in the container log. That is not a hypothetical: it took the quiz
page down in the pilot study this template was distilled from, the day after the
parameter was added, and CLAUDE.md's "never `session.config['name']`" rule comes
from it.

No fresh-database test can catch this, because a fresh session always carries
every key. So this test creates a session and DELETES parameters from its stored
config, reproducing a mid-flight participant on a build that predates them.

WHAT IT COVERS
--------------
1. Every shipped config walked end to end with a stripped config: no 5xx, and
   the participant still reaches an ending with the right exit code.
2. The same with the QUIZ FAILED first — the page and code path that actually
   went down in the pilot.
3. Module flags stripped as well as scalars: a missing flag must read as its
   shipped default rather than crashing or silently changing the study.
4. `common.cfg` itself: falls back to the SHIPPED default for a known key, and
   raises a clearly NAMED error for a key nobody ever shipped (so a typo is a
   loud, greppable failure and not a silent None).
5. THE ONE KEY THAT MUST NOT GO THROUGH `cfg` AT ALL: `build_at_creation`. The
   fallback that saves every other parameter would FABRICATE provenance for
   this one — see the final section, which fails if anybody ever routes it
   through the safe accessor.

Run:  python scripts/tests/frozen_config_test.py      (oTree must be importable)
Exit 0 = all checks passed. Boots no server and never touches the real database.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from main_contract import task_page_submits
from otree_inprocess import boot, path_of, page_name_of  # noqa: E402
import bot_walker  # noqa: E402  (solves the armed DOT-BI gate on a prolific walk)

ot = boot(production=True)          # MUST come before any app import

_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


# Parameters a request-path page reads. Everything here is deleted from the
# stored config, which is the state of a session created before the parameter
# existed. KEEP THIS LIST GROWING with the study: a parameter that is never
# stripped here is a parameter whose frozen-config behaviour is untested.
STRIPPED = [
    # payment / display
    'payment_show_up', 'payment_quiz_bonus', 'payment_num_rewarded', 'expected_duration_minutes',
    'real_world_currency_per_point', 'participation_fee',
    # structure
    'num_experimental_rounds',
    # comprehension
    'quiz_comprehension_max_failures', 'quiz_reread', 'quiz_verify', 'quiz_show_wrong',
    # integrity modules and their thresholds
    'tab_monitor', 'quiz_comprehension_dq', 'tab_monitor_max_violations',
    'tab_monitor_threshold_ms', 'tab_monitor_overlay_delay_ms',
    # bot detection: the MODULE flag (missing => off via common.flag, so bucket A
    # simply does not run) and the ARMING off-switch (missing => armed via
    # common.cfg, the safe direction — the ejectors still fire).
    'bot_detection', 'bot_detection_armed',
    # measurement
    'telemetry_passive_capture', 'telemetry_device_capture', 'telemetry_focus_trace',
    'telemetry_behaviour_capture',
    # the input tracer (aidetection iteration 4) and its two compat aliases:
    # missing => off (common.cfg), so no tracer script, no derived field, and
    # the page must not 500 (a lab session created before the key)
    'input_tracer', 'page_watch', 'page_trace',
    'collect_outro_demographics', 'collect_outro_bank_details',
    # consent-page copy switches
    'display_before_show_duration_and_fee',
    # consent mechanics: a frozen session without the key reads it as OFF
    # (common.flag), so the radio is absent and the page must not 500
    'explicit_consent',
    # the launcher's lab session number: export only, no page reads it, and a
    # session without it must still walk
    'lab_session',
    # the screen lock: a session without the key reads it as OFF (css_bundle.html
    # guards with is_defined), so the script is absent and the page must not 500
    'screen_lock',
    # recruitment plumbing
    'prolific_capture_participant_id', 'prolific_completion_redirects', 'prolific_allowed_devices',
    # the device lock after consent: a MODULE flag (common.flag), missing => off
    'prolific_device_lock',
    'prolific_cc_code', 'prolific_noconsent_code', 'prolific_dq_quiz_code',
    'prolific_dq_tab_code', 'prolific_device_code',
    # the two neutral bot-detection return codes (missing => shipped placeholder
    # via common.cfg, exactly like the other completion codes)
    'prolific_bot_return_code', 'prolific_nojs_code',
    # misc
    'pilot_feedback', 'build_static_version',
    # build provenance — stripped because a session created before build
    # stamping existed genuinely lacks it, and because NOTHING in the
    # request path may care (see the raw-read section at the foot of this
    # file for the part that does).
    'build_at_creation',
]

TERMINAL = {'Results', 'Ended'}


def payload_for(page, quiz_answers):
    return {
        'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                    'participant_id_url': ''},
        'ConfirmProlificID': {'participant_id_external': 'frozen-cfg-test'},
        'instructing': {},
        'quiz': dict(quiz_answers),
        'TabMonitorAgree': {},
        # The task pages' names and payloads come from the ONE contract
        # module (scripts/tests/main_contract.py) — a game swap edits it there.
        **task_page_submits(),
        'Demographics': {'age': '30', 'gender': 'Female',
                         'bank': 'NL91ABNA0417164300',
                         'bank_confirmation': 'NL91ABNA0417164300', 'bic': ''},
        'Feedback': {'feedback': ''},
    }.get(page, {})


def drive(client, code, quiz_answers, wrong_quiz=None, max_steps=120):
    """Walk a participant; `wrong_quiz` is posted for the first quiz render."""
    statuses, visited = [], []
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True)
    statuses.append(resp.status_code)
    failed_once = False
    for _ in range(max_steps):
        page = page_name_of(path_of(resp))
        if page is None:
            break
        visited.append(page)
        if page in TERMINAL:
            break
        if page == 'quiz' and wrong_quiz and not failed_once:
            data, failed_once = dict(wrong_quiz), True
        elif page == 'DotBiGate':
            # The DOT-BI gate ships ARMED on the prolific profile (unless the
            # bot_detection flag was among the stripped keys, in which case this
            # page never shows). Solve it so a frozen prolific walk still
            # completes; the answer is computed the server's way from the code.
            data = bot_walker.dotbi_payload(code)
        else:
            data = payload_for(page, quiz_answers)
        try:
            resp = client.post(path_of(resp), data=data, allow_redirects=True)
            statuses.append(resp.status_code)
        except Exception:
            # An old TestClient cannot stream a 500 body; treat any transport
            # exception as the 500 it is, so a regression prints as a clean FAIL.
            statuses.append(500)
            break
    return visited, statuses


def main():
    from intro.quiz_items import QUIZ_ITEMS
    from quiz_answers import CORRECT, WRONG   # one derivation, from the shipped items
    from core import common

    correct = dict(CORRECT)
    first = QUIZ_ITEMS[0]
    wrong = dict(correct, **{first['field']: WRONG[first['field']]})
    client = ot.client()

    for config in ('lab', 'prolific'):
        section(f'{config}: full walk on a FROZEN (stripped) session config')
        session = ot.create_session(config, num_participants=3)
        removed = ot.strip_config_keys(session, STRIPPED)
        check(len(removed) >= 20,
              f'{len(removed)} parameters stripped from the stored config '
              f'(of {len(STRIPPED)} asked for)')
        codes = ot.participant_codes(session)

        visited, statuses = drive(client, codes[0], correct)
        check(all(s < 500 for s in statuses),
              f'no page 5xx across {len(statuses)} requests '
              f'(max status {max(statuses)})')
        check(visited and visited[-1] in TERMINAL,
              f'the participant reached an ending (ended on '
              f'{visited[-1] if visited else None}; path '
              f'{" -> ".join(visited[:6])} …)')
        v = ot.participant_vars(codes[0])
        check(v.get('exit_code') == 1,
              f'exit code 1 (completed) recorded (got {v.get("exit_code")!r})')

        section(f'{config}: the QUIZ FAILURE path on a frozen config')
        # This is the exact shape of the outage: the quiz page reads the
        # comprehension threshold, and that parameter had just been added.
        visited, statuses = drive(client, codes[1], correct, wrong_quiz=wrong)
        check(all(s < 500 for s in statuses),
              f'a wrong quiz submit did not 5xx (max status {max(statuses)})')
        check(visited.count('quiz') >= 2,
              f'the quiz re-rendered after the wrong answer '
              f'({visited.count("quiz")} quiz renders)')
        v = ot.participant_vars(codes[1])
        check((v.get('comprehension_failed_attempts') or 0) >= 1,
              f'the failure was counted (comprehension_failed_attempts='
              f'{v.get("comprehension_failed_attempts")!r})')
        check(visited[-1] in TERMINAL,
              f'and the participant still reached an ending ({visited[-1]})')

    section('prolific: completion codes frozen out — the URL carries the '
            'PLACEHOLDER, never None')
    # Julian, 2026-08-13. A session created before the prolific_*_code keys
    # existed genuinely LACKS them while the current settings look correct, and
    # settings._prelaunch_problems checks the CURRENT config at launch, so it
    # cannot catch this — the wrong URL appears at RUNTIME for that participant.
    # outro.completion_link therefore reads the codes through common.cfg: the
    # frozen session falls back to the shipped REPLACE_* placeholder, so both
    # failure modes ("never set a real code" and "fixed the codes but forgot to
    # recreate the session") present the SAME recognisable symptom. Somebody
    # seeing an unreplaced placeholder in a completion URL knows instantly
    # what it means;
    # '?cc=None' looks like a bug in our own code and tells them nothing.
    # ONLY the code keys are stripped here — prolific_completion_redirects stays
    # on, or the link would (correctly) not render at all.
    import settings as _settings
    session = ot.create_session('prolific', num_participants=1)
    removed = ot.strip_config_keys(
        session,
        ['prolific_cc_code', 'prolific_noconsent_code', 'prolific_dq_quiz_code',
         'prolific_dq_tab_code', 'prolific_device_code'])
    check(sorted(removed) == sorted(
        ['prolific_cc_code', 'prolific_noconsent_code', 'prolific_dq_quiz_code',
         'prolific_dq_tab_code', 'prolific_device_code']),
        f'exactly the three code keys stripped ({sorted(removed)})')
    pcode = ot.participant_codes(session)[0]
    visited, statuses = drive(client, pcode, correct)
    check(all(s < 500 for s in statuses),
          f'no page 5xx with the code keys missing (max status {max(statuses)})')
    if check(bool(visited) and visited[-1] == 'Results',
             f'the participant reached Results (ended on '
             f'{visited[-1] if visited else None})'):
        # Re-fetch the participant's current page (Results) and assert on the
        # RAW HTML — the href is structure, not copy.
        resp = client.get(f'/InitializeParticipant/{pcode}', allow_redirects=True)
        placeholder = _settings.SESSION_CONFIG_DEFAULTS['prolific_cc_code']
        check(f'?cc={placeholder}' in resp.text,
              f'the completion link carries the shipped placeholder '
              f'({placeholder!r}) — the instantly recognisable symptom')
        check('cc=None' not in resp.text,
              "and never the string 'None' (which reads as a bug of ours and "
              'tells the operator nothing)')

    section('common.cfg: shipped default for a known key, NAMED error otherwise')
    check(hasattr(common, 'cfg'),
          'common.cfg exists (the safe accessor CLAUDE.md requires)')
    if hasattr(common, 'cfg'):
        import settings
        for key in ('payment_num_rewarded', 'payment_show_up', 'payment_quiz_bonus'):
            check(common.cfg({}, key) == settings.SESSION_CONFIG_DEFAULTS[key],
                  f'a config missing {key!r} falls back to the SHIPPED value '
                  f'{settings.SESSION_CONFIG_DEFAULTS[key]!r}')
        check(common.cfg({'payment_show_up': 9.5}, 'payment_show_up') == 9.5,
              'a config that HAS the key still wins over the default')
        # The screen-out page is the one page a stranded participant needs, and
        # its way out comes from a parameter added in a later deploy. A session
        # frozen before it existed must still render a working link.
        import settings as _s
        check(_s.SESSION_CONFIG_DEFAULTS['prolific_device_code']
              in common.prolific_screenout_return_url({}),
              'a session frozen before prolific_device_code existed still gets '
              'the shipped URL (the screen-out page cannot be a dead end)')
        check(common.prolific_screenout_return_url({'prolific_device_code': ''}) == '',
              'and a study that deliberately blanks it gets no link, not a broken one')
        try:
            common.cfg({}, 'a_totally_unknown_param')
            check(False, 'an unknown key raises')
        except KeyError as exc:
            check('a_totally_unknown_param' in str(exc),
                  f'an unknown key raises an error that NAMES it ({exc})')

    section('build_at_creation is read RAW — the safe accessor would INVENT '
            'provenance')
    # THE TRAP, AND WHY THIS SECTION EXISTS (Julian, 2026-08-23). `cfg` falls
    # back to the value shipped in SESSION_CONFIG_DEFAULTS, and the shipped
    # value of `build_at_creation` is the build running RIGHT NOW
    # (buildinfo.config_stamp() is evaluated at import). So reading this key
    # through `cfg` would report a session created BEFORE the key existed as
    # having been created on the CURRENT build: a provenance record invented by
    # the very helper that protects every other parameter, and indistinguishable
    # from a true one. `common.build_at_creation` is the raw reader that keeps
    # "absent" meaning absent. THIS CHECK FAILS IF ANYONE EVER ROUTES THE KEY
    # THROUGH cfg — that is its whole job.
    from core import buildinfo
    shipped = settings.SESSION_CONFIG_DEFAULTS['build_at_creation']
    check(isinstance(shipped, dict),
          f'the shipped value is a DICT, so oTree cannot render it as an '
          f'editable text box on the create-session screen (got '
          f'{type(shipped).__name__})')
    check(common.build_at_creation({}) is None,
          'a config MISSING the key reads back None — "created before build '
          'stamping existed", not "created on the current build"')
    # The paired PRESENCE (CLAUDE.md: never assert an absence alone). If the raw
    # read simply returned None for everything, the check above would pass
    # against a reader that does nothing at all.
    present = common.build_at_creation({'build_at_creation': shipped})
    check(present is not None and set(present) == set(shipped),
          f'a config that HAS the key reads back the full stamp '
          f'(got {present!r})')
    check(common.cfg({}, 'build_at_creation') == shipped,
          'meanwhile cfg DOES fall back to the shipped value for that same '
          'missing key — which is exactly what must never happen to this key')
    check(common.cfg({}, 'build_at_creation')
          != common.build_at_creation({}),
          'so the two accessors DISAGREE here by design; if this check ever '
          'goes red, somebody routed build_at_creation through cfg and every '
          'old session now claims to have been created on the current build')

    # And on a REAL frozen session, not just a bare dict.
    session = ot.create_session('lab', num_participants=1)
    fresh_stamp = common.build_at_creation(dict(session.config))
    check(fresh_stamp is not None,
          'a session created NOW carries a readable creation stamp')
    removed = ot.strip_config_keys(session, ['build_at_creation'])
    check(removed == ['build_at_creation'],
          f'the key was deleted from the stored config (removed={removed}) — '
          f'the state of a session created before stamping existed')
    from otree.database import DBSession
    from otree.models import Session as _Session
    _s = DBSession()
    try:
        stale_config = dict(
            _s.query(_Session).filter_by(code=session.code).one().config)
    finally:
        _s.close()
    check(common.build_at_creation(stale_config) is None,
          'and that session reads back None, never the running build')
    check(buildinfo.normalise_config_stamp(
        common.cfg(stale_config, 'build_at_creation')) is not None,
        'while the same session read through cfg would have produced a stamp '
        'out of thin air (this check DOCUMENTS the trap; it is why the reader '
        'above is raw)')

    section('SUMMARY')
    if _failures:
        print(f'  {len(_failures)} CHECK(S) FAILED:')
        for f in _failures:
            print(f'    - {f}')
        return 1
    print('  ALL CHECKS PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
