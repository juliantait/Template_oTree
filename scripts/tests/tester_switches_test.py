#!/usr/bin/env python
"""TESTER SWITCHES: the pre-launch reminder and its ALLOW_* waiver.

    python scripts/tests/tester_switches_test.py

No server and no database: it imports `settings` and drives the static guard
(`settings._prelaunch_problems`, `_tester_waiver_lines`) and the real
`scripts/prelaunch_check.py` in a child process.

WHAT IT PROTECTS. A tester switch (settings.TESTER_SWITCHES) is a session-config
key that testers may set in a real, production-mode run: the bot-detection
disarm, the quiz's wrong-answer marking, anything a study adds. DEBUG cannot
catch it, so the one thing that stops a test-phase value reaching real
participants is this reminder. The participant it saves is the one in the real
launch whose quiz shows which answers are wrong, or who is never screened out,
because a tester's setting was left on.

  A. The registry is well formed, and every switch SHIPS at its launch value
     (the safe default is the one that ships), so the shipped configs are clean.
  B. Per switch, a config holding the testing value FAILS the guard with its
     config named; the exact waiver ALLOW_*=1 turns that into a printed waiver
     line naming the config; any other value ('0', 'true') waives nothing.
  C. A fork's own switch works by adding one registry entry and nothing else.
  D. The real scripts/prelaunch_check.py prints the waiver line and leaves the
     switch out of its FAILED list (a child process, its own environment).

Each config probe swaps settings.SESSION_CONFIGS for one synthetic entry and
restores it, so the shipped configs never leak into or out of a check.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _repo import REPO_ROOT  # noqa: E402  (also puts REPO_ROOT on sys.path)

import settings  # noqa: E402  (prints the boot banner)

_failures = []


def check(cond, msg):
    print(f"  {'PASS' if cond else 'FAIL'}  {msg}")
    if not cond:
        _failures.append(msg)


def section(title):
    print(f'\n=== {title} ===')


def testing_value(switch):
    """The value a tester sets: an explicit `testing_value`, else the opposite
    of a boolean launch value."""
    if 'testing_value' in switch:
        return switch['testing_value']
    return not switch['launch_value']


def probe(entry_overrides, env=None):
    """(problem labels, waiver lines) with SESSION_CONFIGS = one synthetic
    config and the given ALLOW_* environment; both restored afterwards."""
    entry = dict(name='switch_probe', recruitment='lab',
                 app_sequence=['before', 'intro', 'main', 'outro'],
                 num_demo_participants=1)
    entry.update(entry_overrides)
    saved_configs = settings.SESSION_CONFIGS
    saved_env = {s['waiver_env']: os.environ.get(s['waiver_env'])
                 for s in settings.TESTER_SWITCHES}
    try:
        for name in saved_env:
            os.environ.pop(name, None)
        os.environ.update(env or {})
        settings.SESSION_CONFIGS = [entry]
        labels = [label for label, _c, _m in settings._prelaunch_problems()]
        return labels, settings._tester_waiver_lines()
    finally:
        settings.SESSION_CONFIGS = saved_configs
        for name, value in saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


section('A. The registry, and the shipped configs')
switches = settings.TESTER_SWITCHES
check(len(switches) >= 1, f'the registry has entries ({len(switches)})')
keys = [s['key'] for s in switches]
check(len(keys) == len(set(keys)), f'no key is listed twice ({keys})')
for s in switches:
    fields = {'key', 'launch_value', 'waiver_env', 'must_be', 'waiver'}
    check(fields <= set(s), f"{s['key']}: has every field ({sorted(fields - set(s)) or 'none missing'})")
    check(s['waiver_env'].startswith('ALLOW_'),
          f"{s['key']}: its waiver is an ALLOW_* variable ({s['waiver_env']})")
    check(s['key'] in settings.SESSION_CONFIG_DEFAULTS,
          f"{s['key']}: is a shipped session-config key (in SESSION_CONFIG_DEFAULTS)")
    check(settings.SESSION_CONFIG_DEFAULTS.get(s['key']) == s['launch_value'],
          f"{s['key']}: SHIPS at its launch value "
          f"({settings.SESSION_CONFIG_DEFAULTS.get(s['key'])!r} == {s['launch_value']!r})")
    check('{configs}' in s['waiver'],
          f"{s['key']}: the waiver line names the configs")
    check(not settings._tester_switch_configs(s),
          f"{s['key']}: no shipped config holds its testing value")

# Run against the real shipped configs too, with every waiver unset: the
# guard reports nothing about any switch (an absence, paired with B's presence).
real_labels = [label for label, _c, _m in settings._prelaunch_problems()]
check(not any(k in label for k in keys for label in real_labels),
      'the shipped configs produce no tester-switch problem')


section('B. Per switch: testing value fails, ALLOW_*=1 waives, nothing else does')
for s in switches:
    key, env = s['key'], s['waiver_env']
    labels, waivers = probe({key: testing_value(s)})
    want = f"config 'switch_probe' {key}"
    check(want in labels, f'{key}={testing_value(s)!r} FAILS the guard, config named ({want!r})')
    check(not waivers, f'{key}: no waiver line without {env}')

    labels, waivers = probe({key: s['launch_value']})
    check(want not in labels,
          f'{key}={s["launch_value"]!r} (launch value) is not flagged')

    labels, waivers = probe({key: testing_value(s)}, {env: '1'})
    check(want not in labels, f'{key}: {env}=1 takes it out of the problems')
    check(len(waivers) == 1 and 'switch_probe' in waivers[0],
          f'{key}: {env}=1 prints ONE waiver line naming the config ({waivers})')

    for bad in ('0', 'true', ''):
        labels, waivers = probe({key: testing_value(s)}, {env: bad})
        check(want in labels and not waivers,
              f'{key}: {env}={bad!r} waives nothing (only the exact value 1 does)')

    # A waiver for a switch NO config uses prints nothing: the record names
    # only what this launch actually waived.
    labels, waivers = probe({}, {env: '1'})
    check(not waivers, f'{key}: {env}=1 with no config using it prints no waiver line')

    # The other switches' waivers do not waive this one.
    others = {o['waiver_env']: '1' for o in switches if o is not s}
    if others:
        labels, _w = probe({key: testing_value(s)}, others)
        check(want in labels, f"{key}: the OTHER switches' waivers do not waive it")


section("C. A fork's own switch: one registry entry, nothing else")
fork_switch = dict(
    key='fork_probe_switch', launch_value=False, waiver_env='ALLOW_FORK_PROBE',
    must_be='False before the real launch', waiver='[prelaunch] WAIVER: fork probe on for {configs}')
saved_switches = settings.TESTER_SWITCHES
settings.TESTER_SWITCHES = saved_switches + (fork_switch,)
try:
    labels, waivers = probe({'fork_probe_switch': True})
    check("config 'switch_probe' fork_probe_switch" in labels,
          'a config with the fork switch on fails the guard')
    labels, waivers = probe({'fork_probe_switch': True}, {'ALLOW_FORK_PROBE': '1'})
    check("config 'switch_probe' fork_probe_switch" not in labels
          and waivers == ['[prelaunch] WAIVER: fork probe on for switch_probe'],
          f'its ALLOW_FORK_PROBE=1 waives it with its own line ({waivers})')
    os.environ.pop('ALLOW_FORK_PROBE', None)
finally:
    settings.TESTER_SWITCHES = saved_switches


section('D. The real scripts/prelaunch_check.py, in a child process')
# The child appends one config holding every switch's testing value, then runs
# the script's main(). Once with no waivers, once with all of them.
child = (
    "import sys, os\n"
    f"sys.path.insert(0, {REPO_ROOT!r}); sys.path.insert(0, os.path.join({REPO_ROOT!r}, 'scripts'))\n"
    "import settings\n"
    "entry = dict(name='child_probe', recruitment='lab', app_sequence=['before'], num_demo_participants=1)\n"
    "for s in settings.TESTER_SWITCHES:\n"
    "    entry[s['key']] = s.get('testing_value', not s['launch_value'])\n"
    "settings.SESSION_CONFIGS.append(entry)\n"
    "import prelaunch_check\n"
    "print('=== MAIN ===')\n"
    "sys.exit(prelaunch_check.main([]))\n"
)


def run_child(extra_env):
    env = {k: v for k, v in os.environ.items()
           if k not in {s['waiver_env'] for s in switches}}
    env.update(extra_env)
    out = subprocess.run([sys.executable, '-c', child], env=env, cwd=REPO_ROOT,
                         capture_output=True, text=True, timeout=180)
    return out.returncode, out.stdout.split('=== MAIN ===', 1)[-1]


code, out = run_child({})
failed_part = out.split('PRE-LAUNCH FAILED', 1)[-1]
check(code == 1, f'without waivers the script exits 1 (got {code})')
for s in switches:
    check(f"config 'child_probe' {s['key']}" in failed_part,
          f"{s['key']}: listed under PRE-LAUNCH FAILED")
    check(s['waiver'].split('{configs}')[0] not in out,
          f"{s['key']}: no waiver line printed without {s['waiver_env']}")

code, out = run_child({s['waiver_env']: '1' for s in switches})
failed_part = out.split('PRE-LAUNCH FAILED', 1)[-1] if 'PRE-LAUNCH FAILED' in out else ''
for s in switches:
    line = s['waiver'].format(configs='child_probe')
    check(line in out, f"{s['key']}: the waiver line is printed ({line[:60]}...)")
    check(f"config 'child_probe' {s['key']}" not in failed_part,
          f"{s['key']}: absent from the FAILED list once waived")


print('\n=== SUMMARY ===')
if _failures:
    print(f'  {len(_failures)} CHECK(S) FAILED:')
    for m in _failures:
        print(f'   - {m}')
    sys.exit(1)
print('  ALL CHECKS PASSED')
