#!/usr/bin/env python
"""The quiz_show_wrong tester switch: which items a failed attempt marks.

    python scripts/tests/quiz_show_wrong_test.py

Boots oTree in-process (production mode, throwaway database) and drives the
real quiz over the ASGI stack, the same way quiz_attempt_log_test.py does.
Study-agnostic: answers come from intro/quiz_items.py via quiz_answers.py.

THE PARTICIPANT IT IS ABOUT. With the switch on (a test phase), a tester who
fails the quiz sees "This answer is not correct." under each item they got
wrong, and nothing that gives the right answer away. With it off (the real
study, and any session frozen before the key existed) the error names no item.
The marks belong to the failed attempt's own re-render only: a reload, a pass
or the lab's round-2 retry quiz shows none.

  1. ON: exactly the wrong items are marked, each under its own options; the
     submitted answer is kept; no solution reaches the page; the in-memory
     hand-over is empty again after the render.
  2. ON: a reload (plain GET) of the failed quiz marks nothing.
  3. OFF (shipped default): the same failed submit marks nothing, while the
     error banner is there (the paired presence).
  4. FROZEN: a session whose stored config lacks the key marks nothing and
     does not 500.
  5. ON + comprehension DQ: the ejecting submit leaves no entry behind.
  6. ON, lab re-read pass: the round-2 retry quiz is unmarked.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from otree_inprocess import boot, path_of, page_name_of  # noqa: E402

ot = boot(production=True)

_failures = []
NOTE = 'This answer is not correct.'


def check(cond, msg):
    print(f'  [{"PASS" if cond else "FAIL"}] {msg}')
    if not cond:
        _failures.append(msg)
    return bool(cond)


def section(title):
    print(f'\n=== {title} ===')


PAYLOAD = {
    'welcome': {'consent': 'True', 'is_mobile': '', 'device_info_json': '',
                'participant_id_url': ''},
    'instructing': {},
}


def walk_to_quiz(client, code, limit=20):
    resp = client.get(f'/InitializeParticipant/{code}', allow_redirects=True)
    for _ in range(limit):
        page = page_name_of(path_of(resp))
        if page == 'quiz' or page is None:
            return resp
        resp = client.post(path_of(resp), data=PAYLOAD.get(page, {}),
                           allow_redirects=True)
    raise AssertionError('never reached the quiz')


def notes(html):
    return html.count('class="quiz-wrong"')


def marked_fields(html, fields):
    """The quiz fields whose options are followed by a note before the next
    question starts (the raw HTML order: label <p>, options, note)."""
    marked = []
    for i, field in enumerate(fields):
        start = html.find(f'name="{field}"')
        if start < 0:
            continue
        nxt = len(html)
        if i + 1 < len(fields):
            j = html.find(f'name="{fields[i + 1]}"', start)
            nxt = j if j >= 0 else nxt
            # the next question's label <p> comes before its inputs
            p = html.rfind('<p>', start, nxt)
            nxt = p if p >= 0 else nxt
        else:
            k = html.find('name="redoinstructions"', start)
            nxt = k if k >= 0 else nxt
        if 'class="quiz-wrong"' in html[start:nxt]:
            marked.append(field)
    return marked


def main():
    import intro
    from intro.quiz_items import QUIZ_ITEMS
    from quiz_answers import CORRECT, WRONG

    fields = [item['field'] for item in QUIZ_ITEMS]
    correct = dict(CORRECT)
    first, last = fields[0], fields[-1]
    one_wrong = dict(correct, **{first: WRONG[first]})
    two_wrong = dict(correct, **{first: WRONG[first], last: WRONG[last]})
    client = ot.client()

    section('1. ON: exactly the wrong items are marked, under their own options')
    s_on = ot.create_session('lab', num_participants=3,
                             modified_session_config_fields={'quiz_show_wrong': True})
    c_on = ot.participant_codes(s_on)
    resp = walk_to_quiz(client, c_on[0])
    check(notes(resp.text) == 0, 'the first view of the quiz marks nothing')
    resp = client.post(path_of(resp), data=one_wrong, allow_redirects=True)
    html = resp.text
    check(resp.status_code == 200 and page_name_of(path_of(resp)) == 'quiz',
          f'the failed submit re-renders the quiz ({resp.status_code})')
    check(notes(html) == 1, f'one wrong item, one note (got {notes(html)})')
    check(marked_fields(html, fields) == [first],
          f'the note sits under the wrong item {first!r} (got {marked_fields(html, fields)})')
    check(NOTE in html, f'it says {NOTE!r}')
    check(re.search(rf'value="{re.escape(WRONG[first])}"[^>]*checked|checked[^>]*value="{re.escape(WRONG[first])}"', html) is not None,
          'the submitted (wrong) answer is still selected')
    check('quiz-solutions-data' not in html and 'correct answer' not in html.lower(),
          'nothing on the page gives the right answer away (production)')
    check(c_on[0] not in intro._WRONG_FIELDS,
          'the hand-over entry was consumed by the render')

    if len(fields) >= 2:
        resp = client.post(path_of(resp), data=two_wrong, allow_redirects=True)
        check(sorted(marked_fields(resp.text, fields)) == sorted({first, last})
              and notes(resp.text) == 2,
              f'two wrong items, two notes, each under its own item '
              f'(got {marked_fields(resp.text, fields)})')

    section('2. ON: a reload of the failed quiz marks nothing')
    reload_ = client.get(path_of(resp))
    check(page_name_of(path_of(reload_)) == 'quiz' and 'name="' + first + '"' in reload_.text,
          'the reload shows the quiz')
    check(notes(reload_.text) == 0, f'and no note (got {notes(reload_.text)})')
    passed = client.post(path_of(reload_), data=correct, allow_redirects=True)
    check(page_name_of(path_of(passed)) != 'quiz',
          'the correct answers still pass with the switch on (pass rule unchanged)')

    section('3. OFF (the shipped default): no item is named')
    s_off = ot.create_session('lab', num_participants=1)
    check(s_off.config.get('quiz_show_wrong') is False,
          'a session from the shipped config runs with quiz_show_wrong False')
    resp = walk_to_quiz(client, ot.participant_codes(s_off)[0])
    resp = client.post(path_of(resp), data=one_wrong, allow_redirects=True)
    check('One or more quiz answers are wrong' in resp.text,
          'the failed submit shows the quiz error (the paired presence)')
    check(notes(resp.text) == 0 and NOTE not in resp.text,
          f'and marks no item (got {notes(resp.text)})')

    section('4. FROZEN: a session stored without the key reads OFF')
    s_fz = ot.create_session('lab', num_participants=1,
                             modified_session_config_fields={'quiz_show_wrong': True})
    removed = ot.strip_config_keys(s_fz, ['quiz_show_wrong'])
    check(removed == ['quiz_show_wrong'], 'the key was stripped from the stored config')
    resp = walk_to_quiz(client, ot.participant_codes(s_fz)[0])
    resp = client.post(path_of(resp), data=one_wrong, allow_redirects=True)
    check(resp.status_code == 200 and 'One or more quiz answers are wrong' in resp.text,
          f'the failed submit re-renders with the error, no 500 ({resp.status_code})')
    check(notes(resp.text) == 0, 'and marks nothing (the shipped default, False)')

    section('5. ON + comprehension DQ: the ejecting submit leaves nothing behind')
    s_dq = ot.create_session('lab', num_participants=1, modified_session_config_fields={
        'quiz_show_wrong': True, 'quiz_comprehension_dq': True, 'quiz_reread': False})
    code = ot.participant_codes(s_dq)[0]
    threshold = int(s_dq.config['quiz_comprehension_max_failures'])
    resp = walk_to_quiz(client, code)
    for _ in range(threshold):
        resp = client.post(path_of(resp), data=one_wrong, allow_redirects=True)
    check(page_name_of(path_of(resp)) != 'quiz'
          and ot.participant_vars(code).get('comprehension_disqualified'),
          f'the {threshold}th wrong submit disqualified and left the quiz '
          f'(now {page_name_of(path_of(resp))})')
    check(code not in intro._WRONG_FIELDS,
          'no hand-over entry is left for the ejected participant')

    section('6. ON, lab re-read pass: the retry quiz (round 2) is unmarked')
    code = c_on[2]
    threshold = int(s_on.config['quiz_comprehension_max_failures'])
    resp = walk_to_quiz(client, code)
    for _ in range(threshold):
        resp = client.post(path_of(resp), data=one_wrong, allow_redirects=True)
    check(notes(resp.text) == 1, 'the failing attempts are marked (switch on)')
    resp = client.post(path_of(resp), data=dict(one_wrong, redoinstructions='1'),
                       allow_redirects=True)
    for _ in range(5):
        if page_name_of(path_of(resp)) == 'quiz':
            break
        resp = client.post(path_of(resp), data={}, allow_redirects=True)
    check(page_name_of(path_of(resp)) == 'quiz'
          and ot.participant_vars(code).get('comprehension_reread_used'),
          f'the re-read pass (offer taken) leads back to the quiz ({path_of(resp)})')
    check(notes(resp.text) == 0, f'and the retry quiz marks nothing (got {notes(resp.text)})')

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
