# Decisions: Entry, device gate and identity

Read when you touch the room, the device check and its screen-out, or how a participant is identified.
Part of the template's decision log; how to read and write an entry is in
[`README.md`](README.md). Newest first.

---

## The device-lock overlay offers a way back to Prolific; the lock stays on — 2026-12-06

Decided by Julian. The lock stays **on by default**, but somebody who truly
cannot get back to the device they started on had no way to leave: no link, no
code, their place held until Prolific timed it out (the limbo the per-ending
codes were introduced to end, participant_flow.md 2026-08-15). This reverses the
"No way off the overlay" bullet of the entry below.

- **Prolific only, and only with a real code.** Shown when the session is a
  Prolific study and `prolific_device_code` is set and not a placeholder
  (`devicelock.leave_url`). The lab has an experimenter to ask; a placeholder
  would send the participant to a URL that pays nobody, so nothing new shows.
- **The device code, through its one builder.** The leave redirects to
  `common.prolific_screenout_return_url`, the URL the screen-out page's way out
  already uses. On Prolific's side the reason is the same (this device cannot
  do the study). *Rejected:* a sixth completion code for this population. It
  would add a code every study must create and the prelaunch guard must check,
  for a split the exit code already keeps in our data.
- **Its own exit code, `-10` `device_lock_left`.** Not `-4`: `-4` is the
  clearable "turned away at entry" bucket (`when='entry'`, reverts to `0` on an
  accepted device before consent); a leaver is past consent, final, and chose
  it. Collapsing them would put post-consent leavers in the entry counts and
  make the one revertible code mean two things. `-7` to `-9` are held for the
  AI-detection port merging separately, so `-10` is the next free code.
- **A POST, answered by the lock itself.** One hidden field on a plain form, so
  it works without JavaScript; `DeviceLockedPage.inner_dispatch` handles it
  before any page code and answers **303** (starlette's default 307 would
  repeat the POST at Prolific). Honoured only on a request the lock is
  blocking: the same field on the allowed device's POST is ignored.
