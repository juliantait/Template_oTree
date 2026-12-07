/* PAGE WATCH — the continuous, every-page trace (Experts study, 2026-11-27;
   server half aidetection/pagewatch.py). RECORD-ONLY.
   PORTED to the oTree template 2026-12-06 from the Experts study; since
   iteration 2 (2026-12-07) with all three Experts channels (live, form,
   beacon; see Transport below). Loaded from aidetection/html/assets.html
   (included once by the shared css_bundle.html) only when the session config
   page_watch is on, so it runs on EVERY participant page (startpage,
   welcome, ID, agreement, instructions, rounds, questionnaire, endings) and
   starts at script load, before the page's own content is parsed. It watches
   until the participant leaves the page (pagehide).

   What it records (one compact snapshot per page visit):
     win    the window as an object: the initial inner / outer size, position
            (screenX / screenY) and screen (width, height, availLeft,
            availTop, devicePixelRatio), and every change (resize event, plus
            a 500 ms poll, because moving a window fires no event), so a move
            to another monitor shows (screen / availLeft change).
     focus  every departure: blur_only (window lost focus, tab visible) or
            hidden (tab hidden), start / end ms.
     pres   cursor presence: pointer already over the page at load (:hover),
            on-page intervals (enter / leave), moves on-page, moves with no
            prior enter, untrusted (script) moves, headless (0,0) enters.
     path   sampled pointer positions, at most one per 50 ms, delta-encoded
            [dt, dx, dy] after a first absolute point, capped (overflow count).
     clk    every mousedown / mouseup / click: t, x, y, whether the pointer was
            known on the page, how long it had been outside just before
            (an agent's click arrives with its own enter), whether the window
            had focus, isTrusted, ms since the last mousemove (sm, 0.1 ms).
            v2 (2026-11-27, live-data fixes): each mousedown is PAIRED with its
            own mouseup (h = hold ms, 0.1 ms, on both records); a mousedown
            also carries jp (jump in px of the last move before it, from the
            position before that move), nm (moves in the APPROACH_MS before
            it), dl (px of the down from the last known pointer position), aj
            (the approach jump: nm 1 -> that move's jump, nm 0 -> dl, else
            null) and tp (1 = this down counted a teleport).
     derived on the fly (raw consecutive moves, not the samples):
            teleports (v2: a single move > 300 px from the previous known
            position, whatever the time between, since there was no move in
            between; v3: never across a leave / blur / hidden tab, where the
            pointer re-enters wherever it was (reentry_jumps); at a mousedown
            the position BEFORE the pre-click move is the reference),
            alternations (a move far from the previous one and back near the
            one before it: two cursors interleaving), click_no_approach (v2:
            nm <= 1 and aj > 100 px: the pointer arrived in one jump, no path;
            a still human cursor has aj ~0 and is not counted).
     inj    DOM injection watch: elements added at body / html level, or custom
            elements (tag with a hyphen) anywhere, that are not ours (class / id
            prefixes below); also a scan at load and at every send, incl. open
            shadow roots on body-level elements. tag, id, classes, a text
            snippet, position / size, time, attribute names; v2 also link /
            script / style elements added to head or body after the page was
            parsed, with href / src / rel. Nodes added while the page is still
            being parsed (the server-rendered page tail) are never counted.
            Meaning: a browser extension attached to this tab, not that an
            agent acted. Capped.
     hb     v5 (2026-11-30) HAND-BACK TIMING: keydown times (no key
            identities), every real value change of a visible field (input /
            change event, or a 250 ms poll that sees a value set by script
            with no event) with the field name and the ms since the last
            pointer / key, focusin, scroll / wheel, the first input, idle
            gaps between activity, and the submit (trigger time, hold,
            isTrusted). Details in the HB block below.

   Transport (server: aidetection/pagewatch.py): the page's live socket
   (liveSend, type 'pagewatch', dispatched by core/livechannel.py), every 2 s
   while something changed, and on click / submit / pagehide /
   visibilitychange. The monitored pages always have one; the `before` pages
   while page_watch is on (aidetection/hooks.page_context); a page without one
   relies on the next two. Live messages that arrive after the page's POST are
   dropped by oTree, so the FINAL snapshot also rides the POST in the hidden
   input `pagewatch_final` (written synchronously at the navigating click, the
   submit event and form.submit(); stored by aidetection/hooks.page_post), and
   a sendBeacon to /pagewatch_beacon backs up pagehide / hidden tab / link
   clicks (pages left without a POST, e.g. Results' link). The latest snapshot
   per page load wins (server: highest dur, then seq). v3 also: no teleport across a break in
   the pointer stream (leave, blur, hidden tab): reentry_jumps instead. The
   whole body is wrapped: instrumentation must never break the page. */
