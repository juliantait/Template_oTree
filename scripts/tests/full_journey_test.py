#!/usr/bin/env python
"""THE FULL JOURNEY: one participant, room entry to the final page, over real HTTP.

    # server on a THROWAWAY database:
    OTREE_ADMIN_PASSWORD=admin otree devserver 8000
    # then:
    python scripts/tests/full_journey_test.py http://localhost:8000

=============================================================================
DO NOT TRIM THIS TEST FOR TIME, AND DO NOT DELETE IT.
=============================================================================
It is the slowest suite here — it walks every round of the real study, twice
over — and it will therefore be the first thing somebody proposes to shorten.
Do not. THIS IS THE ONLY TEST THAT PROVES A PARTICIPANT CAN ACTUALLY FINISH
THE STUDY.

Every other suite in this folder exercises a SLICE: the entry gate, the
screen-out lifecycle, the identity lookup, the layout, one config's flow to
"some ending page". A study can be broken in a way that no slice catches —
a page that only 500s on round 7, a flag that strands a participant between
apps, a page sequence that never actually reaches Results — and each slice
still reports PASS, because each one is looking somewhere else. The only way
to know a participant can get from the recruitment link to the end is to send
one, the whole way, and check where they landed.

Specifically, the three things it will not do if you shorten it:

  * RUN AT THE REAL ROUND COUNT. A three-round clickthrough proves nothing
    about a ten-round study; the round loop is the part of the flow that
    repeats, and repetition is where an off-by-one strands people.
  * FAIL THE QUIZ ONCE. This is part of the journey, not a separate case. A
    wrong submission RE-RENDERS a page mid-flow — the one moment the
    participant is bounced back instead of forward — and it is where a
    participant is most likely to get stuck. A journey that only ever answers
    correctly never touches that path.
  * ASSERT THE EXIT CODE. "Reached a page with an ending on it" is not
    finishing. `outro/Ended.html` (disqualified, no-consent) and
    `outro/Results.html` (finished) BOTH carry the words "Back to Prolific",
    so a text-matching walk cannot tell being thrown out from completing —
    `scripts/tests/http_flow_test.py` genuinely cannot distinguish them. This test
    asserts `participant.exit_code == EXIT_CODES['finished']` (1), read back
    over the REST API, which is the only unambiguous statement that the
    participant finished.

WHAT IT WALKS. One participant, entering through the ROOM the way a real
recruitment link does (`/room/<name>?participant_label=…`), which is also the
path that goes through oTree's label lookup — the one `identity.py` guards.
Then every page in the real order, at the config's real
`num_experimental_rounds`, with one deliberately failed quiz attempt on the
way, ending on Results with exit code 1.

Run for BOTH shipped real configs (`prolific` and `lab`), one participant
each, because the two have genuinely different page sequences: prolific has
the id confirmation and the monitor arming page, lab has the hold screen and
the bank/demographics page. Each journey completes before the next begins, so
rebinding the room between them strands nobody (see "Rebinding a room
mid-study" in .claude/reference/entry_and_identity.md).

AI DETECTION ON (aidetection/, 2026-12-06). Set AIDETECTION_ON=1 to drive
the same journeys with every AI-detection module switched on (the AGENT_TEST
preset of aidetection/config.py, through the REST modified fields): the page
sequence gains AISelfReport before Results, every page carries the hidden AI
notice, the monitored pages carry the AI-panel watcher config, and the
participant must still FINISH with exit code 1. Without it (the default) the
journey asserts the opposite: no page carries any of it. Run it both ways.
Iteration 2 (2026-12-07) adds to ON: the pre-agreement watcher on the `before`
pages (record mode, over their live socket), the required AI tick on the
agreement page, the DOT-BI retry, tab_record_only and the per-page trace: the
journey carries each page's input-tracer stream on its POST, exactly as
inputtrace.js's form channel does (Results, never submitted, by the tracer's
beacon; iteration 4 replaced pagetrace.js), and asserts the EXPORT's
page_trace (built at export from that stream since 2026-12-07; never stored
in participant.vars) holds an entry for EVERY page of the sequence, the
`before` pages included. (This HTTP walk runs no
JavaScript, so it proves the server side of every page; that the script
itself reports from every page in a real browser is
scripts/tests/aidetection2_browser_check.py.) OFF (the shipped Prolific
profile) asserts the reverse: no `before` page opens a live socket, no trace
is stored or exported; but the input tracer (on in both profiles since
2026-12-07) is configured on EVERY page and its stream, riding each POST,
reaches input_log for every page; and the one module
ON BY DEFAULT, the hidden attestation, is present on the quiz and task Next
buttons while they still read "Next".

THE LAB IS RECORD-ONLY (the lab cap in aidetection/triggers.py, Julian 2026-12-07: "in the
lab everything is record only"). The lab profile now runs the tab monitor and
the AI-detection recorders, invisibly. So the LAB journeys assert, in every
mode: the page order is unchanged (no agreement page); no page carries a
visible AI statement or tick; every page carries the hidden note, the `before`
pages a socket and the record-only watcher, the monitored pages the tab
monitor running WITHOUT an agreement (unarmed, the tab trigger at 'record') and record-only
(ejects false); and every recorder STORED data: three focus losses sent over
the instructions page's real live socket land in tab_observed_count (flag
'observed', nobody removed), the focus trace of every round (export), a page
trace and a page-watch snapshot for every page incl. the `before` pages, and
the AI-panel marker log (absent for this participant: no assistant). A second
lab journey is MISCONFIGURED (ai_agent_marker='exclude', ai_notice_tick on):
two AI-panel showings are recorded in 'record' mode, no tick renders, and the
participant still FINISHES. The OFF assertions (no AI notice, no `before`
socket, no trace) now apply to prolific only.

VISIBLE TEXT AGAINST A BASELINE (JOURNEY_TEXT_DUMP / JOURNEY_TEXT_BASELINE):
set JOURNEY_TEXT_DUMP=<file> to write every page's visible text (scripts,
styles, tags, the visually hidden AI note and digits stripped) per config; set
JOURNEY_TEXT_BASELINE=<file> to a dump taken on the commit before the lab
rule (main 9ce071a) and the LAB journey asserts every page reads exactly as
it did. That the hidden note really is invisible, and that no overlay ever
shows, is the browser check's job (scripts/tests/aidetection_lab_browser_check.py).

Exit 0 = the participant finished. Never touches a real database.
"""
import asyncio
import html as _html
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _repo import REPO_ROOT  # noqa: E402  (also puts REPO_ROOT on sys.path)

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from http_flow_test import FormParser, build_payload  # noqa: E402
from main_contract import TASK_PAGES  # noqa: E402  (the one task-page contract)

