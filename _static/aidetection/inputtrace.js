/* THE INPUT TRACER, browser half (AI detection iteration 4, 2026-12-07).
   Server half: aidetection/inputtrace.py (store, derivations). README:
   aidetection/README.md, "The input tracer".

   ONE SCRIPT for what the participant (or an agent) does INSIDE the page:
   pointer path, clicks, keystroke times, value changes, paste / copy,
   hand-back timing. It replaced three recorders, whose outputs are now
   DERIVED on the server from this one stream (inputtrace.py, proven equal by
   scripts/tests/inputtrace_legacy_equivalence_test.py):
     _static/aidetection/pagewatch.js   its input half (path, clk, der, hb);
                                        its window half (win, focus, pres
                                        edges, inj) is the screen recorder's
     _static/aidetection/pagetrace.js   the per-field trace
     _static/global/js/telemetry_capture.js  the welcome + quiz behaviour
                                        capture (telemetry_welcome / _quiz)

   RECORD-ONLY. Nothing here is ever shown, nothing decides. Runs only where
   the server put js_vars.INPUTTRACE (inputtrace.js_vars), after screenrec.js
   (same page load id, same clock origin, its pointer presence). NEVER: key
   identities, field values, clipboard contents. Values are held in memory
   only to see that they changed.

   THE STREAM: events [t, kind, ...], t = ms since the page load (the screen
   recorder's origin); the kinds are listed in inputtrace.py. Transport: the
   screen recorder's (window.AIDStream): live 'inputtrace' batches every 2 s,
   the hidden input `inputtrace_final` on the POST, /inputtrace_beacon.

   Every step is wrapped: instrumentation must never break a page. */
