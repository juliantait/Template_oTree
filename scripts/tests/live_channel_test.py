"""THE SHARED LIVE CHANNEL and THE BLOCKING OVERLAY's server half
(core/livechannel.py, core/participant_tab_monitor.py, outro.results_live_method,
_static/global/html/blockov.html; .claude/decisions/screening_and_integrity.md,
"One shared live channel and one blocking overlay").

Boots oTree in-process (otree_inprocess) and drives real pages: GET/POST
through oTree's ASGI app and the page's own live websocket.

  A  a message type registered on the channel reaches its handler from a REAL
     monitored page's socket (an intro page, the ejecting phase) and its reply
     comes back on that socket; the tab monitor still counts a focus loss on
     the same socket (the channel is first, not instead);
  B  a handler that RAISES is swallowed: no 5xx, the socket stays usable, and
     the next focus loss is still counted;
  C  the record-only outro reaches the channel too, through Results' own
     dispatcher (outro.results_live_method delegates to outro_live_method);
  D  the monitor's and the clock's own types cannot be registered away;
  E  is_stale: only a message NAMING another index is stale (absent, empty,
     garbage, a bool = not stale);
  F  the overlay partial renders visible, as a tier-3 takeover, escaped, and
     every participant page links blockov.css and blockov.js.

Run: python scripts/tests/live_channel_test.py     (no server needed)
Exit 0 = all checks passed.
"""
import json
import os
import re
import sys
import threading
import time
import types

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _TESTS_DIR)
from _repo import REPO_ROOT  # noqa: E402,F401

from otree_inprocess import boot, path_of, page_name_of  # noqa: E402

ot = boot(production=True)          # MUST come before any app import

from core import livechannel  # noqa: E402
import outro  # noqa: E402

_failures = []
_SOCKET_RE = re.compile(r'id="otree-live"[^>]*data-socket-url="([^"]+)"')
DESKTOP = {'user-agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')}


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


def payload_for(page):
    return {
        'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                    'participant_id_url': ''},
        'ConfirmProlificID': {'participant_id_external': 'LIVECHANNEL01'},
        'TabMonitorAgree': {},
    }.get(page, {})


def walk_to(client, code, target, max_steps=40):
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True, headers=DESKTOP)
    for _ in range(max_steps):
        page = page_name_of(path_of(resp))
        if page == target or page is None:
            return resp
        resp = client.post(path_of(resp), data=payload_for(page), allow_redirects=True,
                           headers=DESKTOP)
    return resp


def socket_url(html):
    m = _SOCKET_RE.search(html or '')
    return m.group(1).replace('&amp;', '&') if m else None


