"""THE DEVICE LOCK AFTER CONSENT over real HTTP (core/devicelock.py;
.claude/reference/entry_and_identity.md, "The device lock after consent";
decision in .claude/decisions/entry_and_identity.md).

Boots oTree in-process (otree_inprocess) and drives real pages through oTree's
ASGI app with real User-Agent headers. Weighted, like the entry check's tests,
towards the participant who must NOT be blocked.

  A  the shipped allow-list (all four types): a phone after consent is served
     the page as usual; the switch is still recorded;
  B  computers only, lock on: consent on a computer, then a phone gets the
     overlay page (title and type-specific copy, no form, no live socket),
     GET and POST, and the POST changes nothing (same page index); nothing
     terminal is written (exit code 0, no screen-out, screen-out history
     untouched); the counters and the log record it; the computer continues
     at once and completes with exit code 1;
  B2 the `before` pages after consent (ConfirmProlificID) are locked too;
  C  a tablet gets copy naming a tablet; an UNDETERMINED header (empty
     User-Agent) is served normally and is not a switch;
  D  before consent the lock never pre-empts the soft wall (a phone is
     screened out as before, not shown the overlay);
  E  a participant who finished (exit 1) reads their ending on a phone;
  F  prolific_device_lock=False: the phone carries on (the old behaviour);
  G  a FROZEN session created before the key (key stripped): no lock, no 500.
  H  THE WAY OUT (Prolific with a real device code): the overlay carries one
     JS-free POST form; the POST records exit -10 (device_lock_left) and a
     'left' log entry and 303s to the device code's completion URL; afterwards
     neither device can carry on (both are walked to Ended, which links the
     device code, never the completion code); the leave field on the ALLOWED
     device's POST is ignored; no option in the lab or with a placeholder code,
     and a forged leave POST there writes nothing.

Run: python scripts/tests/device_lock_test.py     (no server needed)
Exit 0 = all checks passed.
"""
import os
import re
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

from otree_inprocess import boot, path_of, page_name_of  # noqa: E402

ot = boot(production=True)          # MUST come before any app import

from main_contract import task_page_submits  # noqa: E402
from quiz_answers import CORRECT  # noqa: E402
import bot_walker  # noqa: E402

PHONE = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 '
         '(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1')
TABLET = ('Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 '
          '(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1')
DESKTOP = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
TITLE = 'Please continue on the device you started on'
SCREENOUT_MARKER = 'Your place is still open'
TERMINAL = {'Results', 'Ended'}

_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def visible_text(html):
    html = re.sub(r'<!--.*?-->', ' ', html or '', flags=re.S)
    html = re.sub(r'<(script|style)\b.*?</\1>', ' ', html, flags=re.S | re.I)
    return ' '.join(re.sub(r'<[^>]+>', ' ', html).split())


def ua(value):
    return {'user-agent': value}


def payload_for(page, code):
    if page == 'DotBiGate':
        return bot_walker.dotbi_payload(code)
    return {
        'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                    'participant_id_url': ''},
        'ConfirmProlificID': {'participant_id_external': 'DEVLOCK01'},
        'quiz': dict(CORRECT),
        **task_page_submits(),
        'Demographics': {'age': '30', 'gender': 'Female',
                         'bank': 'NL91ABNA0417164300',
                         'bank_confirmation': 'NL91ABNA0417164300', 'bic': ''},
        'Feedback': {'feedback': ''},
    }.get(page, {})


def walk(client, code, agent, stop, resp=None, max_steps=120):
    """Submit pages with `agent` until `stop(page)` is true or a terminal page."""
    if resp is None:
        resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=ua(agent))
    for _ in range(max_steps):
        page = page_name_of(path_of(resp))
        if page is None or stop(page) or page in TERMINAL:
            return resp
        resp = client.post(path_of(resp), data=payload_for(page, code), allow_redirects=True,
                           headers=ua(agent))
    return resp


def index_of(code):
    from otree.database import DBSession
    from otree.models import Participant
    s = DBSession()
    try:
        return s.query(Participant).filter_by(code=code).one()._index_in_pages
    finally:
        s.close()


def extra(v):
    return v.get('participant_extra') or {}


def is_overlay(resp):
    html = resp.text or ''
    return (resp.status_code == 200 and TITLE in visible_text(html)
            and 'blockov--device' in html)