(function () {
  'use strict';
  try {
    var C = (window.js_vars && window.js_vars.INPUTTRACE) || null;
    if (!C || window.__inputtrace || typeof window.AIDStream !== 'function') { return; }
    var SR = window.__screenrec || null;
    var PERF = (window.performance && performance.now) ? performance : null;
    var P0 = (SR && typeof SR.p0 === 'number') ? SR.p0 : (PERF ? PERF.now() : 0);
    var T0 = Date.now();
    function preciseNow() { return PERF ? PERF.now() - P0 : Date.now() - T0; }
    function now() { return Math.round(preciseNow()); }
    function ptr() {
      try { if (SR && SR.ptr) { return SR.ptr(); } } catch (e) { /* none */ }
      return { on: false, since: null, off: null, oe: 0, ph: false };
    }

    var LOAD = String(C.load || T0), PI = (typeof C.pi === 'number') ? C.pi : null;
    var CAP = parseInt(C.cap, 10) || 6000;
    // per-kind caps: the old recorders' (page watch path 1500 / clicks 300 /
    // idle 200); hand-back events and raw value events 2000 each (the
    // derivations take the old 500 / 400 out of them)
    var CAP_PATH = 1500, CAP_CLK = 300, CAP_HB = 2000, CAP_E = 2000, CAP_IDLE = 200,
        CAP_TPX = 50, SAMPLE_MS = 50, RING = 32;
    var TELEPORT_PX = 300, ALT_FAR = 200, ALT_NEAR = 30, APPROACH_MS = 300,
        APPROACH_JUMP_PX = 100, AT_DOWN_PX = 2, POINTER_WINDOW_MS = 500;
    var IDLE_MIN_MS = 500, HB_POLL_MS = 250, HB_THROTTLE_MS = 100, HB_TRIG_MS = 2000;
    var FINAL_NAME = 'inputtrace_final';
    var OUR_INPUTS = { inputtrace_final: 1, screenrec_final: 1, pagetrace_final: 1, pagewatch_final: 1 };

    var STREAM = window.AIDStream({ type: 'inputtrace', finalName: FINAL_NAME,
                                    beaconPath: '/inputtrace_beacon', cap: CAP, load: LOAD,
                                    pi: PI, pg: String(C.pg || ''), sendMs: 2000, resendMs: 2500,
                                    beaconMax: 60000, beforeCut: beforeCut });
    var exited = false;
    function push(e) { STREAM.push(e); }

    // ---- N: the exact counters (past every cap) -------------------------------
    var N = { mm: 0, mo: 0, mu: 0, mt: 0, cl: 0, ci: 0, sc: 0, kd: 0,
              hn: { k: 0, i: 0, c: 0, v: 0, s: 0, w: 0, f: 0, vnp: 0 }, hp: 0,
              la: null, mx: 0, lv: null, po: 0, ko: 0, io: 0, tp: 0, rj: 0, al: 0, na: 0,
              eo: 0, ho: 0, oe: 0 };
    var lastN = '', lastES = '';
    function beforeCut() {
      // called by the transport before every batch is cut (live tick, form,
      // beacon), also after the exit (a pagehide beacon carries the last
      // state): the counters and the end-state scan, when they changed
      pushState(false);
    }
    function pushState(force) {
      try {
        var t = now();
        try { N.oe = ptr().oe || 0; } catch (e2) { /* none */ }
        var n = JSON.stringify(N);
        if (force || n !== lastN) { lastN = n; STREAM.pushRaw([t, 'N', JSON.parse(n)]); }
        var es = JSON.stringify(scanFields());
        if (force || es !== lastES) { lastES = es; STREAM.pushRaw([t, 'ES'].concat(JSON.parse(es))); }
      } catch (e) { /* none */ }
    }
    push([0, 'L', { t0: T0, v: 1 }]);

    // ---- field helpers (the page trace's and the page watch's rules) --------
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
    function rawKey(el) { return String((el && (el.name || el.id)) || '').slice(0, 60); }
    function fieldKey(el) {   // the page trace's key: our own inputs are never fields
      var k = rawKey(el);
      return OUR_INPUTS[k] ? '' : k;
    }
    function skip(el) {
      try { return !!(el.closest && el.closest('.hp-decoy, #liveform')); } catch (e) { return false; }
    }
    function ignoredTarget(el) {   // data-trace-ignore: a control that is not part of the study
      try {
        for (var n = el; n && n.nodeType === 1; n = n.parentNode) {
          if (n.hasAttribute && n.hasAttribute('data-trace-ignore')) { return true; }
        }
      } catch (e) { /* none */ }
      return false;
    }
    var HB_SKIP_TYPES = { hidden: 1, submit: 1, button: 1, image: 1, reset: 1, file: 1 };
    function hbField(el) {   // the page watch's key for the hand-back events
      try {
        if (!el || el.nodeType !== 1) { return null; }
        var tag = el.tagName;
        if (tag !== 'INPUT' && tag !== 'SELECT' && tag !== 'TEXTAREA') { return null; }
        if (tag === 'INPUT' && HB_SKIP_TYPES[String(el.type || '').toLowerCase()]) { return null; }
        if (OUR_INPUTS[el.name] || ignoredTarget(el)) { return null; }
        if (el.form && el.form.id === 'liveform') { return null; }
        return String(el.name || el.id || tag.toLowerCase()).slice(0, 40);
      } catch (e) { return null; }
    }

    // ---- hand-back (HB) events: k i c v f s w (the page watch's v5) -----------
    var hbBase = {}, hbLastPtr = null, hbLastKey = null, hbLastS = -1e9, hbLastW = -1e9,
        hbTrig = null, hbLastGap = 0, hbSub = null, nIdle = 0, fiDone = false, faDone = false,
        ffDone = false;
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
      } catch (e) { /* none */ }
      return out;
    }
    function hbPush(rec, kind) {
      N.hn[kind] = (N.hn[kind] || 0) + 1;
      N.hp += 1;
      if (N.hp <= CAP_HB) { push(rec); } else { N.ho += 1; }
    }
    function hbAct(t) {
      var la = N.la;
      hbLastGap = la === null ? t : t - la;   // the first gap: from page load
      if (hbLastGap > N.mx) { N.mx = hbLastGap; }
      if (hbLastGap >= IDLE_MIN_MS) {
        if (nIdle < CAP_IDLE) { nIdle += 1; push([t, 'G', la === null ? 0 : la]); }
        else { N.io += 1; }
      }
      N.la = t;
    }
    function hbFirst(t, kind, tr) {
      if (!faDone) { faDone = true; push([t, 'FA', kind, tr ? 1 : 0]); }
      if (tr && !fiDone) { fiDone = true; push([t, 'FI', kind]); }
    }
    function hbSince(x, t) { return x === null ? null : t - x; }
    function hbValue(t, kind, key, tr) {
      var pm = hbSince(hbLastPtr, t), kd = hbSince(hbLastKey, t);
      hbPush([t, kind, key, tr ? 1 : 0, pm, kd], kind);
      if ((pm === null || pm > 300) && (kd === null || kd > 300)) { N.hn.vnp += 1; }
      N.lv = [t, key, kind];
    }
    function hbScan(t, target, kind, tr) {
      try {
        var cur = hbCollect(), changed = false;
        for (var key in cur) {
          if (!(key in hbBase)) { hbBase[key] = cur[key]; continue; }   // a new field: baseline
          if (cur[key] === hbBase[key]) { continue; }
          hbBase[key] = cur[key];
          changed = true;
          if (key === target) { hbValue(t, kind, key, tr); hbFirst(t, kind, tr); }
          else { hbValue(t, 'v', key, 0); }
        }
        if (changed) { hbAct(t); }
      } catch (e) { /* none */ }
    }
    function hbOnValue(kind) {
      return function (ev) {
        try {
          var key = hbField(ev.target);
          if (key === null) { return; }
          hbScan(now(), key, kind, ev.isTrusted !== false);
        } catch (e) { /* none */ }
      };
    }
    document.addEventListener('input', hbOnValue('i'), true);
    document.addEventListener('change', hbOnValue('c'), true);
    setInterval(function () { hbScan(now(), null, 'v', false); }, HB_POLL_MS);
    document.addEventListener('DOMContentLoaded', function () { hbBase = {}; hbScan(now(), null, 'v', false); });

    // ---- E: every DOM input / change event (the page trace's per-field
    // counts, both recorders' input jumps) -------------------------------------
    var nE = 0, lastPointer = -1e9, keysSinceChange = {}, fields = {};
    function rec(key) {
      if (!fields[key]) { fields[key] = { keydowns: 0, inputs: 0, changes: 0 }; }
      return fields[key];
    }
    function onRaw(ev, kind) {
      try {
        var el = ev.target;
        if (!el || el.nodeType !== 1) { return; }
        var isStr = typeof el.value === 'string', kc = kindOf(el);
        if (!isStr && !kc) { return; }
        var t = now(), key = rawKey(el), fl = 0, ft = fieldKey(el);
        if (skip(el)) { fl |= 1; }
        if (OUR_INPUTS[key]) { fl |= 2; }
        var typ = (el.type || '').toLowerCase();
        if (typ === 'range') { fl |= 16; }
        if (kc && !(fl & 1) && ft) {
          var f = rec(ft);
          if (kind === 'i') { f.inputs += 1; } else { f.changes += 1; }
          if (kc === 'text') {
            if (kind === 'i') {
              if (!keysSinceChange[ft]) { fl |= 4; }   // a value with no keydown on this field
              keysSinceChange[ft] = 0;
            }
          } else if (kind === 'c' || typ === 'range') {
            if (preciseNow() - lastPointer <= POINTER_WINDOW_MS) { fl |= 8; }
          }
        }
        var e = [t, 'E', kind, key, isStr ? el.value.length : -1, kc === 'text' ? 't' : (kc ? 'c' : ''), fl];
        if (nE < CAP_E) { nE += 1; push(e); } else { N.eo += 1; }
      } catch (e2) { /* none */ }
    }
    document.addEventListener('input', function (ev) { onRaw(ev, 'i'); }, true);
    document.addEventListener('change', function (ev) { onRaw(ev, 'c'); }, true);

    // ---- keys, focus, scroll, wheel, touch, paste, copy -------------------------
    document.addEventListener('keydown', function (ev) {
      try {
        var t = now(), tr = ev.isTrusted !== false, el = ev.target;
        N.kd += 1;
        hbLastKey = t;
        var hk = [t, 'k', hbField(el) || '', tr ? 1 : 0];
        try {
          var ft = fieldKey(el);
          if (ft && kindOf(el)) {
            hk.push(ft);                         // the page trace's per-field keydown
            rec(ft).keydowns += 1;
            keysSinceChange[ft] = (keysSinceChange[ft] || 0) + 1;
          }
        } catch (e2) { /* none */ }
        hbPush(hk, 'k');
        hbAct(t); hbFirst(t, 'k', tr);
        hbTrig = { t: t, k: 'k', ga: hbLastGap, mx: N.mx, tr: tr ? 1 : 0, rec: null };
      } catch (e) { /* none */ }
    }, true);
    document.addEventListener('focusin', function (ev) {
      try {
        var key = hbField(ev.target);
        if (key === null) { return; }
        var t = now(), tr = ev.isTrusted !== false;
        hbPush([t, 'f', key, tr ? 1 : 0], 'f');
        if (!ffDone) { ffDone = true; push([t, 'FF', key]); }
        hbAct(t);
      } catch (e) { /* none */ }
    }, true);
    window.addEventListener('scroll', function (ev) {
      try {
        var t = now();
        N.sc += 1;
        if (t - hbLastS >= HB_THROTTLE_MS) {
          hbLastS = t;
          hbPush([t, 's', '', ev.isTrusted !== false ? 1 : 0], 's');
        } else { N.hn.s += 1; }
        hbAct(t);
      } catch (e) { /* none */ }
    }, true);
    document.addEventListener('wheel', function (ev) {
      try {
        var t = now(), tr = ev.isTrusted !== false;
        if (t - hbLastW >= HB_THROTTLE_MS) {
          hbLastW = t;
          hbPush([t, 'w', '', tr ? 1 : 0], 'w');
        } else { N.hn.w += 1; }
        hbAct(t); hbFirst(t, 'w', tr);
      } catch (e) { /* none */ }
    }, { capture: true, passive: true });
    document.addEventListener('touchstart', function (ev) {
      try {
        var t = now(); hbLastPtr = t; lastPointer = preciseNow();
        hbAct(t); hbFirst(t, 't', ev.isTrusted !== false);
      } catch (e) { /* none */ }
    }, { capture: true, passive: true });
    document.addEventListener('paste', function () { try { push([now(), 'PA']); } catch (e) { /* none */ } }, true);
    document.addEventListener('copy', function () { try { push([now(), 'CO']); } catch (e) { /* none */ } }, true);
    var leftSinceMove = false;
    window.addEventListener('focus', function () { try { hbAct(now()); } catch (e) { /* none */ } });
    window.addEventListener('blur', function () {
      try { leftSinceMove = true; hbAct(now()); } catch (e) { /* none */ }
    });
    document.addEventListener('visibilitychange', function () {
      try {
        if (document.hidden) { leftSinceMove = true; STREAM.flush(); STREAM.beacon(); }
      } catch (e) { /* none */ }
    });

    // ---- pointer: path, raw-move derivations (the page watch's v2-v4) -------
    var seenOff = null;
    function syncBreak() {
      // a pointer exit since the last look (the screen recorder's O) breaks
      // the pointer stream like a blur: the next move is a RE-ENTRY
      var p = ptr();
      if (p.off !== null && p.off !== seenOff) { seenOff = p.off; leftSinceMove = true; }
      return p;
    }
    function atOrigin(ev) { return ev && ev.clientX === 0 && ev.clientY === 0; }
    var lastSample = null, nPath = 0, raw1 = null, raw2 = null, lastMoveP = null, ring = [];
    function addTeleport(px) {
      N.tp += 1;
      if (N.tp <= CAP_TPX) { push([now(), 'TP', Math.round(px)]); }
    }
    document.addEventListener('mousemove', function (ev) {
      try {
        var t = now(), x = Math.round(ev.clientX), y = Math.round(ev.clientY);
        lastPointer = preciseNow();
        var p = syncBreak();
        var cur = { t: t, x: x, y: y, j: null, tp: false, br: leftSinceMove };
        N.mm += 1;
        if (ev.isTrusted === false) { N.mt += 1; }
        var originMove = false;
        if (p.on) { N.mo += 1; }
        else if (p.ph || atOrigin(ev)) { originMove = atOrigin(ev); }
        else { N.mu += 1; }
        if (originMove) { return; }
        hbLastPtr = t; hbAct(t); hbFirst(t, 'm', ev.isTrusted !== false);
        if (raw1) {
          var d1 = Math.hypot(x - raw1.x, y - raw1.y);
          cur.j = Math.round(d1);
          if (d1 > TELEPORT_PX) {
            if (leftSinceMove) { N.rj += 1; }
            else { addTeleport(d1); cur.tp = true; }
          }
          if (raw2 && d1 > ALT_FAR && Math.hypot(x - raw2.x, y - raw2.y) < ALT_NEAR) { N.al += 1; }
        }
        leftSinceMove = false;
        raw2 = raw1; raw1 = cur; lastMoveP = preciseNow();
        ring.push(t); if (ring.length > RING) { ring.shift(); }
        if (!lastSample || t - lastSample.t >= SAMPLE_MS) {
          if (nPath < CAP_PATH) { nPath += 1; push([t, 'P', x, y]); lastSample = { t: t, x: x, y: y }; }
          else { N.po += 1; }
        }
      } catch (e) { /* none */ }
    }, true);
    ['pointermove', 'pointerdown'].forEach(function (k) {
      document.addEventListener(k, function () { lastPointer = preciseNow(); }, true);
    });

    // ---- clicks: CD / CU / CC (the page watch's clk records) -----------------
    var nClk = 0, openDown = false, openDownP = null;
    function pushClk(e) {
      if (nClk < CAP_CLK) { nClk += 1; push(e); return true; }
      N.ko += 1; return false;
    }
    function onClick(kind) {
      return function (ev) {
        try {
          if (kind === 'd') { lastPointer = preciseNow(); }
          if (kind === 'c') { N.cl += 1; }
          if (ignoredTarget(ev.target)) { N.ci += 1; return; }
          var t = now(), tp = preciseNow();
          var p = syncBreak();
          if (kind !== 'c') {
            if (kind === 'd') { hbScan(t, null, 'v', false); }
            hbLastPtr = t; hbAct(t);
            if (kind === 'd') { hbFirst(t, 'd', ev.isTrusted !== false); }
          }
          var inside = !!p.on;
          var ea = (p.on && p.since !== null) ? t - p.since : null;
          var ob = null;
          if (p.on && p.since !== null) { ob = p.off === null ? p.since : p.since - p.off; }
          var since = lastMoveP === null ? null : Math.round((tp - lastMoveP) * 10) / 10;
          var foc = null;
          try { foc = document.hasFocus(); } catch (er) { /* none */ }
          var e = { x: Math.round(ev.clientX), y: Math.round(ev.clientY), in: inside, ea: ea, ob: ob,
                    foc: foc, tr: ev.isTrusted !== false, sm: since };
          if (kind === 'd') {
            var nm = 0;
            for (var r = ring.length - 1; r >= 0 && ring[r] >= t - APPROACH_MS; r--) { nm += 1; }
            var dl = raw1 ? Math.round(Math.hypot(e.x - raw1.x, e.y - raw1.y)) : null;
            e.nm = nm; e.jp = raw1 ? raw1.j : null; e.dl = dl;
            e.aj = nm === 1 ? (raw1 ? raw1.j : null) : (nm === 0 ? dl : null);
            var onPoint = dl !== null && dl <= AT_DOWN_PX;
            var ref = onPoint ? raw2 : raw1;
            if (onPoint ? (raw1 && raw1.br) : leftSinceMove) { ref = null; }
            var pb = ref ? Math.hypot(e.x - ref.x, e.y - ref.y) : null;
            e.tp = 0;
            if (pb !== null && pb > TELEPORT_PX && !(onPoint && raw1 && raw1.tp)) { addTeleport(pb); e.tp = 1; }
            if (nm <= 1 && e.aj !== null && e.aj > APPROACH_JUMP_PX) { N.na += 1; }
            openDown = true; openDownP = tp;
            hbTrig = { t: t, k: 'd', ga: hbLastGap, mx: N.mx, tr: ev.isTrusted !== false ? 1 : 0, hp: tp };
            pushClk([t, 'CD', e]);
          } else if (kind === 'u') {
            if (openDown) {
              e.h = Math.round((tp - openDownP) * 10) / 10;
              if (hbTrig && hbTrig.k === 'd' && hbTrig.hp === openDownP) { hbTrig.h = e.h; }
              openDown = false; openDownP = null;
            }
            pushClk([t, 'CU', e]);
          } else {
            pushClk([t, 'CC', e]);
            // a click that will NAVIGATE is the last event of the page: the
            // pending batches ride the POST (a submit) or a beacon (a link)
            var nav = navigating(ev.target);
            if (nav === 'submit') { hbSubmit('click', ev.isTrusted !== false); STREAM.writeForm(ev.target); }
            STREAM.flush();
            if (nav === 'link') { finish('link'); STREAM.flush(); STREAM.beacon(); }
          }
        } catch (er) { /* none */ }
      };
    }
    document.addEventListener('mousedown', onClick('d'), true);
    document.addEventListener('mouseup', onClick('u'), true);
    document.addEventListener('click', onClick('c'), true);

    // ---- the submit (SB) and the page exit (X) --------------------------------
    function hbSubmit(via, ctr) {
      try {
        var t = now();
        hbScan(t, null, 'v', false);      // a value set by script just before the submit
        if (hbSub !== null && t - hbSub < 1000) { return; }
        var sub;
        if (hbTrig && t - hbTrig.t <= HB_TRIG_MS) {
          sub = { d: hbTrig.t, k: hbTrig.k, ga: hbTrig.ga, mx: hbTrig.mx, tr: hbTrig.tr,
                  h: hbTrig.h === undefined ? null : hbTrig.h };
        } else {
          var ga = N.la === null ? t : t - N.la;
          sub = { d: t, k: 's', ga: ga, mx: Math.max(N.mx, ga),
                  tr: (ctr === undefined || ctr === null) ? null : (ctr ? 1 : 0), h: null };
        }
        sub.via = via;
        hbSub = t;
        push([t, 'SB', sub]);
      } catch (e) { /* never block a submit */ }
    }
    function finish(via) {
      if (exited) { return; }
      pushState(true);
      exited = true;
      if (STREAM.over()) { STREAM.pushRaw([now(), 'Z', STREAM.over()]); }
      STREAM.pushRaw([now(), 'X', via]);
    }
    function navigating(el) {
      try {
        var n = el && el.closest ? el.closest('button, input, a') : null;
        if (!n) { return ''; }
        if (n.tagName === 'A') {
          var href = n.getAttribute('href') || '';
          return (href && href.charAt(0) !== '#' && href.toLowerCase().indexOf('javascript:') !== 0) ? 'link' : '';
        }
        var type = String(n.getAttribute('type') || (n.tagName === 'BUTTON' ? 'submit' : '')).toLowerCase();
        if ((type === 'submit' || type === 'image') && !n.disabled && n.form) { return 'submit'; }
      } catch (e) { /* none */ }
      return '';
    }
    document.addEventListener('submit', function (ev) {
      try { hbSubmit('submit'); finish('submit'); STREAM.writeForm(ev.target); STREAM.flush(); }
      catch (e) { /* never block a submit */ }
    }, true);
    window.addEventListener('pagehide', function () {
      try { finish('pagehide'); STREAM.flush(); STREAM.beacon(); } catch (e) { /* none */ }
    });
    try {   // form.submit() fires no submit event: the shared pre-submit hook
      var FP = HTMLFormElement.prototype;
      if (!FP.__traceHooks) {
        FP.__traceHooks = [];
        var origSubmit = FP.submit;
        FP.submit = function () {
          for (var i = 0; i < FP.__traceHooks.length; i++) {
            try { FP.__traceHooks[i].call(this); } catch (e) { /* never block */ }
          }
          return origSubmit.apply(this, arguments);
        };
      }
      FP.__traceHooks.push(function () { hbSubmit('script'); finish('script'); STREAM.writeForm(this); STREAM.flush(); });
    } catch (e) { /* non-fatal */ }

    // ---- ES: the end-state scan (the page trace's) -----------------------------
    function hasValue(el) {
      var k = kindOf(el);
      if (k === 'text') { return (el.value || '') !== ''; }
      var t = (el.type || '').toLowerCase();
      if (t === 'radio' || t === 'checkbox') { return !!el.checked; }
      if ((el.tagName || '').toLowerCase() === 'select') { return (el.value || '') !== ''; }
      return false;   // a range always has a value: not judged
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
    // values at LOAD (the server's render, then after oTree restores
    // unsubmitted inputs): an answer still holding its load value was given
    // on an earlier attempt. Held in memory only.
    var loadVals = {}, reshown = false;
    function takeLoadVals() {
      try {
        var els = document.querySelectorAll('input, select, textarea');
        for (var i = 0; i < els.length; i++) {
          var el = els[i], key = fieldKey(el);
          if (!key || !kindOf(el) || skip(el)) { continue; }
          var f = fields[key];
          if (f && (f.inputs || f.changes || f.keydowns)) { continue; }
          if (kindOf(el) === 'text' && (el.defaultValue || '') !== ''
                  && el.value === el.defaultValue) { loadVals[key] = ''; continue; }
          loadVals[key] = valueOf(key);
        }
        for (var k in loadVals) { if (loadVals[k]) { reshown = true; } }
      } catch (e) { /* none */ }
    }
    takeLoadVals();
    document.addEventListener('DOMContentLoaded', function () { setTimeout(takeLoadVals, 0); });
    window.addEventListener('load', function () { setTimeout(takeLoadVals, 0); });
    function scanFields() {
      var zero = [], noEvent = [], prefilled = [], carried = [], seen = {};
      try {
        var els = document.querySelectorAll('input, select, textarea');
        for (var i = 0; i < els.length; i++) {
          var el = els[i], key = fieldKey(el);
          if (!key || seen[key] || !kindOf(el) || !hasValue(el) || skip(el)) { continue; }
          seen[key] = 1;
          var f = fields[key];
          if (kindOf(el) === 'text' && (el.defaultValue || '') !== ''
                  && el.value === el.defaultValue && (!f || !f.inputs)) {
            prefilled.push(key);
            continue;
          }
          if (loadVals[key] && valueOf(key) === loadVals[key]) { carried.push(key); continue; }
          if (kindOf(el) === 'text' && (!f || !f.keydowns)) { zero.push(key); }
          if (!f || (!f.inputs && !f.changes)) { noEvent.push(key); }
        }
      } catch (e) { /* none */ }
      return [zero, noEvent, prefilled, carried, reshown ? 1 : 0];
    }

    // ---- start -------------------------------------------------------------------
    window.addEventListener('load', function () { setTimeout(function () { STREAM.flush(); }, 300); });
    setInterval(function () { if (!exited) { STREAM.flush(); } }, 2000);
    window.__inputtrace = { load: LOAD, pi: PI,
                            pending: function () { return STREAM.pending(); },
                            count: function () { return STREAM.count(); } };
  } catch (e) { /* never let the tracer break the page */ }
})();