- **Final.** `common.left_from_device_lock` joins `removed_from_study` and
  `before._leaving_study`, and `outro.ending_reason` gains `device_left`, so a
  leaver who opens the link again (on either device) is walked to `Ended`
  ("You chose to end the study because you could not continue on the device
  you started on"), whose link carries the device code, never the completion
  code.
- **Same register as the screen-out exit:** the quiet `.exit-button`, and copy
  that says it is final ("Once you return it you cannot take part again, even
  on the device you started on"). The primary ask stays "go back to your
  device".

**Enforced:** `scripts/tests/device_lock_test.py` §H/H2/H3 (red without the
change: the form, the 303 and the exit code), `scripts/tests/blockov_render_check.py`
leg 5 (JavaScript off, a real tap at 320x568, the 303 caught before it leaves
the machine, exit `-10` read back over REST).

---

## After consent an excluded device is held on an overlay, not screened out — 2026-12-06

Ported from the Experts study (commit 648d5ea, `common/devicelock.py`). The soft
wall stops at consent by design, which left a hole: somebody who consents on a
laptop and then opens the study link on a phone carried on, mid-task, on the
device the study said it cannot use. `core/devicelock.py` (switch
`prolific_device_lock`, shipped **on**) serves such a request the shared
blocking overlay ("Please continue on the device you started on") instead of the
page, GET and POST, before any page code runs.

- **It is not a second screen-out.** No exit code, no `screenout_*` field, no
  screen-out history; the soft wall's "after consent the check never applies
  again" still holds for the screen-out, and `screenout_softwall_test.py` §5 now
  pins both halves (lock off: the phone completes; lock on: overlay, screen-out
  untouched, the computer completes). Collapsing the two would have put `-4` on
  people half-way through a study.
- **One classifier, one predicate.** Blocking uses `common.classify_device` and
  `common.device_screens_out`, the entry check's own, so the lock can never
  block a type the entry admits, and an UNDETERMINED header is served (blocking
  needs positive evidence, the same asymmetry). With the shipped allow-list it
  blocks nobody, which is why it ships on: it acts only through the allow-list
  a study already chose.
- **Read with `common.flag`** (missing = off): a session created before the key
  keeps the behaviour it was created with. *Rejected:* the Experts reading
  through the safe accessor (missing = the shipped default, on), which would
  change a running session's behaviour on deploy.
- ~~**No way off the overlay.** The only Prolific link for a device problem is the
  screen-out's request-return code; offering it mid-study would invite ending a
  participation that is half done.~~ SUPERSEDED 2026-12-06 by the entry above:
  on Prolific the overlay now offers that way out, as the quiet control.
- **Not applied** once the exit code is no longer 0 (they may read their ending
  anywhere), nor before consent.
- **`device_lock_switched` stays out of `tab_monitor_flag`.** Experts ranked a
  device switch inside its attention flag; here the tab monitor's flag names
  the tab monitor only (data_export.md, family-first naming), so the switch is
  its own column.
- Where: `devicelock.DeviceLockedPage.inner_dispatch`, inherited by every
  `MonitoredPage` and by `before`'s `ConfirmProlificID`, `TabMonitorAgree` and
  `DotBiGate`. The consent page itself stays a plain `Page`.

**Enforced:** `scripts/tests/device_lock_test.py` (red with the hook disabled:
13 checks), `screenout_softwall_test.py` §5, `blockov_render_check.py` leg 4 (the
page measured with JavaScript off on two phone sizes), `frozen_config_test.py`
(`prolific_device_lock` in `STRIPPED`).

---

## The single oTree room was renamed `experiment` → `study`, so the URL reads `/room/study` — 2026-08-17

Decided by Julian. The participant-facing room URL is the one bit of plumbing a
participant actually sees (it goes in the Prolific study link and on printed lab
sheets), so its name should be neutral — not `experiment`, which reads as jargon,
and deliberately not anything that commits the URL to a lab or an online framing.
`study` is the right neutral word for both: it is what Prolific already calls the
thing, and a lab participant reading `/room/study` is not misled either. The
display name moved in step: `Experimental Session` → `Study Session`.

There is still exactly **ONE** room. This is the whole point — the same room
serves both study types (`prolific` and `lab`); the study type is one of the
three orthogonal controls resolved in `settings.py`, and it is not the room's job
to encode it. A second room for lab-vs-Prolific would duplicate the room-welcome
gate and the start.sh binding for a distinction the config already draws.

**Practical consequence — matters for a deployed study, not for this template:**
a room is bound to a name, so any session already bound to `/room/experiment`,
and any bookmarked or printed `/room/experiment` link, stops resolving the moment
the name changes. For this template there is no live session and no circulated
link, so the rename is free; for a study already in the field it would strand
participants and must not be done mid-run. **Rejected:** two rooms (defeats the
one-room-serves-both design); keeping `experiment` (leaks jargon into the one
URL a participant sees). **Enforced:** `settings.ROOMS`; the room tests bind to
`study` (`room_gate_test`, `identity_test`, `full_journey_test`,
`render_check`), so a half-done rename fails to bind a session and goes red.

---

## The device screen-out is a soft wall, clearable before consent only — 2026-08-12

A screened participant is HELD on the entry page (not walked to an ending oTree
could never bring them back from), and a later pre-consent request from an
accepted device clears the screen-out; exit code `-4` is the one code that can
revert. After consent the check never applies again. The state is reset, the
history never is — "how many did the gate turn away" is counted from
`screenout_history`, not the exit code.
**Rejected:** routing to a proper ending page (irreversible in oTree), and a
write-once `-4` (would leave genuine finishers recorded as screened out).
**Enforced:** `scripts/tests/screenout_softwall_test.py`; the consent boundary is the
durable `participant.consent_submitted` fact, not a page index. Full working:
`_ai/screenout_softwall_log.md` (local only — `_ai/` is gitignored; not in a clone).

---

## The clear predicate is exactly the entry-allow predicate minus `undetermined` — 2026-08-12

If clearing allowed *more* than entry, a screen-out could be lifted by a device
that would not have been let in; if *less*, the page tells someone switching
will work when for them it cannot (the reference implementation had this bug:
its `unknown` never cleared, stranding privacy-proxy laptops). `undetermined`
is the single carve-out — no usable header is not a device, and treating it as
a clear would let anyone lift their own screen-out by sending no User-Agent.
**Enforced:** `common.device_clears_screenout` (explicit membership, so
`undetermined` cannot satisfy it whatever a config says);
`scripts/tests/screenout_softwall_test.py` §8 states the two asymmetric assertions side
by side.

---

## `unknown` and `undetermined` are different states — 2026-08-12

A User-Agent that parsed and matched nothing (`unknown`) is a device type a
study may accept or reject like any other; no usable header at all
(`undetermined`) is *not a device type* and must always be allowed. Collapsed,
a study rejecting `unknown` starts ejecting laptops behind privacy proxies.
This is the model case of the collapsed-distinction rule in `CLAUDE.md`.
**Enforced:** `common.classify_device`; `scripts/tests/device_gate_test.py`, which is
deliberately weighted toward false positives (browsers that must NOT be
screened). Full working: `_ai/device_allowlist_log.md` (local only — `_ai/` is gitignored; not in a clone).

---

## Participant identity is decided in one place — 2026-08-12

"Is this the same participant id?" was answered twice — label comparison in
Python (case-folded) and row lookup in SQL (collation-dependent) — so a
returning `ABC123` took a fresh row against a stored `abc123`, and behaviour
differed between sqlite (dev) and postgres (production). One implementation,
called by both.
**Enforced:** `core/identity.py`; `scripts/tests/identity_test.py`. This bug pattern is
generalised as the inverted collapsed-distinction rule in `CLAUDE.md`.