def past_consent(page):
    return page not in ('startpage', 'welcome')


def session(allowed=None, **fields):
    f = dict(fields)
    if allowed is not None:
        f['prolific_allowed_devices'] = allowed
    return ot.create_session('test', num_participants=4, modified_session_config_fields=f)


def main_test():
    client = ot.client()

    section('A. the shipped allow-list: a phone after consent is served as usual')
    sa = session()
    ca = ot.participant_codes(sa)[0]
    r = walk(client, ca, DESKTOP, past_consent)
    here = path_of(r)
    check(page_name_of(here) not in (None, 'welcome', 'startpage'), f'past consent on a computer ({here})')
    r = client.get(here, headers=ua(PHONE))
    check(r.status_code == 200 and not is_overlay(r) and '<form' in r.text,
          'the phone gets the study page itself (form present, no overlay)')
    v = ot.participant_vars(ca)
    check(int(v.get('device_lock_block_count') or 0) == 0, 'nothing blocked')
    check(v.get('device_lock_switched') is True, 'the switch is still RECORDED (measurement)')
    log = extra(v).get('device_lock_log') or []
    check([e.get('action') for e in log] == ['first', 'change'] and log[1].get('device') == 'phone',
          f"device_lock_log: first (computer) then change (phone): {[(e.get('action'), e.get('device')) for e in log]}")

    section('B. computers only: the phone gets the overlay, GET and POST, nothing ended')
    sb = session(['computer'])
    cb, cc, cd, ce = ot.participant_codes(sb)
    r = walk(client, cb, DESKTOP, past_consent)
    here = path_of(r)
    page_before = page_name_of(here)
    idx_before = index_of(cb)
    v0 = ot.participant_vars(cb)
    check(v0.get('consent_submitted') is True and v0.get('exit_code') == 0,
          f'consented on a computer and in the study (at {page_before})')
    history_before = list(extra(v0).get('screenout_history') or [])

    r = client.get(here, headers=ua(PHONE))
    text = visible_text(r.text)
    check(is_overlay(r), f'phone GET: the overlay page (HTTP {r.status_code})')
    check('This study does not work on a phone. Your place is kept.' in text,
          'phone GET: the copy names a phone')
    check('Close this page and open the study again on the device you started on.' in text,
          'phone GET: and says what to do')
    check('<form' not in r.text and 'otree-live' not in r.text,
          'phone GET: no form and no live socket on the page')
    check('prolific.com' not in r.text and 'completion' not in text.lower(),
          'phone GET: no way off the page (no completion link)')
    r = client.post(here, data=payload_for(page_before, cb), allow_redirects=True, headers=ua(PHONE))
    check(is_overlay(r), 'phone POST: answered with the overlay too')
    check(index_of(cb) == idx_before, f'phone POST: nothing submitted (page index still {idx_before})')
    v = ot.participant_vars(cb)
    check(v.get('exit_code') == 0, f"nothing terminal: exit code still 0 ({v.get('exit_code')})")
    check(v.get('screenout_active') is False and not v.get('screenout_cleared'),
          'nothing terminal: not screened out')
    check(list(extra(v).get('screenout_history') or []) == history_before,
          'the screen-out wrote NOTHING after consent (history unchanged)')
    check(int(v.get('device_lock_block_count') or 0) == 2, f"block count 2 ({v.get('device_lock_block_count')})")
    check(v.get('device_lock_switched') is True, 'device_lock_switched recorded')
    log = extra(v).get('device_lock_log') or []
    check(len(log) == 2 and log[1].get('blocked') is True and log[0].get('blocked') is False,
          f"the log marks the phone entry blocked: {[(e.get('device'), e.get('blocked')) for e in log]}")

    r = client.get(here, headers=ua(DESKTOP))
    check(not is_overlay(r) and '<form' in r.text and page_name_of(path_of(r)) == page_before,
          'the computer continues at once on the same page')
    r = walk(client, cb, DESKTOP, lambda p: False, resp=r)
    v = ot.participant_vars(cb)
    check(page_name_of(path_of(r)) in TERMINAL and v.get('exit_code') == 1,
          f"the computer completes the study: exit code {v.get('exit_code')} at {page_name_of(path_of(r))}")

    section('B2. the before pages after consent are under the lock too (prolific)')
    sp = ot.create_session('prolific', num_participants=1, modified_session_config_fields={
        'prolific_allowed_devices': ['computer']})
    cp = ot.participant_codes(sp)[0]
    rp = walk(client, cp, DESKTOP, past_consent)
    first_after = page_name_of(path_of(rp))
    check(first_after == 'ConfirmProlificID', f'the first page after consent is a before page ({first_after})')
    rp = client.get(path_of(rp), headers=ua(PHONE))
    check(is_overlay(rp), f'{first_after}: the phone gets the overlay')

    section('E. a participant who finished reads their ending on a phone')
    blocks = int(v.get('device_lock_block_count') or 0)
    r2 = client.get(path_of(r), headers=ua(PHONE))
    check(r2.status_code == 200 and not is_overlay(r2) and page_name_of(path_of(r2)) in TERMINAL,
          f'the ending is served to the phone ({page_name_of(path_of(r2))})')
    check(int(ot.participant_vars(cb).get('device_lock_block_count') or 0) == blocks, 'and not counted as a block')

    section('C. tablet copy; an undetermined header is served and is no switch')
    r = walk(client, cc, DESKTOP, past_consent)
    here = path_of(r)
    r = client.get(here, headers=ua(TABLET))
    check(is_overlay(r) and 'This study does not work on a tablet.' in visible_text(r.text),
          'a tablet gets the overlay naming a tablet')
    r = walk(client, cd, DESKTOP, past_consent)
    here = path_of(r)
    r = client.get(here, headers=ua(''))
    check(r.status_code == 200 and not is_overlay(r) and '<form' in r.text,
          'an EMPTY User-Agent after consent is served the page (fail open, as on entry)')
    v = ot.participant_vars(cd)
    check(v.get('device_lock_switched') is False and int(v.get('device_lock_block_count') or 0) == 0,
          'and it is neither a switch nor a block')

    section('D. before consent the soft wall decides, not the lock')
    r = client.get(f'/InitializeParticipant/{ce}', allow_redirects=True, headers=ua(PHONE))
    r = walk(client, ce, PHONE, lambda p: p == 'welcome', resp=r)
    check(SCREENOUT_MARKER in visible_text(r.text) and not is_overlay(r),
          'a phone before consent gets the screen-out page, not the overlay')
    v = ot.participant_vars(ce)
    check(v.get('screenout_active') is True and int(v.get('device_lock_block_count') or 0) == 0,
          'screened out by the entry check; the lock counted nothing')

    section('F. prolific_device_lock=False: the phone carries on')
    sf = session(['computer'], prolific_device_lock=False)
    cf = ot.participant_codes(sf)[0]
    r = walk(client, cf, DESKTOP, past_consent)
    r = client.get(path_of(r), headers=ua(PHONE))
    check(r.status_code == 200 and not is_overlay(r) and '<form' in r.text,
          'lock off: the phone gets the study page')
    r = walk(client, cf, PHONE, lambda p: False, resp=r)
    v = ot.participant_vars(cf)
    check(v.get('exit_code') == 1, f"lock off: the phone completes (exit {v.get('exit_code')})")

    section('G. a frozen session created before the key runs without the lock')
    sg = session(['computer'])
    removed = ot.strip_config_keys(sg, ['prolific_device_lock'])
    check(removed == ['prolific_device_lock'], f'the key stripped from the stored config ({removed})')
    cg = ot.participant_codes(sg)[0]
    r = walk(client, cg, DESKTOP, past_consent)
    r = client.get(path_of(r), headers=ua(PHONE))
    check(r.status_code == 200 and not is_overlay(r), 'frozen: the phone gets the page, no 500')

    section_h(client)