(function () {
    'use strict';
    try {
        if (window.__pageWatch) { return; }
        window.__pageWatch = true;
        var T0 = (window.performance && performance.now) ? performance.now() : 0;
        function now() {
            return Math.round(((window.performance && performance.now) ? performance.now() : 0) - T0);
        }
        var CAP_PATH = 1500, CAP_CLK = 300, CAP_CH = 200, CAP_FOCUS = 200,
            CAP_INT = 300, CAP_INJ = 40, SAMPLE_MS = 50, RING = 32;
        var TELEPORT_PX = 300, EDGE_PX = 30, ALT_FAR = 200, ALT_NEAR = 30,
            APPROACH_MS = 300, APPROACH_JUMP_PX = 100, AT_DOWN_PX = 2;
        // our own nodes, by id / class: a whole token, or a prefix followed by
        // '-' / '_' / an upper-case letter (warnModal, popup--modal), so a
        // foreign 'betterTooltip' or 'helpmate-x' does not pass as ours
        var OURS = /^(?:liveform|blockov|agentwatch|submit-veil|tabmon|otree|_otree|ai-notice|ai-trap|hp-decoy|ls|quiz|reread|modal|overlay|dotbi|js|speakup|popover|popup|warn|tooltip|help|helpbtn|bet|elicit|experimental|screen-card|container|page-header|debug|lab)(?:$|[-_]|(?=[A-Z]))/;

        var CAP_HB = 500, CAP_IDLE = 200, IDLE_MIN_MS = 500, HB_POLL_MS = 250,
            HB_THROTTLE_MS = 100, HB_TRIG_MS = 2000;
        var S = { v: 5, page: '', t_epoch: Date.now(), dur: 0, seq: 0, via: '',
                  // v5 (2026-11-30) HAND-BACK TIMING, see the HB block below
                  hb: { e: [], overflow: 0, n: { k: 0, i: 0, c: 0, v: 0, s: 0, w: 0, f: 0, vnp: 0 },
                        fi: null, fi_any: null, ff: null, lv: null, la: null,
                        idle: [], idle_overflow: 0, mx: 0, sub: null, nsub: 0 },
                  win: { init: null, ch: [], moved_screen: 0, overflow: 0 },
                  focus: { deps: [], overflow: 0 },
                  pres: { hover_at_load: null, ints: [], moves_on: 0, moves_unentered: 0,
                          moves_untrusted: 0, origin_enters: 0, overflow: 0 },
                  path: { p: [], n_moves: 0, overflow: 0 },
                  clk: { e: [], overflow: 0 },
                  der: { teleports: 0, teleport_px: [], teleport_reentry: 0, reentry_jumps: 0,
                         alternations: 0, click_no_approach: 0 },
                  inj: { n: [], overflow: 0, shadow: 0 } };
        try {
            var m = String(location.pathname).match(/\/p\/[^/]+\/([^/]+)\/([^/]+)\/(\d+)/);
            S.page = m ? (m[1] + '/' + m[2] + '#' + m[3]) : String(location.pathname).slice(0, 80);
        } catch (e) { /* ignore */ }

        var dirty = true;

        // ---- HB: hand-back timing (v5, 2026-11-30) -----------------------------
        // Per page, page-relative ms (now()), for post-hoc first-input latency,
        // last-value-change -> submit gap, idle before submit and the submit
        // click itself (an Experts analysis, scripts/ai_detection_summary.py there; the template ships none). S.hb:
        //   e      events [t, kind, field, trusted(1/0)(, pm, kd)], cap CAP_HB:
        //          k keydown (no key identity), i input / c change / v value
        //          changed with NO event (found by the 250 ms poll or at the
        //          next event / submit: set by script), f focusin on a field,
        //          s scroll, w wheel (s / w at most one per 100 ms recorded).
        //          Value changes (i / c / v) carry pm / kd = ms since the last
        //          pointer move-or-press / keydown (null = none yet). Only REAL
        //          changes count: an input / change that leaves the field's
        //          value as it was (the change after typing) is not recorded.
        //          field = name (else id) of the control, never its value.
        //   n      counts per kind (exact past the cap); vnp = value changes
        //          with no keydown and no pointer in the 300 ms before
        //   fi     [t, kind] first TRUSTED input (m move, d press, k key,
        //          w wheel, t touch, i/c value change; focus is not input:
        //          DOT-BI autofocuses its field); fi_any [t, kind, tr] any;
        //          ff first focusin on a field
        //   lv     [t, field, kind] last value change; la last activity
        //   idle   [start, end] gaps >= IDLE_MIN_MS between consecutive
        //          activity (pointer move / press, key, wheel, scroll, focus
        //          change, value change), cap CAP_IDLE; mx the longest gap
        //   sub    the submit: d trigger time (the press / key that submitted,
        //          if <= 2 s before; else the submit itself), k its kind
        //          (d press, k key, s script), h hold of that press, tr its
        //          isTrusted, ga the gap before the trigger, mx the longest
        //          gap up to it, via click / submit / script, m when marked
        //          (the LAST submit attempt wins; nsub counts them)
        // Values are held in memory only to see changes; never sent.
        var hbBase = {}, hbLastPtr = null, hbLastKey = null, hbLastS = -1e9, hbLastW = -1e9,
            hbTrig = null, hbLastGap = 0;
        var FINAL_NAME_HB = 'pagewatch_final';
        var HB_SKIP_TYPES = { hidden: 1, submit: 1, button: 1, image: 1, reset: 1, file: 1 };
        function hbField(el) {
            try {
                if (!el || el.nodeType !== 1) { return null; }
                var tag = el.tagName;
                if (tag !== 'INPUT' && tag !== 'SELECT' && tag !== 'TEXTAREA') { return null; }
                if (tag === 'INPUT' && HB_SKIP_TYPES[String(el.type || '').toLowerCase()]) { return null; }
                if (el.name === FINAL_NAME_HB || ignoredTarget(el)) { return null; }
                if (el.form && el.form.id === 'liveform') { return null; }
                return String(el.name || el.id || tag.toLowerCase()).slice(0, 40);
            } catch (e) { return null; }
        }
        function hbCollect() {
            var out = {};
            try {
                var els = document.querySelectorAll('input, select, textarea');
                for (var i = 0; i < els.length; i++) {
                    var el = els[i], key = hbField(el);
                    if (key === null) { continue; }
                    var type = String(el.type || '').toLowerCase(), v;
                    if (type === 'radio') { v = el.checked ? 'r' + el.value : ''; out[key] = (out[key] || '') + v; continue; }
                    if (type === 'checkbox') { v = el.checked ? '1' : '0'; }
                    else if (el.tagName === 'SELECT' && el.multiple) {
                        v = [].slice.call(el.selectedOptions || []).map(function (o) { return o.value; }).join('\u0001');
                    } else { v = String(el.value); }
                    out[key] = (key in out) ? out[key] + '\u0002' + v : v;
                }
            } catch (e) { /* ignore */ }
            return out;
        }
        function hbPush(rec, kind) {
            S.hb.n[kind] = (S.hb.n[kind] || 0) + 1;
            if (S.hb.e.length < CAP_HB) { S.hb.e.push(rec); } else { S.hb.overflow += 1; }
            dirty = true;
        }
        // activity: every pointer move / press, key, wheel, scroll, focus
        // change, value change; gaps between consecutive ones are idle
        function hbAct(t) {
            var la = S.hb.la;
            hbLastGap = la === null ? t : t - la;   // the first gap: from page load
            if (hbLastGap > S.hb.mx) { S.hb.mx = hbLastGap; }
            if (hbLastGap >= IDLE_MIN_MS) {
                if (S.hb.idle.length < CAP_IDLE) { S.hb.idle.push([la === null ? 0 : la, t]); }
                else { S.hb.idle_overflow += 1; }
                dirty = true;
            }
            S.hb.la = t;
        }
        function hbFirst(t, kind, tr) {
            if (!S.hb.fi_any) { S.hb.fi_any = [t, kind, tr ? 1 : 0]; dirty = true; }
            if (tr && !S.hb.fi) { S.hb.fi = [t, kind]; dirty = true; }
        }
        function hbSince(x, t) { return x === null ? null : t - x; }
        function hbValue(t, kind, key, tr) {
            var pm = hbSince(hbLastPtr, t), kd = hbSince(hbLastKey, t);
            hbPush([t, kind, key, tr ? 1 : 0, pm, kd], kind);
            if ((pm === null || pm > 300) && (kd === null || kd > 300)) { S.hb.n.vnp += 1; }
            S.hb.lv = [t, key, kind];
        }
        // compare every field with what we last saw: the target's change is
        // an input / change, any OTHER field that changed silently is a 'v'
        function hbScan(t, target, kind, tr) {
            try {
                var cur = hbCollect(), changed = false;
                for (var key in cur) {
                    if (!(key in hbBase)) { hbBase[key] = cur[key]; continue; }   // new field: baseline, not a change
                    if (cur[key] === hbBase[key]) { continue; }
                    hbBase[key] = cur[key];
                    changed = true;
                    if (key === target) { hbValue(t, kind, key, tr); hbFirst(t, kind, tr); }
                    else { hbValue(t, 'v', key, 0); }
                }
                if (changed) { hbAct(t); }
            } catch (e) { /* ignore */ }
        }
        function hbOnValue(kind) {
            return function (ev) {
                try {
                    var key = hbField(ev.target);
                    if (key === null) { return; }
                    hbScan(now(), key, kind, ev.isTrusted !== false);
                } catch (e) { /* ignore */ }
            };
        }
        document.addEventListener('input', hbOnValue('i'), true);
        document.addEventListener('change', hbOnValue('c'), true);
        setInterval(function () { hbScan(now(), null, 'v', false); }, HB_POLL_MS);
        document.addEventListener('DOMContentLoaded', function () { hbBase = {}; hbScan(now(), null, 'v', false); });
        document.addEventListener('keydown', function (ev) {
            try {
                var t = now(), tr = ev.isTrusted !== false;
                hbLastKey = t;
                hbPush([t, 'k', hbField(ev.target) || '', tr ? 1 : 0], 'k');
                hbAct(t); hbFirst(t, 'k', tr);
                hbTrig = { t: t, k: 'k', ga: hbLastGap, mx: S.hb.mx, tr: tr ? 1 : 0, rec: null };
            } catch (e) { /* ignore */ }
        }, true);
        document.addEventListener('focusin', function (ev) {
            try {
                var key = hbField(ev.target);
                if (key === null) { return; }
                var t = now(), tr = ev.isTrusted !== false;
                hbPush([t, 'f', key, tr ? 1 : 0], 'f');
                if (!S.hb.ff) { S.hb.ff = [t, key]; }
                hbAct(t);
            } catch (e) { /* ignore */ }
        }, true);
        window.addEventListener('scroll', function (ev) {
            try {
                var t = now();
                S.hb.n.s += 1;
                if (t - hbLastS >= HB_THROTTLE_MS) {
                    hbLastS = t; S.hb.n.s -= 1;
                    hbPush([t, 's', '', ev.isTrusted !== false ? 1 : 0], 's');
                }
                hbAct(t);
            } catch (e) { /* ignore */ }
        }, true);
        document.addEventListener('wheel', function (ev) {
            try {
                var t = now(), tr = ev.isTrusted !== false;
                S.hb.n.w += 1;
                if (t - hbLastW >= HB_THROTTLE_MS) {
                    hbLastW = t; S.hb.n.w -= 1;
                    hbPush([t, 'w', '', tr ? 1 : 0], 'w');
                }
                hbAct(t); hbFirst(t, 'w', tr);
            } catch (e) { /* ignore */ }
        }, { capture: true, passive: true });
        document.addEventListener('touchstart', function (ev) {
            try { var t = now(); hbLastPtr = t; hbAct(t); hbFirst(t, 't', ev.isTrusted !== false); } catch (e) { /* ignore */ }
        }, { capture: true, passive: true });
        window.addEventListener('focus', function () { try { hbAct(now()); } catch (e) { /* ignore */ } });
        window.addEventListener('blur', function () { try { hbAct(now()); } catch (e) { /* ignore */ } });
        // the submit: called (synchronously) by the final-snapshot writer at a
        // submit click, the submit event and form.submit(), BEFORE the
        // snapshot is serialised. One submission marks once (1 s).
        function hbSubmit(via, ctr) {
            try {
                var t = now();
                hbScan(t, null, 'v', false);   // a value set by script just before the submit
                if (S.hb.sub && t - S.hb.sub.m < 1000) { return; }
                var sub;
                if (hbTrig && t - hbTrig.t <= HB_TRIG_MS) {
                    sub = { d: hbTrig.t, k: hbTrig.k, ga: hbTrig.ga, mx: hbTrig.mx, tr: hbTrig.tr,
                            h: hbTrig.rec ? (hbTrig.rec.h === undefined ? null : hbTrig.rec.h) : null };
                } else {
                    var ga = S.hb.la === null ? t : t - S.hb.la;
                    // no press / key just before (el.click(), requestSubmit()):
                    // tr = the click's own isTrusted if a click, else null
                    sub = { d: t, k: 's', ga: ga, mx: Math.max(S.hb.mx, ga),
                            tr: (ctr === undefined || ctr === null) ? null : (ctr ? 1 : 0), h: null };
                }
                sub.via = via; sub.m = t;
                S.hb.sub = sub; S.hb.nsub += 1; dirty = true;
            } catch (e) { /* never block a submit */ }
        }

        // ---- window ---------------------------------------------------------
        function winState() {
            var sc = window.screen || {};
            return { iw: window.innerWidth, ih: window.innerHeight, ow: window.outerWidth,
                     oh: window.outerHeight, sx: window.screenX, sy: window.screenY,
                     sw: sc.width, sh: sc.height, al: sc.availLeft, at: sc.availTop,
                     dpr: window.devicePixelRatio };
        }
        var lastWin = winState();
        S.win.init = lastWin;
        function checkWin() {
            try {
                var w = winState();
                var changed = false;
                for (var k in w) { if (w[k] !== lastWin[k]) { changed = true; break; } }
                if (!changed) { return; }
                if (w.al !== lastWin.al || w.at !== lastWin.at || w.sw !== lastWin.sw
                        || w.sh !== lastWin.sh || w.dpr !== lastWin.dpr) {
                    S.win.moved_screen += 1;
                }
                w.t = now();
                if (S.win.ch.length < CAP_CH) { S.win.ch.push(w); } else { S.win.overflow += 1; }
                lastWin = winState();
                dirty = true;
            } catch (e) { /* ignore */ }
        }
        window.addEventListener('resize', checkWin);
        setInterval(checkWin, 500);

        // ---- focus departures ------------------------------------------------
        var dep = null;
        // 2026-11-30: leaving the page (pagehide, or within 1.5 s of a submit)
        // hides the tab; a departure that starts then is the page EXIT, marked
        // x: 1 so the summary keeps it out of the departure counts
        var exitT = null, unloading = false;
        function depStart(k) {
            if (dep) { if (k === 'hidden') { dep.k = 'hidden'; } return; }
            dep = { s: now(), e: null, k: k };
            if (unloading || (exitT !== null && dep.s - exitT <= 1500)) { dep.x = 1; }
            if (S.focus.deps.length < CAP_FOCUS) { S.focus.deps.push(dep); } else { S.focus.overflow += 1; }
            dirty = true;
        }
        function depEnd() {
            if (!dep) { return; }
            dep.e = now(); delete dep.x; dep = null; dirty = true;   // came back: no exit
        }
        // v3: a blur / hidden tab breaks the pointer stream like a leave: the
        // next move is a RE-ENTRY, never a teleport (see the mousemove handler)
        window.addEventListener('blur', function () { leftSinceMove = true; depStart(document.hidden ? 'hidden' : 'blur_only'); });
        window.addEventListener('focus', depEnd);
        document.addEventListener('visibilitychange', function () {
            if (document.hidden) { leftSinceMove = true; depStart('hidden'); send(true); beacon(); }
            else if (document.hasFocus()) { depEnd(); }
        });
        try { if (!document.hasFocus()) { depStart(document.hidden ? 'hidden' : 'blur_only'); } } catch (e) { /* ignore */ }

        // ---- cursor presence --------------------------------------------------
        var onSince = null, curInt = null, phantom = false, outSince = 0, lastLeaveT = null,
            leftSinceMove = false;
        function atOrigin(ev) { return ev && ev.clientX === 0 && ev.clientY === 0; }
        function enter(t) {
            if (onSince !== null) { return; }
            onSince = t;
            if (S.pres.ints.length < CAP_INT) { curInt = [t, null]; S.pres.ints.push(curInt); }
            else { curInt = null; S.pres.overflow += 1; }
            dirty = true;
        }
        function leave(t, edge) {
            phantom = false;
            if (onSince === null) { return; }
            onSince = null; lastLeaveT = t; leftSinceMove = true;
            // v4: the interval records the edge the pointer left by
            // ([enter, leave, edge]); SIDE_PANEL_CONSULT reads right-edge exits
            if (curInt) { curInt[1] = t; if (edge) { curInt[2] = edge; } }
            curInt = null; dirty = true;
        }
        // v4 (2026-11-27, live data): a LEAVE only when the pointer is really
        // outside the viewport. Browsers also fire mouseout with relatedTarget
        // null INSIDE the page (a click on a board background, an element
        // removed under the pointer), which made spurious leave / re-enter
        // pairs and CLICK_WHILE_POINTER_OUTSIDE / CURSOR_TELEPORT false
        // positives on human pages. Same rule as a clean exit log: the event's
        // own clientX / clientY at or beyond the viewport edge.
        function outsideViewport(ev) {
            try {
                var x = ev.clientX, y = ev.clientY, w = window.innerWidth || 0, h = window.innerHeight || 0;
                if (typeof x !== 'number' || typeof y !== 'number') { return false; }
                return x <= 0 || y <= 0 || (w && x >= w - 1) || (h && y >= h - 1);
            } catch (e) { return false; }
        }
        function edgeOf(ev) {
            var x = ev.clientX, y = ev.clientY, w = window.innerWidth || 0, h = window.innerHeight || 0;
            var d = { top: y, left: x, right: w - x, bottom: h - y }, best = 'top';
            for (var k in d) { if (d[k] < d[best]) { best = k; } }
            return best;
        }
        function realLeave(ev) {
            if (outsideViewport(ev)) { leave(now(), edgeOf(ev)); }
        }
        function realEnter(ev) {
            if (atOrigin(ev) && onSince === null) {
                if (!phantom) { S.pres.origin_enters += 1; } phantom = true; return;
            }
            enter(now());
        }
        var root = document.documentElement;
        // v3 (2026-11-27): only the PAGE's own enter / leave. These listeners
        // are capture-phase, so without the target check every element's
        // mouseenter / mouseleave counted as entering / leaving the page
        // (fragmented presence intervals, and with the re-entry rule below
        // it would have hidden every teleport).
        root.addEventListener('mouseenter', function (ev) { if (ev.target === root) { realEnter(ev); } }, true);
        root.addEventListener('mouseleave', function (ev) { if (ev.target === root) { realLeave(ev); } }, true);
        root.addEventListener('pointerleave', function (ev) {
            if (ev.target === root && (!ev.pointerType || ev.pointerType === 'mouse')) { realLeave(ev); }
        }, true);
        document.addEventListener('mouseover', function (ev) { if (!ev.relatedTarget) { realEnter(ev); } }, true);
        document.addEventListener('mouseout', function (ev) {
            if (!ev.relatedTarget && !ev.toElement) { realLeave(ev); }
        }, true);
        function hoverCheck() {
            try { S.pres.hover_at_load = document.querySelectorAll(':hover').length > 0; } catch (e) { /* ignore */ }
        }
        hoverCheck();
        // pointer already over the page (its enter came before we listened):
        // the next real move opens the on-page interval
        if (S.pres.hover_at_load) { phantom = true; }
        document.addEventListener('DOMContentLoaded', function () {
            if (S.pres.hover_at_load === false) {
                hoverCheck();
                if (S.pres.hover_at_load && onSince === null) { phantom = true; }
            }
        });

        // ---- path + raw-move derivations -----------------------------------
        var lastSample = null, raw1 = null, raw2 = null, lastMoveT = null, lastMoveP = null,
            ring = [];
        function preciseNow() {
            return ((window.performance && performance.now) ? performance.now() : 0) - T0;
        }
        function atEdge(x, y) {
            var w = window.innerWidth || 0, h = window.innerHeight || 0;
            return x <= EDGE_PX || y <= EDGE_PX || (w && x >= w - EDGE_PX) || (h && y >= h - EDGE_PX);
        }
        function addTeleport(px) {
            S.der.teleports += 1;
            if (S.der.teleport_px.length < 50) { S.der.teleport_px.push(Math.round(px)); }
        }
        document.addEventListener('mousemove', function (ev) {
            try {
                var t = now(), x = Math.round(ev.clientX), y = Math.round(ev.clientY);
                // br: the pointer stream was broken (leave / blur / hidden tab)
                // between the previous move and this one
                var cur = { t: t, x: x, y: y, j: null, tp: false, br: leftSinceMove };
                if (ev.isTrusted === false) { S.pres.moves_untrusted += 1; }
                if (onSince === null && phantom && !atOrigin(ev)) { phantom = false; enter(t); }
                // v4: headless Chromium's (0,0) origin move is no pointer
                // position: it is neither a reference for the next move's
                // jump nor a teleport itself (it made a phantom 500 px jump)
                var originMove = false;
                if (onSince !== null) { S.pres.moves_on += 1; }
                else if (phantom || atOrigin(ev)) { originMove = atOrigin(ev); /* headless origin move */ }
                else { S.pres.moves_unentered += 1; }
                S.path.n_moves += 1;
                if (originMove) { return; }
                hbLastPtr = t; hbAct(t); hbFirst(t, 'm', ev.isTrusted !== false);
                if (raw1) {
                    var d1 = Math.hypot(x - raw1.x, y - raw1.y);
                    cur.j = Math.round(d1);
                    // one move far from the previous known position: no
                    // intermediate move exists, so the time between does not
                    // matter. v3 (2026-11-27): NEVER across a break (a leave,
                    // a window blur or a hidden tab since the previous move):
                    // the jump from the last position before the break to the
                    // first one after the RE-ENTRY is no teleport (live data:
                    // Julian's own cursor coming back from the side panel /
                    // another window fired it on human-only pages); counted
                    // only as reentry_jumps.
                    if (d1 > TELEPORT_PX) {
                        if (leftSinceMove) { S.der.reentry_jumps += 1; }
                        else { addTeleport(d1); cur.tp = true; }
                    }
                    if (raw2 && d1 > ALT_FAR && Math.hypot(x - raw2.x, y - raw2.y) < ALT_NEAR) {
                        S.der.alternations += 1;
                    }
                }
                leftSinceMove = false;
                raw2 = raw1; raw1 = cur; lastMoveT = t; lastMoveP = preciseNow();
                ring.push(t); if (ring.length > RING) { ring.shift(); }
                if (!lastSample || t - lastSample.t >= SAMPLE_MS) {
                    if (S.path.p.length < CAP_PATH) {
                        if (!lastSample) { S.path.p.push([t, x, y]); }
                        else { S.path.p.push([t - lastSample.t, x - lastSample.x, y - lastSample.y]); }
                        lastSample = { t: t, x: x, y: y };
                    } else { S.path.overflow += 1; }
                    dirty = true;
                }
            } catch (e) { /* ignore */ }
        }, true);

        // ---- clicks -----------------------------------------------------------
        var openDown = null, openDownP = null;
        // A control marked data-trace-ignore (the TEST-ONLY notes box on
        // Results, aidetection/runnotes.py) is not part of the study: clicks inside
        // it are only counted (clk.ignored), never recorded or analysed.
        function ignoredTarget(el) {
            try {
                for (var n = el; n && n.nodeType === 1; n = n.parentNode) {
                    if (n.hasAttribute && n.hasAttribute('data-trace-ignore')) { return true; }
                }
            } catch (e) { /* ignore */ }
            return false;
        }
        function onClick(kind) {
            return function (ev) {
                try {
                    if (ignoredTarget(ev.target)) {
                        S.clk.ignored = (S.clk.ignored || 0) + 1;
                        return;
                    }
                    var t = now(), tp = preciseNow();
                    var inside = onSince !== null;
                    if (kind !== 'c') {
                        // v5 hand-back: a press / release is activity; a press
                        // first looks for values set by script before it
                        if (kind === 'd') { hbScan(t, null, 'v', false); }
                        hbLastPtr = t; hbAct(t);
                        if (kind === 'd') { hbFirst(t, 'd', ev.isTrusted !== false); }
                    }
                    // how long the pointer was outside right before this click's
                    // own enter (an agent's click brings its own enter with it)
                    var enteredAgo = (onSince !== null) ? t - onSince : null;
                    var outBefore = null;
                    if (onSince !== null && curInt && S.pres.ints.length >= 1) {
                        var prevEnd = S.pres.ints.length >= 2 ? S.pres.ints[S.pres.ints.length - 2][1] : null;
                        outBefore = prevEnd === null ? onSince : onSince - prevEnd;
                    }
                    var since = lastMoveP === null ? null : Math.round((tp - lastMoveP) * 10) / 10;
                    var e = { t: t, k: kind, x: Math.round(ev.clientX), y: Math.round(ev.clientY),
                              in: inside, ea: enteredAgo, ob: outBefore,
                              foc: (function () { try { return document.hasFocus(); } catch (er) { return null; } })(),
                              tr: ev.isTrusted !== false, sm: since };
                    if (kind === 'd') {
                        // the approach: moves in the APPROACH_MS before, the
                        // jump of the last move, the down's distance from the
                        // last known position
                        var nm = 0;
                        for (var r = ring.length - 1; r >= 0 && ring[r] >= t - APPROACH_MS; r--) { nm += 1; }
                        var dl = raw1 ? Math.round(Math.hypot(e.x - raw1.x, e.y - raw1.y)) : null;
                        e.nm = nm; e.jp = raw1 ? raw1.j : null; e.dl = dl;
                        e.aj = nm === 1 ? (raw1 ? raw1.j : null) : (nm === 0 ? dl : null);
                        // teleport at the down: compared with the position
                        // BEFORE the pre-click move when the last move landed
                        // on the down point (an agent sends one move, then
                        // the down), else with the last known position
                        var onPoint = dl !== null && dl <= AT_DOWN_PX;
                        var ref = onPoint ? raw2 : raw1;
                        // v3: never measured across a break in the pointer
                        // stream (leave / blur / hidden since the reference)
                        if (onPoint ? (raw1 && raw1.br) : leftSinceMove) { ref = null; }
                        var pb = ref ? Math.hypot(e.x - ref.x, e.y - ref.y) : null;
                        e.tp = 0;
                        if (pb !== null && pb > TELEPORT_PX && !(onPoint && raw1 && raw1.tp)) {
                            addTeleport(pb); e.tp = 1;
                        }
                        if (nm <= 1 && e.aj !== null && e.aj > APPROACH_JUMP_PX) { S.der.click_no_approach += 1; }
                        openDown = e; openDownP = tp;
                        hbTrig = { t: t, k: 'd', ga: hbLastGap, mx: S.hb.mx, tr: ev.isTrusted !== false ? 1 : 0, rec: e };
                    } else if (kind === 'u' && openDown) {
                        // the down's OWN mouseup: hold on both records
                        e.h = openDown.h = Math.round((tp - openDownP) * 10) / 10;
                        openDown = null; openDownP = null;
                    }
                    if (S.clk.e.length < CAP_CLK) { S.clk.e.push(e); } else { S.clk.overflow += 1; }
                    dirty = true;
                    if (kind === 'c') {
                        // v3: a click that will NAVIGATE (a submit button, a
                        // link) is the last event of the page: its own
                        // mousedown / mouseup / click are in S now, so the
                        // final snapshot is written synchronously into the
                        // form (it rides the POST) and also sent / beaconed.
                        var nav = navigating(ev.target);
                        if (nav === 'submit') { writeFinal(formOf(ev.target), 'click', ev.isTrusted !== false); }
                        send(true);
                        if (nav === 'link') { beacon(); }
                    }
                } catch (er) { /* ignore */ }
            };
        }
        document.addEventListener('mousedown', onClick('d'), true);
        document.addEventListener('mouseup', onClick('u'), true);
        document.addEventListener('click', onClick('c'), true);

        // ---- DOM injection watch ----------------------------------------------
        var seen = (typeof WeakSet === 'function') ? new WeakSet() : null;
        function ours(el) {
            try {
                var id = el.id || '', cls = (typeof el.className === 'string') ? el.className : '';
                if (OURS.test(id)) { return true; }
                var parts = cls.split(/\s+/);
                for (var i = 0; i < parts.length; i++) { if (parts[i] && OURS.test(parts[i])) { return true; } }
            } catch (e) { /* ignore */ }
            return false;
        }
        var BENIGN_TAGS = { SCRIPT: 1, STYLE: 1, LINK: 1, NOSCRIPT: 1, TEMPLATE: 1, META: 1, BR: 1 };
        var RES_TAGS = { SCRIPT: 1, STYLE: 1, LINK: 1 };   // recorded when added after parsing (v2)
        function attrNames(el) {
            try {
                var out = [];
                for (var a = 0; a < el.attributes.length && out.length < 12; a++) {
                    out.push(String(el.attributes[a].name).slice(0, 30));
                }
                return out;
            } catch (e) { return []; }
        }
        function note(el, how, res) {
            try {
                if (!el || el.nodeType !== 1 || ours(el)) { return; }
                if (BENIGN_TAGS[el.tagName] && !(res && RES_TAGS[el.tagName])) { return; }
                if (seen) { if (seen.has(el)) { return; } seen.add(el); }
                var r = el.getBoundingClientRect ? el.getBoundingClientRect() : { left: 0, top: 0, width: 0, height: 0 };
                var rec = { t: now(), how: how, tag: String(el.tagName).toLowerCase().slice(0, 40),
                            id: String(el.id || '').slice(0, 60),
                            cls: String((typeof el.className === 'string') ? el.className : '').slice(0, 120),
                            txt: String(el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60),
                            x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height),
                            shadow: !!el.shadowRoot, attrs: attrNames(el) };
                if (el.tagName === 'LINK' || el.tagName === 'SCRIPT') {
                    rec.href = String(el.getAttribute('href') || '').slice(0, 160);
                    rec.src = String(el.getAttribute('src') || '').slice(0, 160);
                    rec.rel = String(el.getAttribute('rel') || '').slice(0, 40);
                }
                if (el.parentNode === document.head) { rec.par = 'head'; }
                if (el.shadowRoot) { S.inj.shadow += 1; }
                if (S.inj.n.length < CAP_INJ) { S.inj.n.push(rec); } else { S.inj.overflow += 1; }
                dirty = true;
            } catch (e) { /* ignore */ }
        }
        function scanBody(how) {
            try {
                var kids = [];
                if (document.body) { kids = kids.concat([].slice.call(document.body.children)); }
                kids = kids.concat([].slice.call(document.documentElement.children).filter(function (k) {
                    return k !== document.body && k !== document.head;
                }));
                for (var i = 0; i < kids.length; i++) {
                    var k = kids[i];
                    // server-rendered page content is ours; only foreign / custom things count
                    if (k.tagName.indexOf('-') >= 0 || k.shadowRoot || how !== 'scan-load') { note(k, how); }
                }
            } catch (e) { /* ignore */ }
        }
        var loaded = false;
        try {
            var mo = new MutationObserver(function (muts) {
                for (var i = 0; i < muts.length; i++) {
                    var add = muts[i].addedNodes || [];
                    for (var j = 0; j < add.length; j++) {
                        var n = add[j];
                        if (!n || n.nodeType !== 1) { continue; }
                        var parent = n.parentNode;
                        var top = parent === document.body || parent === document.documentElement;
                        // anything added while the page is still being parsed
                        // is the server-rendered page (oTree's own tail incl.)
                        if (!loaded) { continue; }
                        if (parent === document.head || (top && RES_TAGS[n.tagName])) {
                            if (RES_TAGS[n.tagName]) { note(n, 'added', true); }
                            continue;
                        }
                        if (top || String(n.tagName).indexOf('-') >= 0) { note(n, 'added'); }
                    }
                }
            });
            mo.observe(document.documentElement, { childList: true, subtree: true });
        } catch (e) { /* ignore */ }
        document.addEventListener('DOMContentLoaded', function () {
            loaded = true;
            scanBody('scan-load');
        });

        // ---- transport -----------------------------------------------------
        // Three channels, one snapshot format; the server keeps the LATEST
        // snapshot per page load (highest dur, then seq), whichever channel
        // brought it (aidetection/pagewatch.py):
        //   live    liveSend every 2 s while something changed, and on every
        //           click / submit / hide (monitored pages; `before` pages
        //           while page_watch is on). Live messages that arrive after the
        //           page's POST has moved the participant on are DROPPED by
        //           oTree (wrong page), which is how the last events of a
        //           page (the submit click) used to be lost.
        //   form    v3: the final snapshot, written SYNCHRONOUSLY into the
        //           hidden input `pagewatch_final` of the submitted form
        //           (created here; aidetection/hooks.page_post stores it) at
        //           the navigating click, the submit event and form.submit().
        //           It rides the POST, so it cannot be lost or dropped.
        //   beacon  v3: navigator.sendBeacon to /pagewatch_beacon on pagehide,
        //           on a hidden tab and on a link click: the backup for pages
        //           left without a form POST (Results' link, a closed tab).
        var SNAP_MAX = 200000, BEACON_MAX = 60000, FINAL_NAME = 'pagewatch_final';
        function serial(via) {
            S.dur = now(); S.seq += 1; S.via = via;
            return JSON.stringify(S);
        }
        function send(force) {
            try {
                if (!dirty && !force) { return; }
                if (typeof liveSend !== 'function') { return; }
                S.dur = now(); S.seq += 1; S.via = 'live';
                liveSend({ type: 'pagewatch', snap: S });
                dirty = false;
            } catch (e) { /* never break the page */ }
        }
        function navigating(el) {
            try {
                var n = el && el.closest ? el.closest('button, input, a') : null;
                if (!n) { return ''; }
                var tag = n.tagName;
                if (tag === 'A') {
                    var href = n.getAttribute('href') || '';
                    return (href && href.charAt(0) !== '#' && href.toLowerCase().indexOf('javascript:') !== 0) ? 'link' : '';
                }
                var type = String(n.getAttribute('type') || (tag === 'BUTTON' ? 'submit' : '')).toLowerCase();
                if ((type === 'submit' || type === 'image') && !n.disabled && n.form) { return 'submit'; }
            } catch (e) { /* ignore */ }
            return '';
        }
        function formOf(el) {
            try {
                if (el && el.form) { return el.form; }
                var n = el && el.closest ? el.closest('button, input') : null;
                if (n && n.form) { return n.form; }
            } catch (e) { /* ignore */ }
            return document.getElementById('form');
        }
        function writeFinal(form, via, ctr) {
            // The FORM channel (restored in iteration 2, 2026-12-07; the
            // iteration-1 port sent a beacon here instead, which lost a
            // snapshot over BEACON_MAX): the final snapshot is written
            // synchronously into the hidden input of the form being
            // submitted, so it rides the POST. No form: the beacon.
            try {
                exitT = now();
                hbSubmit(via || 'submit', ctr);   // v5: mark the submit before the snapshot is taken
                if (!form || form.tagName !== 'FORM' || form.id === 'liveform') {
                    form = document.getElementById('form');
                }
                if (!form) { beacon(); return; }
                var raw = serial('form');
                if (raw.length > SNAP_MAX) { beacon(); return; }   // the server's cap: live / beacon stand
                var inputs = form.querySelectorAll('input[name="' + FINAL_NAME + '"]');
                if (!inputs.length) {
                    var inp = document.createElement('input');
                    inp.type = 'hidden'; inp.name = FINAL_NAME;
                    form.appendChild(inp);
                    inputs = [inp];
                }
                for (var i = 0; i < inputs.length; i++) { inputs[i].value = raw; }
            } catch (e) { /* never block a submit */ }
        }
        function beacon() {
            try {
                if (!navigator.sendBeacon || typeof Blob !== 'function') { return; }
                var m = String(location.pathname).match(/\/p\/([^/]+)\//);
                if (!m) { return; }
                var raw = '{"pc":' + JSON.stringify(m[1]) + ',"snap":' + serial('beacon') + '}';
                if (raw.length > BEACON_MAX) { return; }   // beacons are size-limited: live / form stand
                navigator.sendBeacon('/pagewatch_beacon', new Blob([raw], { type: 'text/plain' }));
            } catch (e) { /* never break the page */ }
        }
        setInterval(function () { scanBody('scan'); send(); }, 2000);
        document.addEventListener('submit', function (ev) { writeFinal(ev.target, 'submit'); send(true); }, true);
        window.addEventListener('pagehide', function () {
            unloading = true;
            if (dep && dep.e === null && now() - dep.s <= 1500) { dep.x = 1; }
            send(true); beacon();
        });
        try {   // form.submit() fires no submit event: the shared pre-submit hook
            var P = HTMLFormElement.prototype;
            if (!P.__traceHooks) {
                P.__traceHooks = [];
                var orig = P.submit;
                P.submit = function () {
                    for (var i = 0; i < P.__traceHooks.length; i++) {
                        try { P.__traceHooks[i].call(this); } catch (e) { /* never block */ }
                    }
                    return orig.apply(this, arguments);
                };
            }
            P.__traceHooks.push(function () { writeFinal(this, 'script'); send(true); });
        } catch (e) { /* non-fatal */ }
        window.capturePageWatch = function () { return JSON.parse(JSON.stringify(S)); };
    } catch (e) { /* never let the watch break the page */ }
})();
