/* THE SERVER-SIDE PAGE CLOCK, browser half (core/page_clock.py, 2026-12-03;
   ported from the Experts round clock, lightswitch.js).

   Reads js_vars.page_clock (the server's view) and drives the round top bar's
   countdown (_static/global/html/round_topbar.html):

     state 'fresh'    the clock has not started: it starts once the page is
                      ACTUALLY ON SCREEN (whenShown below), and only then is
                      {type: 'page_clock', ev: 'start'} sent over the live
                      socket; the server stamps it on arrival (first wins).
                      Until then the bar shows the full time.
     state 'running'  a reload / reopen: the countdown continues from the time
                      already used (the server's `elapsed`, plus the time since
                      this request), and the reload note is shown.
     state 'over'     the time ran out while the page was closed: the note says
                      so, the answer controls are locked, and the page submits
                      itself when the note closes.

   At 0:00 the page submits itself with round_clock_timed_out = 1 (the server
   checks it against its own clock). Off (page_clock.on false), or no
   js_vars: nothing happens. Every step is wrapped: a clock must never break a
   page. */
(function () {
    'use strict';
    var V = null;
    try { V = (typeof js_vars !== 'undefined' && js_vars) ? js_vars.page_clock : null; } catch (e) { V = null; }
    if (!V || !V.on) { return; }

    var LOW_AT = 10;   // seconds: the digits and the fill turn amber
    function $(id) { return document.getElementById(id); }
    function now() { return Date.now(); }
    // seconds since this page was requested: the server measured `elapsed`
    // when it served the page, so the load time is added on top
    function sinceRequest() {
        try { return Math.max(0, window.performance.now() / 1000); } catch (e) { return 0; }
    }

    /* ---- the live message: oTree loads its live script AFTER the page
       content, so a message sent early waits for liveSend (every 200 ms, up to
       10 s); the socket itself queues until it is open. */
    function send(msg, tries) {
        try {
            if (typeof liveSend !== 'function') {
                if ((tries || 0) < 50) { setTimeout(function () { send(msg, (tries || 0) + 1); }, 200); }
                return;
            }
            msg.type = 'page_clock';
            if (V.pageIndex !== undefined && V.pageIndex !== null) { msg.page_index = V.pageIndex; }
            liveSend(msg);
        } catch (e) { /* the page stays untimed on the server */ }
    }

    /* ---- the countdown in the top bar */
    function render(left) {
        var clock = $('round-timer-clock'), fill = $('round-timer-fill'), box = $('round-timer');
        if (clock) { clock.textContent = Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0'); }
        if (fill) { fill.style.width = (100 * left / V.limit) + '%'; }
        if (box) { box.classList.toggle('is-low', left <= LOW_AT); }
    }
    function countdown(elapsed, onZero) {
        var start = now() - 1000 * (elapsed || 0), stopped = false, id = null;
        function left() { return Math.max(0, V.limit - Math.floor((now() - start) / 1000)); }
        function tick() {
            if (stopped) { return; }
            var l = left();
            render(l);
            if (l === 0) { stopped = true; clearInterval(id); onZero(); }
        }
        id = setInterval(tick, 250);
        tick();
    }

    /* ---- submitting at a time-out */
    var submitted = false;
    function form() { return document.querySelector('form'); }
    function submitTimedOut() {
        if (submitted) { return; }
        submitted = true;
        try {
            var flag = $('round_clock_timed_out');
            if (flag) { flag.value = '1'; }
            var f = form();
            if (!f) { return; }
            // a time-out must not be held by an empty required field
            f.querySelectorAll('[required]').forEach(function (el) { el.removeAttribute('required'); });
            var btn = f.querySelector('.next-button, button[type=submit], input[type=submit]');
            // requestSubmit fires the submit event (the time-on-page and
            // tab-monitor listeners need it); submit() is the old-browser floor
            if (f.requestSubmit) { f.requestSubmit(btn || undefined); } else { f.submit(); }
        } catch (e) {
            try { form().submit(); } catch (e2) { /* nothing more to do */ }
        }
    }
    function lockAnswers() {
        try {
            var f = form();
            if (!f) { return; }
            f.querySelectorAll('input, select, textarea, button').forEach(function (el) {
                if (el.type === 'hidden' || el.type === 'submit' || el.classList.contains('next-button')) { return; }
                el.disabled = true;
            });
        } catch (e) { /* never block */ }
    }

    /* ---- the reload note: fixed at the top (base.css .clock-note), closes on
       OK or after noteMs (round_clock_note_s, 5 s by default) */
    function note(text, ms, onClose) {
        try {
            var n = document.createElement('div');
            n.className = 'clock-note';
            n.id = 'clock-note';
            n.setAttribute('role', 'status');
            var t = document.createElement('span');
            t.className = 'clock-note__text';
            t.textContent = text;
            var b = document.createElement('button');
            b.type = 'button';
            b.className = 'clock-note__ok';
            b.textContent = 'OK';
            var closed = false;
            function close() {
                if (closed) { return; }
                closed = true;
                n.hidden = true;
                if (onClose) { try { onClose(); } catch (e) { /* never block */ } }
            }
            b.addEventListener('click', close);
            n.appendChild(t);
            n.appendChild(b);
            document.body.appendChild(n);
            if (ms) { setTimeout(close, ms); }
        } catch (e) { if (onClose) { onClose(); } }
    }

    /* ---- WHEN THE PAGE IS ACTUALLY ON SCREEN. cb runs ONCE, after all of:
         1. window 'load' (every stylesheet, script and image is in),
         2. document.fonts.ready,
         3. every <img> inside the card complete,
         4. the card laid out (it has a size),
         5. the tab VISIBLE (a background tab waits for visibilitychange),
         6. two animation frames (= painted). A visible page whose frames never
            come starts 1 s later; a hidden one never does. */
    function pageVisible() { try { return document.visibilityState !== 'hidden'; } catch (e) { return true; } }
    function whenShown(roots, cb) {
        var fired = false, painting = false, poll = null, fontsOk = true;
        try {
            if (document.fonts && document.fonts.ready && document.fonts.ready.then) {
                fontsOk = false;
                document.fonts.ready.then(function () { fontsOk = true; check(); }, function () { fontsOk = true; check(); });
            }
        } catch (e) { fontsOk = true; }
        roots = (roots || []).filter(function (el) { return !!el; });
        function laidOut() { return roots.every(function (el) { return el.offsetWidth > 0 && el.offsetHeight > 0; }); }
        function imgsDone() {
            return roots.every(function (el) {
                return Array.prototype.every.call(el.querySelectorAll('img'), function (im) { return im.complete; });
            });
        }
        function ready() {
            try { return document.readyState === 'complete' && fontsOk && pageVisible() && laidOut() && imgsDone(); }
            catch (e) { return true; }
        }
        function fire() {
            if (fired) { return; }
            if (!ready()) { painting = false; return; }
            fired = true;
            if (poll) { clearInterval(poll); }
            try { cb(); } catch (e) { /* never block */ }
        }
        function check() {
            if (fired || painting || !ready()) { return; }
            painting = true;
            if (window.requestAnimationFrame) {
                window.requestAnimationFrame(function () { window.requestAnimationFrame(fire); });
                setTimeout(fire, 1000);   // fire() re-checks visibility: never in a hidden tab
            } else { fire(); }
        }
        try {
            window.addEventListener('load', check);
            document.addEventListener('visibilitychange', check);
        } catch (e) { /* the poll covers it */ }
        poll = setInterval(check, 100);
        check();
    }

    function begin() {
        try {
            if (V.state === 'over') {
                render(0);
                lockAnswers();
                // the time ran out while the page was closed: say so, then go on
                note(V.noteText + (V.timedOut ? V.noteTimedOut : ''), V.noteMs, submitTimedOut);
                return;
            }
            if (V.state === 'running') {
                if (V.resumed) { note(V.noteText, V.noteMs, null); }
                countdown((V.elapsed || 0) + sinceRequest(), submitTimedOut);
                return;
            }
            // fresh: the clock starts once the card is on screen
            whenShown([document.querySelector('.screen-card') || document.body], function () {
                send({ ev: 'start', clock_start: now() / 1000, load_to_clock: Math.round(sinceRequest() * 1000) });
                window.__pageClockStarted = now();
                countdown(0, submitTimedOut);
            });
        } catch (e) { /* the page stays untimed */ }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', begin);
    } else {
        begin();
    }
})();