DEVICE_CODE = 'DEVICE-H7K2Q9'
LEAVE = {'devicelock_leave': '1'}
LEAVE_URL = 'https://app.prolific.com/submissions/complete?cc=' + DEVICE_CODE


def section_h(client):
    from settings import EXIT_CODES
    section('H. the way out: return to Prolific from the overlay')
    sh = ot.create_session('prolific', num_participants=3, modified_session_config_fields={
        'prolific_allowed_devices': ['computer'], 'prolific_device_code': DEVICE_CODE,
        'prolific_cc_code': 'COMP-H7K2Q9'})
    ch, ci, cj = ot.participant_codes(sh)
    r = walk(client, ch, DESKTOP, past_consent)
    here = path_of(r)
    r = client.get(here, headers=ua(PHONE))
    html = r.text
    text = visible_text(html)
    check(is_overlay(r), 'prolific + real code: the phone still gets the overlay')
    check('If you cannot use that device, press the button below.' in text
          and 'Once you return it you cannot take part again' in text,
          'the overlay offers the way out and says it is final')
    check(html.count('<form') == 1 and 'method="post"' in html
          and 'name="devicelock_leave"' in html and 'class="exit-button"' in html
          and 'End the study and go back to Prolific' in text,
          'one plain POST form: the leave field and a quiet .exit-button (no script needed)')
    check('otree-live' not in html and 'prolific.com' not in html,
          'still no live socket, and no URL printed on the page (the server redirects)')
    v = ot.participant_vars(ch)
    check(v.get('exit_code') == 0, 'showing the option writes nothing (exit code 0)')

    r = client.post(here, data=LEAVE, allow_redirects=False, headers=ua(PHONE))
    check(r.status_code == 303 and r.headers.get('location') == LEAVE_URL,
          f"leave POST: 303 to the device code's completion URL ({r.status_code} {r.headers.get('location')})")
    v = ot.participant_vars(ch)
    check(v.get('exit_code') == EXIT_CODES['device_lock_left'] == -10,
          f"leave POST: exit code -10 device_lock_left ({v.get('exit_code')})")
    check(v.get('screenout_active') is False, 'and it is not a screen-out')
    log = extra(v).get('device_lock_log') or []
    check(log and log[-1].get('action') == 'left' and log[-1].get('device') == 'phone',
          f"the log ends with a 'left' entry from the phone ({log[-1:] if log else log})")

    for name, agent in (('phone', PHONE), ('computer', DESKTOP)):
        r = client.get(here, headers=ua(agent), allow_redirects=True)
        r = walk(client, ch, agent, lambda p: False, resp=r)
        page = page_name_of(path_of(r))
        t = visible_text(r.text)
        check(page == 'Ended' and 'could not continue on the device you started on' in t,
              f'after leaving, the {name} is walked to Ended with its own sentence ({page})')
        check(DEVICE_CODE in r.text and 'COMP-H7K2Q9' not in r.text,
              f'{name}: Ended links the device code, never the completion code')
    check(ot.participant_vars(ch).get('exit_code') == -10, 'the exit code stays -10')

    section('H2. the leave field on the ALLOWED device is ignored')
    r = walk(client, ci, DESKTOP, past_consent)
    here = path_of(r)
    page_before = page_name_of(here)
    data = dict(payload_for(page_before, ci), **LEAVE)
    r = client.post(here, data=data, allow_redirects=False, headers=ua(DESKTOP))
    check(r.status_code in (302, 303) and 'prolific.com' not in (r.headers.get('location') or ''),
          f"the computer's POST is a normal page submit ({r.status_code} {r.headers.get('location')})")
    check(ot.participant_vars(ci).get('exit_code') == 0, 'and records no leave (exit code 0)')

    section('H3. no way out in the lab or with a placeholder code')
    for label, cfg_name, fields in (
            ('lab', 'lab', {}),
            ('placeholder code', 'prolific', {'prolific_device_code': 'DEVICE-XXXXXX_REPLACE'})):
        sx = ot.create_session(cfg_name, num_participants=1, modified_session_config_fields=dict(
            prolific_allowed_devices=['computer'], **fields))
        cx = ot.participant_codes(sx)[0]
        r = walk(client, cx, DESKTOP, past_consent)
        here = path_of(r)
        r = client.get(here, headers=ua(PHONE))
        check(is_overlay(r) and '<form' not in r.text
              and 'If you cannot use that device' not in visible_text(r.text),
              f'{label}: the overlay, with no way-out form and no way-out copy')
        r = client.post(here, data=LEAVE, allow_redirects=False, headers=ua(PHONE))
        check(r.status_code == 200 and is_overlay(r) and ot.participant_vars(cx).get('exit_code') == 0,
              f'{label}: a forged leave POST gets the overlay and writes nothing (HTTP {r.status_code})')


if __name__ == '__main__':
    main_test()
    print()
    if _failures:
        print(f'FAILED: {len(_failures)} check(s)')
        for f in _failures:
            print('  -', f)
        sys.exit(1)
    print('ALL CHECKS PASSED')