ROOM = 'study'
DESKTOP_UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

# A study that has configured its way out. `prolific_screenout_return_url` ships as a
# REPLACE_* placeholder on purpose (settings.SCREENOUT_RETURN_URL_PLACEHOLDER);
# no participant on this journey is ever screened out, but a real study has it
# set, so the journey is driven as a real study would be configured.
CONFIGURED_RETURN_URL = 'https://app.prolific.com/'

# AI DETECTION ON / OFF (see the docstring). The keys are the AGENT_TEST preset
# (aidetection/config.py), spelled out so the REST call needs no repo import.
AIDETECTION_ON = os.environ.get('AIDETECTION_ON') == '1'
AIDETECTION_FIELDS = dict(ai_agent_marker='warn', ai_notice=True,
                          ai_self_report=True, page_watch=True,
                          # iteration 2 (the attestation buttons are on by default)
                          ai_agent_marker_pre_agreement=True, ai_notice_tick=True,
                          page_trace=True, dotbi_retry=True, tab_record_only=True)
BEFORE_PAGES = ('startpage', 'welcome', 'ConfirmProlificID', 'TabMonitorAgree', 'DotBiGate')
# THE LAB (the lab cap, aidetection/triggers.py): a misconfigured lab session must still
# record only. Markup a participant would SEE if any AI module showed itself:
VISIBLE_AI = ('id="ai_notice_visible"', 'name="ai_agree"', 'id="tabmon-overlay"',
              'id="tabmon-modal"')
LAB_MISCONFIG = dict(ai_agent_marker='exclude', ai_notice_tick=True, ai_notice=True)
LAB_FOCUS_LOSSES = 3
TEXT_DUMP = os.environ.get('JOURNEY_TEXT_DUMP')
TEXT_BASELINE = os.environ.get('JOURNEY_TEXT_BASELINE')
_text_dump = {}
_JSVARS_RE = re.compile(r'var js_vars = (\{.*?\});</script>', re.S)
_SOCKET_RE = re.compile(r'id="otree-live"[^>]*data-socket-url="([^"]+)"')


def js_vars_of(text):
    m = _JSVARS_RE.search(text or '')
    try:
        return json.loads(m.group(1)) if m else {}
    except ValueError:
        return {}


def visible_text(text):
    """What a sighted participant reads: scripts, styles, comments, the
    visually hidden AI note (class ai-notice-sr; its invisibility is measured
    in the browser check) and every tag removed; digits blanked (amounts,
    codes and timers vary between runs); oTree's DEBUG panel cut off."""
    t = (text or '').split('class="card debug-info"')[0]   # oTree's DEBUG panel (devserver only; random codes)
    t = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', t)
    t = re.sub(r'(?s)<!--.*?-->', ' ', t)
    t = re.sub(r'(?is)<div class="ai-notice-sr"[^>]*>.*?</div>', ' ', t)
    t = re.sub(r'(?s)<[^>]+>', ' ', t)
    t = _html.unescape(t)
    t = re.sub(r'\d', '#', t)
    t = ' '.join(t.split())
    # WHICH rounds are paid is drawn at random (outro/payment_rule.py): the
    # receipt's "paid" markers move between runs, the rest of it does not
    return t.replace('Round # paid €', 'Round # €')


