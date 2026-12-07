/* PER-PAGE TRACE, browser half (server: aidetection/pagetrace.py, README
   aidetection/README.md "Per-page trace"). RECORD-ONLY.

   PORTED 2026-12-07 (iteration 2) from the Experts study's
   telemetrycapture.js, which is itself the template's
   _static/global/js/telemetry_capture.js extended with PER-FIELD detail. The
   template's own capture (welcome + quiz, field telemetry_welcome /
   telemetry_quiz) is untouched; this one runs on EVERY page while the session
   config page_trace is on (loaded from aidetection/html/assets.html).

   Records (no key identities, no field values, no clipboard contents):
     counts         mouse moves, clicks, scroll events, keydowns
     key_times      keydown times (ms since load, max 400): typing cadence
     paste / copy   detected (and logged with their time)
     max_input_jump the largest single-input length increase, per field too
                    (a paste without a paste event)
     tab_hidden, window_blurred, event_log (max 200)
     fields         PER FIELD, keyed by the input's name: keydowns, input /
                    change events, set_without_keydown (a text value change
                    with no keydown on that field since its last change),
                    pointer_before_change / no_pointer_before_change (a choice
                    control changed with / without a pointer move or press in
                    the 500 ms before)
     at every write the END-STATE SCAN: zero_keydown_values (text fields
                    holding a value no keydown reached), value_without_event
                    (fields holding a value no input / change event reported:
                    set by script); server-prefilled unchanged values
                    (prefilled_unchanged) and answers carried over from an
                    earlier attempt (carried_unchanged, `reshown`) are kept out
                    of both. The welcome decoy and our own hidden inputs are
                    never fields.

   Transport (the page watch's three channels; one snapshot format, the
   server keeps the latest per page load by (dur, seq)):
     live    liveSend({type:'pagetrace', trace}) every 2 s while something
             changed (monitored pages; `before` pages while page_trace is on)
     form    the final trace in the hidden input `pagetrace_final` of the
             submitted form (submit event, form.submit())
     beacon  POST /pagetrace_beacon on pagehide / hidden tab
   Every step is wrapped: instrumentation must never break a page. */
