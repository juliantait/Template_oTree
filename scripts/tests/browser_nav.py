"""Waiting for a submit to REALLY navigate, in a Playwright browser test.

THE RACE. `page.wait_for_load_state('load')` returns at once if the CURRENT
document is already loaded, which it is right after a submit is triggered. So a
test that submits, waits that way and then reads `page.url` or the page text
can still be looking at the page it just submitted. In Chromium, Playwright's
own `locator.click()` waits for a navigation it starts, which hides the race;
it shows (1) in WebKit, which can report the old URL for a moment after a
click, and (2) in every engine when page JavaScript submits a moment after the
trigger returns (after a check, a dialog, a timer): there is no navigation yet
for Playwright to wait for. The symptom is a walker that "stalls" on a page it has
in fact left, or asserts against the wrong page. Ported from the Experts study,
where a WebKit clickthrough stalled on the consent and agreement pages this way.

Two helpers, for the two kinds of submit. `submit` is a Playwright locator
(clicked) or any callable that triggers the submit (a key press, a script).

  * `nxt_leaving(page, name, submit)`: a submit that MUST move on to another
    page. Waits until the URL no longer contains `/<name>/`. Not for a page
    that may re-render with an error: that keeps the URL and would time out.
  * `click_new_doc(page, submit)`: a submit that always loads a new document
    but may come back to the SAME URL (oTree re-renders a page that failed
    validation at its own URL: a wrong quiz answer, a wrong DOT-BI answer).
    Marks the old document and waits until the mark is gone. Only for submits
    that always navigate: a client-side block (a required field, a JS check
    that stops the submit) keeps the old document and times out.

See .claude/skills/writing-tests/SKILL.md (Rendering checks).
"""


def _trigger(submit):
    if callable(submit):
        submit()
    else:
        submit.click()


def nxt_leaving(page, name, submit, timeout=20000):
    """Trigger `submit`, then wait until the URL has left page `name` and the
    new page has loaded."""
    _trigger(submit)
    page.wait_for_url(lambda url: f'/{name}/' not in url, timeout=timeout)
    page.wait_for_load_state('load')


def click_new_doc(page, submit, timeout=20000):
    """Trigger `submit` and wait until a NEW document has loaded, also when
    the server answers with the same URL."""
    page.evaluate('window.__browserNavOldDoc = true')
    _trigger(submit)
    page.wait_for_function('() => !window.__browserNavOldDoc', timeout=timeout)
    page.wait_for_load_state('load')