def live_send(base, html_text, messages):
    """Send each message on the page's OWN live socket (oTree's
    data-socket-url) and collect the replies, as the browser would."""
    m = _SOCKET_RE.search(html_text or '')
    if not m:
        return None
    url = base.replace('http://', 'ws://').replace('https://', 'wss://') + m.group(1).replace('&amp;', '&')

    async def run():
        import websockets
        replies = []
        async with websockets.connect(url) as ws:
            for msg in messages:
                await ws.send(json.dumps(msg))
                try:
                    replies.append(json.loads(await asyncio.wait_for(ws.recv(), 3)))
                except asyncio.TimeoutError:
                    replies.append(None)
        return replies
    return asyncio.run(run())


def export_wide_row(base, session_code):
    """The participant's row of oTree's wide export (the one participant)."""
    import csv
    import io
    r = requests.get(base + '/api/export_wide', params={'session_code': session_code})
    r.raise_for_status()
    rows = list(csv.DictReader(io.StringIO(r.text)))
    return rows[0] if rows else {}
ATTEST_ANSWER = 'aria-label="Next: this is my own answer"'
ATTEST_DECISION = 'aria-label="Next: this is my own decision"'

_failures = []


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


# The quiz answers come from quiz_answers.py — ONE derivation from
# intro/quiz_items.py, shared by every walker that has to pass or fail the quiz
# (this file's loader used to live here; it is now the shared implementation, so
# it cannot drift from the copies the other suites once each kept). Loaded by
# path there, not `from intro.quiz_items import …`, because this test drives a
# SEPARATE server process and must not configure oTree; deriving the answers
# rather than reading the page's DEBUG solutions also means a quiz that stopped
# sending its solutions, or sent the wrong ones, cannot make this test agree.
from quiz_answers import CORRECT, WRONG  # noqa: E402


def page_name(url):
    """/p/<code>/<app>/<PageName>/<index> -> PageName (None off the flow)."""
    parts = str(url).split('?')[0].strip('/').split('/')
    # tolerate an absolute URL: find the '/p/' segment
    if 'p' in parts:
        i = parts.index('p')
        if len(parts) >= i + 5:
            return parts[i + 3]
    return None


def participant_code(url):
    parts = str(url).split('?')[0].strip('/').split('/')
    if 'p' in parts:
        i = parts.index('p')
        if len(parts) >= i + 2:
            return parts[i + 1]
    return None


def create_room_session(base, config, label, extra=None):
    """Create a session BOUND TO THE ROOM, with one participant."""
    r = requests.post(base + '/api/sessions', json={
        'session_config_name': config,
        'num_participants': 1,
        'room_name': ROOM,
        'modified_session_config_fields': {
            'prolific_screenout_return_url': CONFIGURED_RETURN_URL,
            **(AIDETECTION_FIELDS if AIDETECTION_ON else {}),
            **(extra or {})},
    })
    r.raise_for_status()
    return r.json()


def session_config(base, session_code):
    r = requests.post(base + f'/api/get_session/{session_code}', json={})
    r.raise_for_status()
    return r.json()['config']


def exported_state(base, session_code, names):
    """participant.<name> cells of the (one) participant's row in oTree's
    wide export (/api/export_wide: what an analyst downloads; the devserver
    asks no REST key). Dict cells (oTree writes the repr) parsed back."""
    import ast
    import csv
    import io
    r = requests.get(base + '/api/export_wide', params={'session_code': session_code})
    r.raise_for_status()
    rows = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))
    if len(rows) < 2:
        return {}
    cell = dict(zip(rows[0], rows[1]))
    out = {}
    for n in names:
        v = cell.get(f'participant.{n}', '')
        if v[:1] in ('{', '['):
            try:
                v = ast.literal_eval(v)
            except (ValueError, SyntaxError):
                pass
        out[n] = v
    return out


def participant_state(base, session_code, names):
    """Participant fields read back over the REST API (the authoritative record)."""
    r = requests.post(base + f'/api/get_session/{session_code}',
                      json={'participant_vars': list(names)})
    r.raise_for_status()
    parts = r.json()['participants']
    return parts[0] if parts else {}


def enter_room(session_obj, label):
    """Enter through the room, exactly as a recruitment link does.

    `welcome_page_ok=1` is what oTree's own room welcome page adds when the
    participant clicks through it (otree/views/participant.py:
    AssignVisitorToRoom renders that page first and assigns a row only on the
    second request). This skips the click, not the assignment — and the
    assignment is the label lookup that identity.py guards.
    """
    s = requests.Session()
    s.headers['User-Agent'] = DESKTOP_UA
    base = session_obj['_base']
    r = s.get(f'{base}/room/{ROOM}?participant_label={label}&welcome_page_ok=1',
              allow_redirects=True)
    return s, r