def wait_for(pred, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return True
        except Exception:
            pass
        time.sleep(0.1)
    return False


# --- the probe handlers (registered for this test only) ---------------------
def probe(player, data):
    seen = list(player.participant.vars.get('temp_data') or [])
    seen.append(str(data.get('n')))
    player.participant.temp_data = seen
    return {player.id_in_group: {'probe_ack': data.get('n')}}


def boom(player, data):
    raise RuntimeError('a broken handler')


def main_test():
    livechannel.register('probe', probe)
    livechannel.register('boom', boom)

    section('A. a registered type reaches its handler from a real monitored page')
    # recruitment 'prolific': the tab monitor's ENFORCING counter is what
    # this suite checks still counts; a lab session never enforces since
    # 2026-12-07 (aidetection/labrecord.py: lab losses go to tab_observed_*).
    sess = ot.create_session('test', num_participants=2,
                             modified_session_config_fields={'tab_monitor': True,
                                                             'tab_monitor_max_violations': 9,
                                                             'recruitment': 'prolific'})
    codes = ot.participant_codes(sess)
    client = ot.client()
    resp = walk_to(client, codes[0], 'instructing')
    check(page_name_of(path_of(resp)) == 'instructing', f'walked to intro/instructing ({path_of(resp)})')
    url = socket_url(resp.text)
    check(url is not None, 'the monitored page opens a live socket')
    with client.websocket_connect(url) as ws:
        ws.send_json({'type': 'probe', 'n': 1})
        # receive_json blocks for ever when no reply comes (the failure being
        # tested for), so it runs in a thread with a deadline.
        got = []
        t = threading.Thread(target=lambda: got.append(ws.receive_json()), daemon=True)
        t.start()
        t.join(5)
        reply = got[0] if got else None
        payload = reply.get('live_method_payload', reply) if isinstance(reply, dict) else reply
        check(payload == {'probe_ack': 1},
              f'the handler\'s reply comes back on the socket ({reply})')
        if reply is not None:
            ws.send_json({'type': 'focus_loss', 'event_id': 'lc-1', 'count': 1})
            time.sleep(0.3)
    check(wait_for(lambda: ot.participant_vars(codes[0]).get('temp_data') == ['1']),
          'the probe handler ran once and wrote the participant row')
    check(wait_for(lambda: int(ot.participant_vars(codes[0]).get('tab_monitor_focus_loss_count') or 0) == 1),
          'the tab monitor still counted the focus loss on the same socket')

    section('B. a raising handler is swallowed; the monitor behind it carries on')
    with client.websocket_connect(url) as ws:
        ws.send_json({'type': 'boom'})
        ws.send_json({'type': 'focus_loss', 'event_id': 'lc-2', 'count': 2})
        time.sleep(0.3)
    check(wait_for(lambda: int(ot.participant_vars(codes[0]).get('tab_monitor_focus_loss_count') or 0) == 2),
          'after a raising handler the next focus loss is still counted')
    resp = client.get(path_of(resp), headers=DESKTOP)
    check(resp.status_code == 200, f'the page still serves after it (HTTP {resp.status_code})')
    check(not ot.participant_vars(codes[0]).get('tab_monitor_disqualified'),
          'and nothing about the broken handler disqualified anyone')

    section('C. the record-only outro reaches the channel through Results\' dispatcher')
    acks = []
    fake = types.SimpleNamespace(
        id_in_group=1,
        session=types.SimpleNamespace(config={'tab_monitor': True}),
        participant=types.SimpleNamespace(vars={}))

    def outro_probe(player, data):
        acks.append(data.get('n'))
        return {1: 'ok'}
    livechannel.register('probe_outro', outro_probe)
    ret = outro.Results.live_method(fake, {'type': 'probe_outro', 'n': 7})
    check(acks == [7] and ret == {1: 'ok'},
          f'outro.Results.live_method dispatches a registered type ({acks}, {ret})')
    ret = outro.Ended.live_method(fake, {'type': 'probe_outro', 'n': 8})
    check(acks == [7, 8], f'an ordinary outro page (Ended) reaches it too ({acks})')

    section('D. the monitor\'s and the clock\'s own types cannot be taken over')
    for reserved in ('focus_loss', 'page_clock'):
        try:
            livechannel.register(reserved, probe)
            check(False, f'registering {reserved!r} is refused')
        except ValueError:
            check(True, f'registering {reserved!r} is refused')

    section('E. is_stale names a stale tab only on positive evidence')
    pl = types.SimpleNamespace(participant=types.SimpleNamespace(_index_in_pages=5))
    cases = [({'page_index': 4}, True), ({'page_index': '4'}, True), ({'page_index': 5}, False),
             ({}, False), ({'page_index': None}, False), ({'page_index': ''}, False),
             ({'page_index': 'x'}, False), ({'page_index': True}, False), ('not a dict', False)]
    for data, want in cases:
        check(livechannel.is_stale(pl, data) is want, f'is_stale({data!r}) is {want}')
    check(livechannel.is_stale(types.SimpleNamespace(participant=None), {'page_index': 1}) is False,
          'an unreadable current index is never stale')

    section('F. the overlay partial and the assets')
    from otree.templating import render
    from otree.templating.loader import ibis_loader  # noqa: F401
    hostile = '<img src=x onerror="alert(1)">'
    html = render('_static/global/html/blockov.html',
                  dict(blockov_variant='device', blockov_title=hostile,
                       blockov_text='Your place is kept.', blockov_text2='', blockov_id='blockov-x')
                  ).body.decode('utf-8')
    check('popup popup--takeover blockov blockov--device is-visible' in html,
          'the partial renders a VISIBLE tier-3 takeover with the device skin')
    check(hostile not in html and '&lt;img src=x onerror=' in html,
          'the title is escaped (raw payload absent, escaped form present)')
    check('id="blockov-x"' in html and 'Your place is kept.' in html,
          'the id and the text reach the markup')
    check(html.count('class="blockov__text"') == 1, 'an empty second paragraph is not rendered')
    for code, target in ((codes[1], 'welcome'), (codes[0], 'instructing')):
        page = walk_to(client, code, target)
        check('global/css/blockov.css' in page.text and 'global/js/blockov.js' in page.text,
              f'{target}: the page links blockov.css and blockov.js (css_bundle)')
        css_at = page.text.find('global/css/blockov.css')
        tab_at = page.text.find('global/css/tabmonitor.css')
        check(0 <= tab_at < css_at, f'{target}: blockov.css loads AFTER tabmonitor.css')

    livechannel.unregister('probe')
    livechannel.unregister('boom')
    livechannel.unregister('probe_outro')


if __name__ == '__main__':
    main_test()
    print()
    if _failures:
        print(f'FAILED: {len(_failures)} check(s)')
        for f in _failures:
            print('  -', f)
        sys.exit(1)
    print('ALL CHECKS PASSED')