(function () {
    'use strict';
    try {
        if (window.__pageTrace) { return; }
        window.__pageTrace = true;

        var MAX_KEY_TIMES = 400, MAX_EVENTS = 200, POINTER_WINDOW_MS = 500;
        var SNAP_MAX = 200000, BEACON_MAX = 60000, FINAL_NAME = 'pagetrace_final';
        var OUR_INPUTS = { pagetrace_final: 1, pagewatch_final: 1 };

        function now() {
            return (window.performance && performance.now) ? performance.now() : Date.now();
        }
        var start = now();

        var state = {
            v: 1, page: '', t_epoch: Date.now(), dur: 0, seq: 0, via: '',
            mouse_move_count: 0, click_count: 0, scroll_event_count: 0, keydown_count: 0,
            paste_detected: false, copy_detected: false,
            tab_hidden: false, window_blurred: false,
            key_times: [], max_input_jump: 0, field_max_jump: {}, event_log: [],
            fields: {},
            zero_keydown_values: [], value_without_event: [],
            prefilled_unchanged: [], carried_unchanged: [], reshown: false
        };
        try {
            var m = String(location.pathname).match(/\/p\/[^/]+\/([^/]+)\/([^/]+)\/(\d+)/);
            state.page = m ? (m[1] + '/' + m[2] + '#' + m[3]) : String(location.pathname).slice(0, 80);
        } catch (e) { /* ignore */ }
        var dirty = true;
        var lastPointer = -1e9;
        var keysSinceChange = {};
        var prevLen = {};

        function logEvent(name) {
            if (state.event_log.length < MAX_EVENTS) {
                state.event_log.push({ e: name, t: Math.round(now() - start) });
            }
        }
        function fieldKey(el) {
            var k = (el && (el.name || el.id)) || '';
            return OUR_INPUTS[k] ? '' : k;
        }
        var TEXTISH = { text: 1, number: 1, email: 1, tel: 1, search: 1, url: 1, password: 1 };
        function kindOf(el) {
            var tag = (el.tagName || '').toLowerCase();
            if (tag === 'textarea') { return 'text'; }
            if (tag === 'select') { return 'choice'; }
            if (tag !== 'input') { return ''; }
            var t = (el.type || 'text').toLowerCase();
            if (TEXTISH[t]) { return 'text'; }
            if (t === 'radio' || t === 'checkbox' || t === 'range') { return 'choice'; }
            return '';
        }
        function skip(el) {
            try { return !!(el.closest && el.closest('.hp-decoy, #liveform')); } catch (e) { return false; }
        }
        function rec(key) {
            if (!state.fields[key]) {
                state.fields[key] = { keydowns: 0, inputs: 0, changes: 0, set_without_keydown: 0,
                                      pointer_before_change: 0, no_pointer_before_change: 0 };
            }
            return state.fields[key];
        }
        function hasValue(el) {
            var k = kindOf(el);
            if (k === 'text') { return (el.value || '') !== ''; }
            var t = (el.type || '').toLowerCase();
            if (t === 'radio' || t === 'checkbox') { return !!el.checked; }
            if ((el.tagName || '').toLowerCase() === 'select') { return (el.value || '') !== ''; }
            return false;   // a range always has a value: not judged at write time
        }
        function valueOf(key) {
            try {
                var els = document.getElementsByName(key), out = [];
                for (var i = 0; i < els.length; i++) {
                    var el = els[i], t = (el.type || '').toLowerCase();
                    if (t === 'radio' || t === 'checkbox') { if (el.checked) { out.push(el.value); } }
                    else if (kindOf(el) && t !== 'range') { if ((el.value || '') !== '') { out.push(el.value); } }
                }
                return out.join('\u0001');
            } catch (e) { return ''; }
        }
        // Values at LOAD (the server's render, then after oTree's
        // preserve_unsubmitted_inputs and widgets have run): an answer still
        // holding its load value was given on an earlier attempt.
        var loadVals = {};
        function takeLoadVals() {
            try {
                var els = document.querySelectorAll('input, select, textarea');
                for (var i = 0; i < els.length; i++) {
                    var el = els[i], key = fieldKey(el);
                    if (!key || !kindOf(el) || skip(el)) { continue; }
                    var f = state.fields[key];
                    if (f && (f.inputs || f.changes || f.keydowns)) { continue; }
                    if (kindOf(el) === 'text' && (el.defaultValue || '') !== ''
                            && el.value === el.defaultValue) { loadVals[key] = ''; continue; }
                    loadVals[key] = valueOf(key);
                }
                for (var k in loadVals) { if (loadVals[k]) { state.reshown = true; } }
            } catch (e) { /* non-fatal */ }
        }
        takeLoadVals();
        document.addEventListener('DOMContentLoaded', function () { setTimeout(takeLoadVals, 0); });
        window.addEventListener('load', function () { setTimeout(takeLoadVals, 0); });

        function scanFields() {
            var zero = [], noEvent = [], prefilled = [], carried = [], seen = {};
            var els = document.querySelectorAll('input, select, textarea');
            for (var i = 0; i < els.length; i++) {
                var el = els[i], key = fieldKey(el);
                if (!key || seen[key] || !kindOf(el) || !hasValue(el) || skip(el)) { continue; }
                seen[key] = 1;
                var f = state.fields[key];
                if (kindOf(el) === 'text' && (el.defaultValue || '') !== ''
                        && el.value === el.defaultValue && (!f || !f.inputs)) {
                    prefilled.push(key);
                    continue;
                }
                if (loadVals[key] && valueOf(key) === loadVals[key]) { carried.push(key); continue; }
                if (kindOf(el) === 'text' && (!f || !f.keydowns)) { zero.push(key); }
                if (!f || (!f.inputs && !f.changes)) { noEvent.push(key); }
            }
            state.zero_keydown_values = zero;
            state.value_without_event = noEvent;
            state.prefilled_unchanged = prefilled;
            state.carried_unchanged = carried;
        }
        function serial(via) {
            state.dur = Math.round(now() - start);
            state.time_on_page_ms = state.dur;
            state.seq += 1;
            state.via = via;
            try { scanFields(); } catch (e) { /* non-fatal */ }
            return JSON.stringify(state);
        }

        // ---- listeners -----------------------------------------------------
        document.addEventListener('mousemove', function () {
            state.mouse_move_count += 1; lastPointer = now(); dirty = true;
        }, true);
        ['pointermove', 'pointerdown', 'mousedown'].forEach(function (t) {
            document.addEventListener(t, function () { lastPointer = now(); }, true);
        });
        function onValue(ev, kind) {
            try {
                var el = ev.target;
                if (!el || !kindOf(el) || skip(el)) { return; }
                var key = fieldKey(el);
                if (!key) { return; }
                var f = rec(key);
                dirty = true;
                if (kind === 'input') { f.inputs += 1; } else { f.changes += 1; }
                if (kindOf(el) === 'text') {
                    if (kind === 'input') {
                        if (!keysSinceChange[key]) { f.set_without_keydown += 1; }
                        keysSinceChange[key] = 0;
                    }
                } else if (kind === 'change' || (el.type || '').toLowerCase() === 'range') {
                    if (now() - lastPointer <= POINTER_WINDOW_MS) { f.pointer_before_change += 1; }
                    else { f.no_pointer_before_change += 1; }
                }
            } catch (e) { /* non-fatal */ }
        }
        document.addEventListener('input', function (ev) { onValue(ev, 'input'); }, true);
        document.addEventListener('change', function (ev) { onValue(ev, 'change'); }, true);
        document.addEventListener('click', function () { state.click_count += 1; dirty = true; }, true);
        document.addEventListener('scroll', function () { state.scroll_event_count += 1; }, true);
        document.addEventListener('keydown', function (ev) {
            state.keydown_count += 1; dirty = true;
            try {
                var key = fieldKey(ev.target);
                if (key && kindOf(ev.target)) {
                    rec(key).keydowns += 1;
                    keysSinceChange[key] = (keysSinceChange[key] || 0) + 1;
                }
            } catch (e) { /* non-fatal */ }
            if (state.key_times.length < MAX_KEY_TIMES) { state.key_times.push(Math.round(now() - start)); }
        }, true);
        document.addEventListener('paste', function () { state.paste_detected = true; logEvent('PASTE'); dirty = true; }, true);
        document.addEventListener('copy', function () { state.copy_detected = true; logEvent('COPY'); dirty = true; }, true);
        document.addEventListener('input', function (ev) {
            try {
                var el = ev.target;
                if (!el || typeof el.value !== 'string' || skip(el)) { return; }
                var key = fieldKey(el);
                if (!key) { return; }
                var len = el.value.length, jump = len - (prevLen[key] || 0);
                prevLen[key] = len;
                if (jump > state.max_input_jump) { state.max_input_jump = jump; }
                if (jump > (state.field_max_jump[key] || 0)) { state.field_max_jump[key] = jump; }
            } catch (e) { /* non-fatal */ }
        }, true);
        window.addEventListener('blur', function () { state.window_blurred = true; logEvent('WINDOW_BLUR'); dirty = true; });
        window.addEventListener('focus', function () { logEvent('WINDOW_FOCUS'); });

        // ---- transport -----------------------------------------------------
        function send(force) {
            try {
                if (!dirty && !force) { return; }
                if (typeof liveSend !== 'function') { return; }
                // not yet open (or reconnecting): keep it dirty, the 2 s tick retries
                var sock = window.liveSocket;
                if (sock && sock.readyState !== undefined && sock.readyState !== 1) { return; }
                liveSend({ type: 'pagetrace', trace: JSON.parse(serial('live')) });
                dirty = false;
            } catch (e) { /* never break the page */ }
        }
        function beacon() {
            try {
                if (!navigator.sendBeacon || typeof Blob !== 'function') { return; }
                var mm = String(location.pathname).match(/\/p\/([^/]+)\//);
                if (!mm) { return; }
                var raw = '{"pc":' + JSON.stringify(mm[1]) + ',"trace":' + serial('beacon') + '}';
                if (raw.length > BEACON_MAX) { return; }
                navigator.sendBeacon('/pagetrace_beacon', new Blob([raw], { type: 'text/plain' }));
            } catch (e) { /* never break the page */ }
        }
        function writeFinal(form) {
            try {
                if (!form || form.tagName !== 'FORM' || form.id === 'liveform') { form = document.getElementById('form'); }
                if (!form) { beacon(); return; }
                var raw = serial('form');
                if (raw.length > SNAP_MAX) { beacon(); return; }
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
        document.addEventListener('visibilitychange', function () {
            if (document.hidden) { state.tab_hidden = true; logEvent('TAB_HIDDEN'); send(true); beacon(); }
            else { logEvent('TAB_VISIBLE'); }
        });
        document.addEventListener('submit', function (ev) { writeFinal(ev.target); send(true); }, true);
        window.addEventListener('pagehide', function () { send(true); beacon(); });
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
            P.__traceHooks.push(function () { writeFinal(this); send(true); });
        } catch (e) { /* non-fatal */ }
        setInterval(function () { send(false); }, 2000);
        // the first report as soon as the live socket can carry it, so a page
        // with no interaction still has an entry
        window.addEventListener('load', function () { setTimeout(function () { send(true); }, 300); });
        window.capturePageTrace = function () { return JSON.parse(serial('capture')); };
    } catch (e) { /* never let the trace break the page */ }
})();