def journey(base, config, label, extra=None, dump_key=None):
    """Drive ONE participant all the way through, and assert they finished."""
    lab = config == 'lab'
    misconfig = bool(extra)
    section(f'{config}: one participant, room entry to the final page'
            + (f' (MISCONFIGURED lab: {extra})' if misconfig else ''))
    created = create_room_session(base, config, label, extra)
    created['_base'] = base
    session_code = created['code']
    cfg = session_config(base, session_code)
    rounds = int(cfg['num_experimental_rounds'])
    # THE REAL ROUND COUNT, read from the session's own config — never a
    # literal here, or this test silently stops matching the study it drives.
    check(rounds >= 1, f'the session runs its configured {rounds} round(s)')

    s, r = enter_room(created, label)
    check(r.status_code == 200, f'room entry: HTTP {r.status_code}')
    p_code = participant_code(r.url)
    check(p_code is not None,
          f'room entry assigned a participant row ({p_code}) at {r.url}')

    seen = []                 # every page name, in the order the participant met it
    ai_note_pages, ai_marker_pages = [], []   # AI detection markup, per page met
    live_before, trace_keys, attest_pages = [], [], []   # iteration 2
    texts = []                                  # (page, visible text), the baseline compare
    lab_visible_ai, lab_unarmed, lab_marker_modes = [], [], set()   # the lab rule
    focus_replies = marker_replies = None
    focus_trace_pages = []
    # the input tracer runs on every page in BOTH profiles (2026-12-07), so
    # every walk carries each page's stream as inputtrace.js would
    recorders_on = True
    tracer_pages = []
    quiz_failed_once = False
    answers = {}
    for step in range(400):
        if r.status_code >= 500:
            check(False, f'HTTP {r.status_code} on {page_name(r.url)}: '
                         f'{r.text[:300]}')
            return
        name = page_name(r.url)
        if name is None:
            check(False, f'walked off the participant flow at {r.url}')
            return
        seen.append(name)
        if 'id="ai_notice_note"' in r.text:
            ai_note_pages.append(name)
        _sr = js_vars_of(r.text).get('SCREENREC') or {}
        if (_sr.get('trig') or {}).get('ai_marker'):
            ai_marker_pages.append(name)
        if name in BEFORE_PAGES and 'id="otree-live"' in r.text:
            live_before.append(name)
        texts.append((name, visible_text(r.text)))
        if 'INPUTTRACE' in js_vars_of(r.text):
            tracer_pages.append(name)
        if lab:
            if any(v in r.text for v in VISIBLE_AI):
                lab_visible_ai.append(name)
            jv = js_vars_of(r.text)
            sr = jv.get('SCREENREC') or {}
            if ((sr.get('trig') or {}).get('ai_marker') or {}).get('level'):
                lab_marker_modes.add(sr['trig']['ai_marker']['level'])
            tm = (sr.get('trig') or {}).get('tab') or {}
            # THE LAB SINCE 2026-12-07 (the screen recorder): the tab trigger
            # runs on every monitored page UNARMED, at 'record', with no UI
            if name not in BEFORE_PAGES and name not in ('Results', 'Ended') and not (
                    tm.get('level') == 'record' and tm.get('ui') is False):
                lab_unarmed.append(name)
            if name == 'instructing' and focus_replies is None:
                # three hidden-tab departures past the threshold on the page's
                # real socket, as screenrec.js sends them; and (misconfigured)
                # two AI-panel showings
                idx = sr.get('pi')
                focus_replies = live_send(base, r.text, [
                    {'type': 'screenrec', 'pi': idx, 'load': sr.get('load'), 'seq': i + 1,
                     'ev': [[5000 * (i + 1), 'D', f'journey-f{i}', 4000, 'h', i + 1]]}
                    for i in range(LAB_FOCUS_LOSSES)])
                if misconfig:
                    marker_replies = live_send(base, r.text, [
                        {'type': 'agent_marker', 'event_id': f'journey-m{i}', 'phase': 'shown',
                         'marker': 'claude_icon', 'ms': 5, 't': 1, 'page_index': idx}
                        for i in range(2)])
        if ((ATTEST_ANSWER in r.text or ATTEST_DECISION in r.text)
                and 'value="Next" class="next-button"' in r.text):
            attest_pages.append(name)
        # the page-trace key pagetrace.js builds: '<app in URL>/<Page>#<index>'
        _parts = str(r.url).split('?')[0].strip('/').split('/')
        _i = _parts.index('p') if 'p' in _parts else -1
        trace_key = (f'{_parts[_i + 2]}/{_parts[_i + 3]}#{_parts[_i + 4]}'
                     if _i >= 0 and len(_parts) >= _i + 5 else None)
        if trace_key and trace_key not in trace_keys:
            trace_keys.append(trace_key)
        if name in ('Results', 'Ended'):
            _it = js_vars_of(r.text).get('INPUTTRACE') or {}
            if recorders_on and trace_key and _it:
                # Results is never submitted: its stream goes by the tracer's beacon
                s.post(base + '/inputtrace_beacon', data=json.dumps(
                    {'pc': p_code, 'load': _it.get('load'), 'pi': _it.get('pi'), 'pg': _it.get('pg'),
                     'b': [[1, [[0, 'L', {'t0': 1}], [5, 'X', 'link']]]]}))
            break             # a terminal page: stop here and inspect the record

        fp = FormParser()
        fp.feed(r.text)
        if not fp.found_form:
            check(False, f'dead end: no form and no ending on {name} ({r.url})')
            return

        overrides = {}
        if name == 'quiz':
            if not quiz_failed_once:
                # THE DELIBERATE FAILURE — part of the journey, not a variant.
                overrides = dict(WRONG)
                overrides['redoinstructions'] = '0'
            else:
                overrides = dict(CORRECT)
                overrides['redoinstructions'] = '0'
        elif name == 'ConfirmProlificID':
            # CONFIRM THE PRE-FILLED ID, which is what a real participant does
            # (the field arrives filled from the room label; they submit it
            # as-is). Left to the generic walker this box gets filler text,
            # which the page then CLAIMS AS THE LABEL — so the journey would
            # end with a participant whose recruitment id had been overwritten
            # by the test. That is a walker artefact, not app behaviour, and
            # it must not be baked in here.
            check(f'value="{label}"' in r.text,
                  f'the id from the room link is pre-filled on the '
                  f'confirmation page ({label})')
            overrides['participant_id_external'] = label
        elif name == 'AISelfReport':
            overrides['ai_self_report'] = 'no'
        if AIDETECTION_ON and name == 'TabMonitorAgree':
            check('name="ai_agree"' in r.text, 'AI DETECTION ON: the agreement page carries the required AI tick')
            overrides['ai_agree'] = 'True'

        payload = build_payload(fp.inputs, overrides, answers, warn=False)
        _sr = js_vars_of(r.text).get('SCREENREC') or {}
        if _sr and 'name="slider_payoff_points"' in r.text:
            # the task page: what screenrec.js's form channel adds at the
            # submit (one 1.5 s window blur), from which the server derives
            # the focus trace (2026-12-07; focus_trace.js is gone)
            focus_trace_pages.append(name)
            payload['screenrec_final'] = json.dumps({
                'load': _sr.get('load'), 'pi': _sr.get('pi'), 'pg': _sr.get('pg'),
                'b': [[1, [[0, 'L', {}], [100, 'B'], [1600, 'F'], [2000, 'X', 'submit']]]]})
        _it = js_vars_of(r.text).get('INPUTTRACE') or {}
        if recorders_on and trace_key and _it:
            # what inputtrace.js's form channel adds at the submit (a hidden
            # input the script creates, so not a parsed input); the server
            # derives page_trace / page_watch from it
            payload['inputtrace_final'] = json.dumps({
                'load': _it.get('load'), 'pi': _it.get('pi'), 'pg': _it.get('pg'),
                'b': [[1, [[0, 'L', {'t0': 1}], [5, 'X', 'submit']]]]})
        post_url = fp.action if (fp.action and fp.action.startswith('http')) else r.url
        r = s.post(post_url, data=payload, allow_redirects=True)

        if name == 'quiz' and not quiz_failed_once:
            quiz_failed_once = True
            # THE FAILURE MUST HAVE ACTUALLY FAILED. A wrong submission that
            # sailed through would leave every later assertion here passing
            # while the retry path was never walked at all — the same
            # "did my setup take effect?" trap as in identity_test.py.
            check(page_name(r.url) == 'quiz',
                  f'a WRONG quiz submission re-renders the quiz rather than '
                  f'advancing (now on {page_name(r.url)})')
            check(r.status_code < 500,
                  f'the re-render is not an error page (HTTP {r.status_code})')
            check('otree-form-errors' in r.text,
                  'the re-rendered quiz carries oTree\'s validation error')
            st = participant_state(base, session_code,
                                   ['comprehension_failed_attempts', 'comprehension_disqualified'])
            check(st.get('comprehension_failed_attempts') == 1,
                  f'the failure was RECORDED (comprehension_failed_attempts='
                  f'{st.get("comprehension_failed_attempts")!r}, expected 1)')
            check(not st.get('comprehension_disqualified'),
                  'one failure does not disqualify (the threshold is higher)')
    else:
        check(False, 'exceeded the step budget without reaching an ending')
        return

    final = seen[-1]
    # NOT A TEXT MATCH. "Back to Prolific" appears on Ended.html as well as
    # Results.html, so the page NAME is what distinguishes finishing from
    # being thrown out.
    check(final == 'Results',
          f'the participant reached RESULTS, not an early ending (got {final})')

    # THE REAL ROUND COUNT, WALKED. Not "a task page appeared" — every round.
    check(seen.count('GameStart') == rounds,
          f'walked all {rounds} task rounds (saw {seen.count("GameStart")} '
          f'GameStart pages)')
    check(seen.count('payoff') == rounds,
          f'…and all {rounds} payoff pages (saw {seen.count("payoff")})')
    check(seen.count('quiz') == 2,
          f'the quiz was met twice: failed once, then passed '
          f'(saw {seen.count("quiz")})')

    # EVERY SCREEN IN THE REAL ORDER, asserted as the whole sequence rather
    # than a spot check, so a page that quietly stops being displayed (or a
    # new one that slips in) fails here.
    if config == 'prolific':
        # THE AGREEMENT PAGE COMES BEFORE THE INSTRUCTIONS AND THE QUIZ, not
        # after them (moved out of `intro` on 2026-08-12 — see
        # `before.TabMonitorAgree`). If this list ever goes back to having
        # 'TabMonitorAgree' after 'quiz', the tab monitor is once again arming
        # only once the comprehension check is over, and the instructions and
        # the quiz are unmonitored.
        # DotBiGate is the bot-detection visual gate, after the tab-monitor
        # agreement (bucket A, Prolific only). If it ever moves before the
        # agreement, the monitor is arming after the gate — keep the order. The
        # results-stage checkbox honeypot lives ON Results (recorded over the
        # live socket), so it adds no page to the sequence.
        expected = (['welcome', 'ConfirmProlificID', 'TabMonitorAgree', 'DotBiGate',
                     'instructing', 'quiz', 'quiz']
                    + TASK_PAGES * rounds + ['Results'])
    else:
        # No DotBiGate in the lab (bucket A is inert there).
        expected = (['startpage', 'welcome', 'instructing', 'quiz', 'quiz']
                    + TASK_PAGES * rounds
                    + ['Demographics', 'Results'])
    if AIDETECTION_ON:
        expected = expected[:-1] + ['AISelfReport', 'Results']
    if TEXT_DUMP:
        # keyed with the treatment cell: the instructions are cell-specific and
        # the cell is drawn at random on arrival (before/treatment_assignment.py)
        _text_dump[dump_key or label] = dict(
            config=config, treatment_group=participant_state(
                base, session_code, ['treatment_group']).get('treatment_group'),
            pages=texts)
    check(seen == expected,
          f'every screen in the real order\n'
          f'      expected: {expected}\n'
          f'      saw     : {seen}')

    # AI DETECTION: present on every page when on, on none when off (the
    # absence is only evidence next to the presence; run the suite both ways).
    if AIDETECTION_ON:
        check(ai_note_pages == seen,
              f'AI DETECTION ON: the hidden AI notice is on every page '
              f'(missing on {[p for p in seen if p not in ai_note_pages]})')
        before_met = [p for p in seen if p in BEFORE_PAGES]
        check(set(ai_marker_pages) >= {'instructing', 'quiz'} | set(TASK_PAGES) | set(before_met)
              and not set(ai_marker_pages) & {'Results', 'Ended'},
              f'AI DETECTION ON: the AI-panel watcher is configured on the monitored '
              f'pages and (pre-agreement, record-only) on the `before` pages, not on the '
              f'ending (on {sorted(set(ai_marker_pages))})')
        check(live_before == before_met,
              f'AI DETECTION ON: every `before` page opens its live socket '
              f'({live_before} of {before_met})')
        st_t = participant_state(base, session_code, ['page_trace', 'ai_notice_shown'])
        check(not st_t.get('page_trace'),
              'AI DETECTION ON: participant.vars holds no page_trace (built at export since 2026-12-07)')
        stored = exported_state(base, session_code, ['page_trace']).get('page_trace') or {}
        check(trace_keys and all(k in stored for k in trace_keys),
              f'AI DETECTION ON: the export\'s page_trace has an entry for every page of the '
              f'sequence, the `before` pages included (missing {[k for k in trace_keys if k not in stored]}'
              f' of {len(trace_keys)})')
        check(st_t.get('ai_notice_shown') is True, 'AI DETECTION ON: ai_notice_shown recorded')
    elif not lab:
        check(not ai_note_pages and not ai_marker_pages,
              f'AI DETECTION OFF: no page carries the AI notice or the watcher '
              f'(note on {ai_note_pages}, watcher on {ai_marker_pages})')
        check(not live_before,
              f'AI DETECTION OFF: no `before` page opens a live socket ({live_before})')
        st_t = participant_state(base, session_code, ['page_trace', 'input_log'])
        ex = exported_state(base, session_code, ['page_trace', 'page_watch'])
        check(not st_t.get('page_trace') and ex.get('page_trace') == '' and ex.get('page_watch') == '',
              'AI DETECTION OFF: no page trace stored or exported (page_trace / page_watch off)')
        check(seen and tracer_pages == seen,
              f'AI DETECTION OFF (the shipped Prolific profile): the input tracer is configured on '
              f'EVERY page, welcome to the end ({len(tracer_pages)} of {len(seen)}; missing '
              f'{[n for n in seen if n not in tracer_pages]})')
        il = st_t.get('input_log') or {}
        idx_met = {k.split('#')[1] for k in trace_keys}
        idx_log = {k.split('#')[1].split('@')[0] for k in il}
        check(idx_met and idx_met <= idx_log,
              f'AI DETECTION OFF: its stream reached input_log for every page, the `before` pages by '
              f'their POST (missing indexes {sorted(idx_met - idx_log)} of {len(idx_met)})')
    if lab:
        lab_checks(base, session_code, seen, ai_note_pages, ai_marker_pages, live_before,
                   trace_keys, lab_visible_ai, lab_unarmed, lab_marker_modes, focus_replies,
                   marker_replies, focus_trace_pages, rounds, misconfig, texts)
    # THE ONE MODULE ON BY DEFAULT (Julian, 2026-12-07): the hidden attestation
    # on the decision buttons, which still read "Next". Run either way.
    check({'quiz', 'GameStart'} <= set(attest_pages),
          f'the hidden attestation is on the quiz and task Next buttons, which still '
          f'read "Next" (on {sorted(set(attest_pages))})')

    # THE ASSERTION THE WHOLE TEST EXISTS FOR.
    st = participant_state(base, session_code,
                           ['exit_code', 'comprehension_failed_attempts', 'payoff_vector',
                            'participant_id_external'])
    check(st.get('exit_code') == 1,
          f'EXIT CODE IS finished (1) — the participant actually completed '
          f'the study (got {st.get("exit_code")!r})')
    check(st.get('comprehension_failed_attempts') == 1,
          f'exactly one quiz failure is on the record '
          f'(comprehension_failed_attempts={st.get("comprehension_failed_attempts")!r})')
    check(len(st.get('payoff_vector') or []) == rounds,
          f'a payoff was recorded for every round '
          f'({len(st.get("payoff_vector") or [])} of {rounds})')
    check(st.get('label') == label,
          f'the row still carries the id it entered with '
          f'({st.get("label")!r})')
    if config == 'prolific':
        # The id payment is reconciled against, end to end: room link ->
        # confirmation page -> participant field.
        check(st.get('participant_id_external') == label,
              f'the confirmed id reached the payment field '
              f'({st.get("participant_id_external")!r})')


def settings_cells():
    """The treatment cells (settings.TREATMENT_CELLS), for the text baseline."""
    import settings
    return [c if isinstance(c, str) else c.get('name') for c in settings.TREATMENT_CELLS]


def lab_checks(base, session_code, seen, ai_note_pages, ai_marker_pages, live_before,
               trace_keys, lab_visible_ai, lab_unarmed, lab_marker_modes, focus_replies,
               marker_replies, focus_trace_pages, rounds, misconfig, texts):
    """THE LAB RULE on one finished lab journey (the lab cap, aidetection/triggers.py)."""
    tag = 'LAB (misconfigured)' if misconfig else 'LAB'
    check('TabMonitorAgree' not in seen, f'{tag}: no agreement page in the lab')
    check(not lab_visible_ai, f'{tag}: no page carries a visible AI statement, tick, overlay '
                              f'or modal (on {lab_visible_ai})')
    check(ai_note_pages == seen, f'{tag}: the hidden AI note is on every page '
                                 f'(missing on {[p for p in seen if p not in ai_note_pages]})')
    before_met = [p for p in seen if p in BEFORE_PAGES]
    check(live_before == before_met and set(before_met) <= set(ai_marker_pages),
          f'{tag}: every `before` page opens its socket and carries the watcher '
          f'({live_before} of {before_met})')
    check(lab_marker_modes == {'record'},
          f"{tag}: the AI-panel watcher runs in 'record' on every page ({sorted(lab_marker_modes)})")
    check(not lab_unarmed, f'{tag}: every monitored page runs the tab trigger unarmed, '
                           f'record-only, no UI (not on {lab_unarmed})')
    check(focus_replies is not None, f'{tag}: the focus losses went over the live socket')
    check(len(focus_trace_pages) == rounds,
          f'{tag}: every round\'s task page carries the screen recorder ({len(focus_trace_pages)} of {rounds})')
    names = ['tab_observed_count', 'tab_observed_log', 'tab_monitor_flag', 'tab_monitor_where',
             'tab_monitor_disqualified', 'tab_monitor_focus_loss_count', 'page_trace',
             'page_watch', 'agent_marker_log', 'agent_marker_count', 'agent_marker_disqualified',
             'ai_notice_shown', 'exit_code']
    st = participant_state(base, session_code, names)
    check(st.get('tab_observed_count') == LAB_FOCUS_LOSSES
          and len(st.get('tab_observed_log') or []) == LAB_FOCUS_LOSSES,
          f'{tag}: {LAB_FOCUS_LOSSES} focus losses recorded in tab_observed_count / _log '
          f'({st.get("tab_observed_count")!r})')
    check(st.get('tab_monitor_flag') == 'observed' and not st.get('tab_monitor_disqualified')
          and int(st.get('tab_monitor_focus_loss_count') or 0) == 0,
          f'{tag}: flag observed, nobody removed, the removal counter untouched '
          f'({st.get("tab_monitor_flag")}, {st.get("tab_monitor_where")})')
    check(not st.get('page_trace') and not st.get('page_watch'),
          f'{tag}: participant.vars holds no page_trace / page_watch (built at export since 2026-12-07)')
    ex = exported_state(base, session_code, ['page_trace', 'page_watch'])
    trace = ex.get('page_trace') or {}
    watch = ex.get('page_watch') or {}
    check(trace_keys and all(k in trace for k in trace_keys),
          f'{tag}: the export\'s page_trace has an entry for every page incl. the `before` pages '
          f'(missing {[k for k in trace_keys if k not in trace]} of {len(trace_keys)})')
    check(trace_keys and all(k in watch for k in trace_keys),
          f'{tag}: the export\'s page_watch has an entry for every page incl. the `before` pages '
          f'(missing {[k for k in trace_keys if k not in watch]} of {len(trace_keys)})')
    check(st.get('ai_notice_shown') is True, f'{tag}: ai_notice_shown recorded')
    log = st.get('agent_marker_log') or []
    if misconfig:
        check(marker_replies and all(r and (r.get('live_method_payload', r) or {}).get('action') == 'recorded'
                                     for r in marker_replies),
              f'{tag}: two AI-panel showings answered "recorded", never warned / removed '
              f'({[(r or {}).get("live_method_payload", r) for r in (marker_replies or [])]})')
        check(len(log) == 2 and all(e.get('mode') == 'record' for e in log)
              and not st.get('agent_marker_disqualified'),
              f"{tag}: the marker log holds both showings in 'record' mode, nobody removed ({log})")
    else:
        check(not log and not st.get('agent_marker_count') and not st.get('agent_marker_disqualified'),
              f'{tag}: the AI-panel marker log is empty (no assistant on this participant) ({log})')
    row = export_wide_row(base, session_code)
    deps = [row.get(f'main.{n}.player.focus_trace_departures') for n in range(1, rounds + 1)]
    check(deps == ['1'] * rounds,
          f'{tag}: the focus trace is stored for every round (export: {deps})')
    if TEXT_BASELINE and not AIDETECTION_ON:   # ON adds AISelfReport on purpose
        try:
            with open(TEXT_BASELINE) as fh:
                baseline = json.load(fh)
        except (OSError, ValueError) as e:
            baseline = None
            check(False, f'{tag}: could not read the text baseline ({e})')
        if baseline is not None:
            tg = participant_state(base, session_code, ['treatment_group']).get('treatment_group')
            got = [list(t) for t in texts]
            # the baseline's plain lab journeys in the SAME treatment cell
            cands = [e['pages'] for e in baseline.values()
                     if isinstance(e, dict) and e.get('config') == 'lab'
                     and e.get('treatment_group') == tg and len(e.get('pages') or []) == len(got)]
            best = min(cands, key=lambda b: sum(x != y for x, y in zip(b, got)), default=[])
            diff = [(i, b, g) for i, (b, g) in enumerate(zip(best, got)) if b != g]
            check(cands and not diff,
                  f'{tag}: every page reads exactly as before the lab rule (main 9ce071a), '
                  f'cell {tg!r}, {len(got)} pages vs {len(cands)} baseline journey(s) of that cell '
                  f'(first differences: {diff[:2]})')


def main():
    base = (sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:8000').rstrip('/')
    journey(base, 'prolific', 'JOURNEY_PRO_1')
    journey(base, 'lab', 'JOURNEY_LAB_1')
    journey(base, 'lab', 'JOURNEY_LAB_2', extra=LAB_MISCONFIG, dump_key='lab_misconfigured')
    if TEXT_DUMP:
        # a baseline needs a plain lab journey in EVERY treatment cell: walk
        # more until each cell has one (the cell is drawn on arrival)
        cells = set(settings_cells())
        for n in range(3, 11):
            have = {e['treatment_group'] for e in _text_dump.values()
                    if e['config'] == 'lab' and len(e['pages']) > 5}
            if cells <= have:
                break
            journey(base, 'lab', f'JOURNEY_LAB_{n}')
        with open(TEXT_DUMP, 'w') as fh:
            json.dump(_text_dump, fh, indent=1)
        print(f'  visible text written to {TEXT_DUMP}')

    section('SUMMARY')
    if _failures:
        print(f'  {len(_failures)} CHECK(S) FAILED:')
        for f in _failures:
            print(f'    - {f}')
        return 1
    print('  THE PARTICIPANT FINISHED — all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
