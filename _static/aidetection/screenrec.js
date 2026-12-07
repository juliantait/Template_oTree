/* THE SCREEN RECORDER, browser half (AI detection iteration 3, 2026-12-07).
   Server half: aidetection/screenrec.py (store, transport, derivations) and
   aidetection/triggers.py (the tab, side-panel and AI-panel marker triggers).
   README: aidetection/README.md, "The screen recorder".

   ONE SCRIPT for what happens to the page as a window. It replaced
   _static/global/js/tab_monitor.js (the tab monitor's timers, overlay and
   warning modal, credited to Nicolas Orlink, are below, moved), focus_trace.js
   (its numbers are now derived on the server from this stream) and
   _static/aidetection/agentwatch.js (the AI-panel marker watch and its
   BlockOv overlay, moved).

   RUNS ONLY where the server put js_vars.SCREENREC (screenrec.js_vars:
   monitored pages through core/common.monitor_js_vars*, the `before` pages
   through aidetection/hooks.page_context). It RECORDS on every such page;
   whether anything is SHOWN is the server's call per trigger (SCREENREC.trig,
   triggers.client_config): the tab overlay / modal only where the tab trigger
   is armed at 'warn' / 'remove' on an ejecting page, the marker overlay only
   where the marker trigger is at 'warn' / 'remove'. 'record' and unarmed: no
   UI, ever (the lab: nothing visible, Julian 7 Dec).

   THE STREAM: events [t, kind, ...], t = ms since this page load; the kinds
   are listed in screenrec.py. Batches go to the server incrementally:
     live    liveSend every 1 s while there is something new, at once for a
             threshold departure (D) and a marker showing (MS); resent every
             2.5 s until acknowledged (max 10 tries);
     form    every unacknowledged batch rides the POST in the hidden input
             `screenrec_final` (submit event, submit click, form.submit());
     beacon  /screenrec_beacon on pagehide, hidden tab, link click.

   THE TAB RULE (Julian, 7 Dec): only a HIDDEN tab is a tab departure (D with
   k 'h'). A focus loss with the tab still visible (a browser side panel, a
   second screen, an OS dialog) is its own departure kind (k 'b') and feeds
   the side-panel trigger, record-only. The threshold timers are client-side
   as before (tab_monitor_threshold_ms); the server counts.

   Every step is wrapped: instrumentation must never break a page. */
/* AIDStream: THE ONE TRANSPORT of the aidetection streams (the screen
   recorder below and, since iteration 4, the input tracer
   _static/aidetection/inputtrace.js). One batch format, one dedup rule
   (load, seq), three channels:
     live    liveSend({type, pi, load, pg, seq, ev}) every sendMs while there
             is something new (at once for an urgent event); resent every
             resendMs until the server acknowledges ({type, ack: seq}), at
             most MAX_TRIES times;
     form    every unacknowledged batch in the hidden input `finalName` of
             the submitted form ({load, pi, pg, b: [[seq, ev], ...]}), stored
             by aidetection/hooks.page_post BEFORE oTree handles the form;
     beacon  navigator.sendBeacon(beaconPath, {pc, load, pi, pg, b}).
   Replies reach each stream through ONE liveRecv dispatcher keyed by type.
   Defined before the recorder's own guard, so it exists on every page that
   loads this file. Every step is wrapped: it never breaks a page. */
(function () {
  'use strict';
  try {
    if (window.AIDStream) { return; }
    var handlers = {};
    function hookRecv() {
      try {
        var cur = window.liveRecv;
        if (cur && cur.__aidDispatch) { return; }
        var prev = cur;
        var f = function (d) {
          var h = (d && typeof d.type === 'string') ? handlers[d.type] : null;
          if (h) { h(d); return; }
          if (typeof prev === 'function') { return prev(d); }
        };
        f.__aidDispatch = true;
        window.liveRecv = f;
      } catch (e) { /* none */ }
    }
    function formOf(el) {
      try {
        if (el && el.tagName === 'FORM' && el.id !== 'liveform') { return el; }
        if (el && el.form) { return el.form; }
        var n = el && el.closest ? el.closest('button, input') : null;
        if (n && n.form) { return n.form; }
      } catch (e) { /* none */ }
      return document.getElementById('form');
    }
    window.AIDStream = function (o) {
      var SEND_MS = o.sendMs || 1000, RESEND_MS = o.resendMs || 2500, MAX_TRIES = 10,
          CAP = o.cap || 400, BEACON_MAX = o.beaconMax || 60000;
      var buf = [], unacked = {}, order = [], seq = 0, nEv = 0, over = 0;
      handlers[o.type] = function (d) {
        try {
          if (d.ack !== undefined && d.ack !== null) {
            var s = parseInt(d.ack, 10);
            if (unacked[s]) { delete unacked[s]; }
            order = order.filter(function (x) { return !!unacked[x]; });
          }
          if (typeof o.onReply === 'function') { o.onReply(d); }
        } catch (e) { /* none */ }
      };
      function cut() {
        if (typeof o.beforeCut === 'function') {
          try { o.beforeCut(); } catch (e) { /* none */ }
        }
        if (!buf.length) { return; }
        seq += 1;
        unacked[seq] = { ev: buf, tries: 0, last: 0 };
        order.push(seq);
        buf = [];
      }
      function flush() {
        try {
          hookRecv();
          cut();
          if (typeof window.liveSend !== 'function') { return; }
          var t = Date.now();
          for (var i = 0; i < order.length; i++) {
            var s = order[i], u = unacked[s];
            if (!u || u.tries >= MAX_TRIES) { continue; }
            if (u.last && t - u.last < RESEND_MS) { continue; }
            try {
              window.liveSend({ type: o.type, pi: o.pi, load: o.load, pg: o.pg, seq: s, ev: u.ev });
              u.tries += 1; u.last = t;
            } catch (er) { /* socket not open yet: the next tick resends */ }
          }
        } catch (e) { /* never break the page */ }
      }
      function push(e, urgent) {
        try {
          if (nEv >= CAP) { over += 1; return false; }
          nEv += 1;
          buf.push(e);
          if (urgent) { flush(); }
          return true;
        } catch (er) { return false; }
      }
      function pending() {
        cut();
        var b = [];
        for (var i = 0; i < order.length; i++) {
          var u = unacked[order[i]];
          if (u) { b.push([order[i], u.ev]); }
        }
        return b;
      }
      function beacon() {
        try {
          if (!navigator.sendBeacon || typeof Blob !== 'function') { return; }
          var m = String(location.pathname).match(/\/p\/([^/]+)\//);
          if (!m) { return; }
          var b = pending();
          if (!b.length) { return; }
          var raw = JSON.stringify({ pc: m[1], load: o.load, pi: o.pi, pg: o.pg, b: b });
          if (raw.length > BEACON_MAX) { return; }      // live / form stand
          navigator.sendBeacon(o.beaconPath, new Blob([raw], { type: 'text/plain' }));
        } catch (e) { /* never break the page */ }
      }
      function writeForm(form) {
        // the pending batches into the hidden input of the form being
        // submitted (created here); no form: the beacon
        try {
          form = formOf(form);
          if (!form || form.id === 'liveform') { beacon(); return; }
          var raw = JSON.stringify({ load: o.load, pi: o.pi, pg: o.pg, b: pending() });
          var inputs = form.querySelectorAll('input[name="' + o.finalName + '"]');
          if (!inputs.length) {
            var inp = document.createElement('input');
            inp.type = 'hidden'; inp.name = o.finalName;
            form.appendChild(inp);
            inputs = [inp];
          }
          for (var i = 0; i < inputs.length; i++) { inputs[i].value = raw; }
        } catch (e) { /* never block a submit */ }
      }
      setInterval(function () { if (buf.length || order.length) { flush(); } }, SEND_MS);
      return { push: push, pushRaw: function (e) { buf.push(e); }, cut: cut, flush: flush,
               pending: pending, writeForm: writeForm, beacon: beacon, hookRecv: hookRecv,
               count: function () { return nEv; }, over: function () { return over; } };
    };
    window.AIDStream.hookRecv = hookRecv;
    window.AIDStream.formOf = formOf;
  } catch (e) { /* never break the page */ }
})();
(function () {
  'use strict';
  try {
    var C = (window.js_vars && window.js_vars.SCREENREC) || null;
    if (!C || window.__screenrec) { return; }
    var PERF = (window.performance && performance.now) ? performance : null;
    var P0 = PERF ? PERF.now() : 0;
    var T0 = Date.now();
    function now() { return Math.round(PERF ? PERF.now() - P0 : Date.now() - T0); }

    var PI = (typeof C.pi === 'number') ? C.pi : null;
    var LOAD = String(C.load || T0);
    var PG = String(C.pg || '');
    var THR = parseInt(C.thr, 10) || 4000;
    var CAP = parseInt(C.cap, 10) || 400;
    var TRIG = C.trig || {};
    var TAB = TRIG.tab || {};
    var AIM = TRIG.ai_marker || {};
    var CLICK_GUARD_MS = 300, SEND_MS = 1000, RESEND_MS = 2500, MAX_TRIES = 10,
        WIN_POLL_MS = 500, MARKER_POLL_MS = 500, CAP_INJ = 40, BEACON_MAX = 60000;

    // ---- the event stream (the shared transport, AIDStream above) -----------
    var exited = false;
    var STREAM = window.AIDStream({ type: 'screenrec', finalName: 'screenrec_final',
                                    beaconPath: '/screenrec_beacon', cap: CAP, load: LOAD,
                                    pi: PI, pg: PG, sendMs: SEND_MS, resendMs: RESEND_MS,
                                    beaconMax: BEACON_MAX, onReply: onReply });
    function push(e, urgent) { STREAM.push(e, urgent); }
    function flush() { STREAM.flush(); }
    function pending() { return STREAM.pending(); }
    function beacon() { STREAM.beacon(); }
    function finalEvents(via) {
      if (exited) { return; }
      exited = true;
      cancelTimers();
      hideOverlay();
      if (STREAM.over()) { STREAM.pushRaw([now(), 'Z', STREAM.over()]); }
      STREAM.pushRaw([now(), 'X', via]);
    }

    // ---- replies (trigger actions; the ack is the transport's) --------------
    function onReply(d) {
      try {
        var acts = d.acts || [];
        for (var i = 0; i < acts.length; i++) { onAct(acts[i]); }
      } catch (e) { /* none */ }
    }
    function onAct(a) {
      if (!a) { return; }
      if (a.trig === 'tab' && a.action === 'disqualified') {
        try { window.sessionStorage.removeItem('tabMonitorAgreed'); } catch (e) { /* none */ }
        leaving = true;
        cancelTimers();
        window.location.reload();          // is_displayed chain now lands on the ending
        return;
      }
      if (a.trig === 'ai_marker') { markerReply(a); }
    }

    // ---- L: the load ---------------------------------------------------------
    function winState() {
      var sc = window.screen || {};
      return { iw: window.innerWidth, ih: window.innerHeight, ow: window.outerWidth,
               oh: window.outerHeight, sx: window.screenX, sy: window.screenY,
               sw: sc.width, sh: sc.height, al: sc.availLeft, at: sc.availTop,
               dpr: window.devicePixelRatio };
    }
    var hov = null;
    try { hov = document.querySelectorAll(':hover').length > 0; } catch (e) { /* none */ }
    (function () {
      var w = winState();
      w.vis = !document.hidden;
      try { w.foc = document.hasFocus(); } catch (e) { w.foc = null; }
      w.hov = hov;
      w.t0 = T0;
      push([0, 'L', w]);
    })();

    // ---- focus: B / F / H / V and the threshold departures (D) -------------
    var clickedInside = false, lastDown = -1e9, leaving = false;
    var blurTimer = null, hiddenTimer = null, overlayTimer = null;
    var blurStart = null, hiddenStart = null;
    var modalOpen = false;
    function uid() { return Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10); }
    function readCount() {
      try { return parseInt(window.sessionStorage.getItem('focusLossCount') || '0', 10) || 0; }
      catch (e) { return 0; }
    }
    function departure(kind, start) {
      try {
        if (leaving || exited) { return; }
        var n = readCount();
        var counted = kind === 'h' && !!TAB.mon && !modalOpen;
        if (counted) {
          n += 1;
          try { window.sessionStorage.setItem('focusLossCount', String(n)); } catch (e) { /* none */ }
        }
        var ev = [now(), 'D', uid(), now() - start, kind, n];
        if (kind === 'h' && modalOpen) { ev.push('m'); }
        push(ev, true);
        if (kind === 'h') {
          hideOverlay();
          if (counted && TAB.ui) { warnModal(n); }
        }
      } catch (e) { /* none */ }
    }
    function cancelBlur() { if (blurTimer) { clearTimeout(blurTimer); blurTimer = null; } blurStart = null; }
    function cancelHidden() {
      if (hiddenTimer) { clearTimeout(hiddenTimer); hiddenTimer = null; }
      if (overlayTimer) { clearTimeout(overlayTimer); overlayTimer = null; }
      hiddenStart = null;
      hideOverlay();
    }
    function cancelTimers() { cancelBlur(); cancelHidden(); }
    document.addEventListener('mousedown', function () { clickedInside = true; lastDown = now(); }, true);
    document.addEventListener('mouseup', function () {
      setTimeout(function () { clickedInside = false; }, CLICK_GUARD_MS);
    }, true);
    window.addEventListener('blur', function () {
      try {
        var t = now();
        var guard = clickedInside || (t - lastDown) < CLICK_GUARD_MS;
        push(guard ? [t, 'B', 'g'] : [t, 'B']);
        if (guard || leaving || exited || document.hidden || blurTimer) { return; }
        blurStart = t;
        blurTimer = setTimeout(function () { blurTimer = null; departure('b', blurStart); }, THR);
      } catch (e) { /* none */ }
    });
    window.addEventListener('focus', function () {
      try { push([now(), 'F']); cancelBlur(); } catch (e) { /* none */ }
    });
    document.addEventListener('visibilitychange', function () {
      try {
        var t = now();
        if (document.hidden) {
          push([t, 'H']);
          cancelBlur();                                  // now a tab departure
          if (!(leaving || exited || hiddenTimer)) {
            hiddenStart = t;
            if (TAB.ui && !modalOpen) {
              overlayTimer = setTimeout(function () { overlayTimer = null; showOverlay(); },
                                        parseInt(TAB.od, 10) || 400);
            }
            hiddenTimer = setTimeout(function () { hiddenTimer = null; departure('h', hiddenStart); }, THR);
          }
          flush();
          beacon();
        } else {
          var vf = null;
          try { vf = document.hasFocus() ? 1 : 0; } catch (e2) { /* none */ }
          push(vf === null ? [t, 'V'] : [t, 'V', vf]);
          cancelHidden();
        }
      } catch (e) { /* none */ }
    });

    // ---- the tab trigger's UI: overlay + warning modal (moved verbatim from
    // tab_monitor.js; styling in _static/global/css/tabmonitor.css) -----------
    var overlay = null, modal = null, countdownEl = null, modalText = null,
        overlayVisible = false, countdownInterval = null;
    function buildTabUi() {
      if (!TAB.ui || document.getElementById('tabmon-overlay') || !document.body) { return; }
      var thresholdSec = Math.ceil(THR / 1000);
      overlay = document.createElement('div');
      overlay.id = 'tabmon-overlay';
      overlay.className = 'tabmon-overlay';
      overlay.innerHTML = ''
        + '<div class="tabmon-overlay__box">'
        +   '<p class="tabmon-overlay__title">Return to the study</p>'
        +   '<p class="tabmon-overlay__msg">The study page is no longer active.<br>'
        +     'Return within <strong>' + thresholdSec + '&nbsp;seconds</strong> to avoid a recorded violation.</p>'
        +   '<div id="tabmon-countdown" class="tabmon-countdown">' + thresholdSec + '</div>'
        + '</div>';
      document.body.appendChild(overlay);
      modal = document.createElement('div');
      modal.id = 'tabmon-modal';
      modal.className = 'tabmon-modal';
      modal.innerHTML = ''
        + '<div class="tabmon-modal__box">'
        +   '<p id="tabmon-modal-text" class="tabmon-modal__text"></p>'
        +   '<button type="button" id="tabmon-modal-btn" class="tabmon-modal__btn">'
        +     'Understood — continue</button>'
        + '</div>';
      document.body.appendChild(modal);
      countdownEl = document.getElementById('tabmon-countdown');
      modalText = document.getElementById('tabmon-modal-text');
      document.getElementById('tabmon-modal-btn').addEventListener('click', function () {
        modal.classList.remove('is-visible');
        modalOpen = false;
        window._tabmonModalOpen = false;
      });
      overlay.addEventListener('click', function () { cancelHidden(); });
    }
    function showOverlay() {
      if (!overlay || overlayVisible || leaving || exited) { return; }
      overlayVisible = true;
      overlay.classList.add('is-visible');
      var remaining = Math.ceil((THR - (parseInt(TAB.od, 10) || 400)) / 1000);
      countdownEl.textContent = remaining;
      countdownInterval = setInterval(function () {
        remaining -= 1;
        countdownEl.textContent = Math.max(remaining, 0);
        if (remaining <= 0) { clearInterval(countdownInterval); countdownInterval = null; }
      }, 1000);
    }
    function hideOverlay() {
      if (!overlay || !overlayVisible) { return; }
      overlayVisible = false;
      overlay.classList.remove('is-visible');
      if (countdownInterval) { clearInterval(countdownInterval); countdownInterval = null; }
    }
    function warnModal(n) {
      if (!modal) { return; }
      var max = parseInt(TAB.max, 10) || 2;
      var text;
      if (TAB.level === 'remove') {
        if (n >= max) { return; }                  // the server removes; the page reloads
        text = 'Warning ' + n + ' of ' + max + ': we recorded that the study tab was inactive. '
             + 'One more such event will end your participation and you may no longer be '
             + 'eligible for payment or bonus compensation.';
      } else {
        // 'warn' never removes (Julian, 7 Dec): no threat that would be a lie
        text = 'We recorded that the study tab was inactive. Please keep the study tab '
             + 'open and in front until you finish.';
      }
      modalOpen = true;
      window._tabmonModalOpen = true;
      modalText.textContent = text;
      modal.classList.add('is-visible');
    }

    // ---- pointer: O / I with the exit edge (page watch v4 rules) -----------
    // onSince / lastOff / oe are read by the input tracer (window.__screenrec.ptr):
    // the presence context of a click (page watch's in / ea / ob), origin enters
    var onPage = false, phantom = !!hov, onSince = null, lastOff = null, oe = 0;
    function ptrState() { return { on: onPage, since: onSince, off: lastOff, oe: oe, ph: phantom }; }
    function atOrigin(ev) { return ev && ev.clientX === 0 && ev.clientY === 0; }
    function outsideViewport(ev) {
      try {
        var x = ev.clientX, y = ev.clientY, w = window.innerWidth || 0, h = window.innerHeight || 0;
        if (typeof x !== 'number' || typeof y !== 'number') { return false; }
        return x <= 0 || y <= 0 || (w && x >= w - 1) || (h && y >= h - 1);
      } catch (e) { return false; }
    }
    function edgeOf(ev) {
      var x = ev.clientX, y = ev.clientY, w = window.innerWidth || 0, h = window.innerHeight || 0;
      var d = { t: y, l: x, r: w - x, b: h - y }, best = 't';
      for (var k in d) { if (d[k] < d[best]) { best = k; } }
      return best;
    }
    function realLeave(ev) {
      try {
        phantom = false;
        if (!onPage || !outsideViewport(ev)) { return; }
        onPage = false;
        lastOff = now(); onSince = null;
        push([lastOff, 'O', edgeOf(ev), Math.round(ev.clientX), Math.round(ev.clientY)]);
      } catch (e) { /* none */ }
    }
    function realEnter(ev) {
      try {
        if (onPage) { return; }
        if (atOrigin(ev)) { if (!phantom) { oe += 1; } phantom = true; return; }   // headless (0,0): no pointer
        onPage = true;
        onSince = now();
        push([onSince, 'I']);
      } catch (e) { /* none */ }
    }
    var root = document.documentElement;
    root.addEventListener('mouseenter', function (ev) { if (ev.target === root) { realEnter(ev); } }, true);
    root.addEventListener('mouseleave', function (ev) { if (ev.target === root) { realLeave(ev); } }, true);
    root.addEventListener('pointerleave', function (ev) {
      if (ev.target === root && (!ev.pointerType || ev.pointerType === 'mouse')) { realLeave(ev); }
    }, true);
    document.addEventListener('mouseover', function (ev) { if (!ev.relatedTarget) { realEnter(ev); } }, true);
    document.addEventListener('mouseout', function (ev) {
      if (!ev.relatedTarget && !ev.toElement) { realLeave(ev); }
    }, true);
    document.addEventListener('mousemove', function (ev) {
      // the pointer was already over the page at load: its first real move
      // opens the on-page interval (I with 'm': opened by a move, it never
      // came in through an edge)
      if (!onPage && phantom && !atOrigin(ev)) {
        phantom = false; onPage = true; onSince = now();
        push([onSince, 'I', 'm']);
      }
    }, true);

    // ---- viewport: R / S -----------------------------------------------------
    var lastWin = winState();
    function checkWin() {
      try {
        var w = winState(), k, changed = false;
        for (k in w) { if (w[k] !== lastWin[k]) { changed = true; break; } }
        if (!changed) { return; }
        var screenToo = w.sw !== lastWin.sw || w.sh !== lastWin.sh || w.al !== lastWin.al
                        || w.at !== lastWin.at || w.dpr !== lastWin.dpr;
        var ev = [now(), screenToo ? 'S' : 'R', w.iw, w.ih, w.ow, w.oh, w.sx, w.sy];
        if (screenToo) { ev.push(w.sw, w.sh, w.al, w.at, w.dpr); }
        push(ev);
        lastWin = w;
      } catch (e) { /* none */ }
    }
    window.addEventListener('resize', checkWin);
    setInterval(checkWin, WIN_POLL_MS);

    // ---- ai: the agent markers (moved from agentwatch.js) --------------------
    // Only these specific markers (aidetection/agentmarker.py has the evidence):
    //   codex_overlay  #codex-agent-overlay-root             ChatGPT agent / Work mode
    //   codex_favicon  link[data-codex-favicon-badge]        ChatGPT agent / Work mode
    //   codex_sidebar  #codex-browser-sidebar-comments-root  ChatGPT app browser
    //   claude_icon    link[rel~=icon] with an SVG data-URI href without "codex"
    function detect() {
      var out = [];
      try {
        if (document.getElementById('codex-agent-overlay-root')) { out.push('codex_overlay'); }
        if (document.querySelector('link[data-codex-favicon-badge]')) { out.push('codex_favicon'); }
        if (document.getElementById('codex-browser-sidebar-comments-root')) { out.push('codex_sidebar'); }
        var links = document.querySelectorAll('link[rel]');
        for (var i = 0; i < links.length; i++) {
          var l = links[i];
          var rel = (' ' + String(l.getAttribute('rel') || '').toLowerCase() + ' ');
          if (rel.indexOf(' icon ') < 0) { continue; }
          var href = String(l.getAttribute('href') || '');
          if (/^data:image\/svg/i.test(href) && !/codex/i.test(href) &&
              !l.hasAttribute('data-codex-favicon-badge')) {
            out.push('claude_icon');
            break;
          }
        }
      } catch (e) { /* never break the page */ }
      return out;
    }
    var AI_UI = !!AIM.ui;
    var AI_LEVEL = String(AIM.level || 'record');
    var AI_MAX = parseInt(AIM.max, 10); if (isNaN(AI_MAX)) { AI_MAX = 2; }
    var AI_COUNT = parseInt(AIM.count, 10); if (isNaN(AI_COUNT)) { AI_COUNT = 0; }
    var AI_OPEN = !!AIM.open;
    var OV_ID = 'blockov-agent', CLEAR_MS = 2000, RELOAD_AFTER_MS = 60000, FINE_MAX = 60;
    var FLAG_KEY = 'agentwatch_reload';
    function readFlag() {
      try { return JSON.parse(window.sessionStorage.getItem(FLAG_KEY) || 'null'); } catch (e) { return null; }
    }
    function writeFlag(f) { try { window.sessionStorage.setItem(FLAG_KEY, JSON.stringify(f)); } catch (e) { /* none */ } }
    function clearFlag() { try { window.sessionStorage.removeItem(FLAG_KEY); } catch (e) { /* none */ } }
    function aid() { return 'am-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 9); }
    var st = { on: false, eid: null, since: 0, absent: 0, markers: '', shown: false, btn: false };
    var stuck = false, prevFound = {}, fineN = 0;
    var flag = readFlag();
    if (flag && flag.idx !== PI) { clearFlag(); flag = null; }
    function isLast() {
      // this showing is warning MAX-1: the next one removes ('remove' only;
      // 'warn' never removes, so it never says so)
      return AI_LEVEL === 'remove' && AI_MAX > 1 && AI_COUNT === AI_MAX - 1;
    }
    function showMarkerOverlay(withButton) {
      if (!AI_UI || !window.BlockOv) { return; }
      var o = { variant: 'neutral', id: OV_ID, title: String(AIM.title || ''),
                text: String(AIM.text || ''), lockScroll: false };
      if (isLast()) { o.text2 = String(AIM.text_last || ''); }
      if (withButton) {
        o.action = { label: String(AIM.reload_label || 'Reload page'), onClick: function () {
          writeFlag({ idx: PI, eid: st.eid, t: Date.now() });
          push([now(), 'MR', st.eid, st.markers, now()], true);
          setTimeout(function () { window.location.reload(); }, 400);
        } };
      }
      window.BlockOv.show(o);
      st.shown = true;
      st.btn = !!withButton;
    }
    function markerReply(a) {
      try {
        if (a.action === 'disqualified' && AI_UI) {
          leaving = true;
          window.location.reload();
          return;
        }
        // the server's count is the truth: correct the "happens again" line
        if (typeof a.count === 'number' && a.event_id === st.eid) {
          var wasLast = isLast();
          AI_COUNT = a.count;
          if (st.shown && isLast() !== wasLast) { showMarkerOverlay(st.btn); }
        }
      } catch (e) { /* none */ }
    }
    function fine(found) {
      try {
        var cur = {}, k, i;
        for (i = 0; i < found.length; i++) { cur[found[i]] = true; }
        for (k in cur) { if (!prevFound[k] && fineN < FINE_MAX) { fineN += 1; push([now(), 'M+', aid() + '-a', k]); } }
        for (k in prevFound) { if (!cur[k] && fineN < FINE_MAX) { fineN += 1; push([now(), 'M-', aid() + '-d', k]); } }
        prevFound = cur;
      } catch (e) { /* none */ }
    }
    function showingStart(found, t) {
      st.on = true; st.since = Date.now(); st.absent = 0; st.btn = false; st.shown = false;
      st.markers = found.join(',');
      if (flag) {
        // still detected after the participant reloaded: let them continue
        st.eid = flag.eid || aid();
        clearFlag(); flag = null;
        stuck = true;
        push([t, 'MK', st.eid, st.markers, t], true);
        return;
      }
      st.eid = aid();
      if (!stuck) {
        if (!AI_OPEN) { AI_COUNT += 1; }
        AI_OPEN = false;
      }
      push([t, 'MS', st.eid, st.markers, t], true);
      if (!stuck) { showMarkerOverlay(false); }
    }
    function showingClear() {
      if (st.shown && window.BlockOv) { window.BlockOv.hide(OV_ID); }
      push([now(), 'MC', st.eid, st.markers, Date.now() - st.since], true);
      st.on = false; st.eid = null; st.shown = false; st.btn = false;
    }
    function markerTick() {
      try {
        var tnow = Date.now();
        var found = detect();
        fine(found);
        if (found.length) {
          st.absent = 0;
          if (!st.on) { showingStart(found, now()); }
          else if (st.shown && !st.btn && tnow - st.since >= RELOAD_AFTER_MS) { showMarkerOverlay(true); }
        } else {
          if (flag && tnow - T0 >= CLEAR_MS) {
            // the reload closed it: the showing that asked for the reload ends
            push([now(), 'MC', flag.eid || aid(), 'unknown', tnow - (flag.t || tnow)], true);
            clearFlag(); flag = null;
          }
          if (st.on) {
            if (!st.absent) { st.absent = tnow; }
            else if (tnow - st.absent >= CLEAR_MS) { showingClear(); }
          }
        }
      } catch (e) { /* never break the page */ }
    }

    // ---- ai: foreign DOM nodes (J; page watch's injection rule) -------------
    var OURS = /^(?:liveform|blockov|agentwatch|screenrec|submit-veil|tabmon|otree|_otree|ai-notice|ai-trap|hp-decoy|ls|quiz|reread|modal|overlay|dotbi|js|speakup|popover|popup|warn|tooltip|help|helpbtn|bet|elicit|experimental|screen-card|container|page-header|debug|lab)(?:$|[-_]|(?=[A-Z]))/;
    var BENIGN_TAGS = { SCRIPT: 1, STYLE: 1, LINK: 1, NOSCRIPT: 1, TEMPLATE: 1, META: 1, BR: 1 };
    var RES_TAGS = { SCRIPT: 1, STYLE: 1, LINK: 1 };
    var seen = (typeof WeakSet === 'function') ? new WeakSet() : null, nInj = 0, loaded = false;
    function ours(el) {
      try {
        var id = el.id || '', cls = (typeof el.className === 'string') ? el.className : '';
        if (OURS.test(id)) { return true; }
        var parts = cls.split(/\s+/);
        for (var i = 0; i < parts.length; i++) { if (parts[i] && OURS.test(parts[i])) { return true; } }
      } catch (e) { /* none */ }
      return false;
    }
    function note(el, how, res) {
      try {
        if (!el || el.nodeType !== 1 || ours(el) || nInj >= CAP_INJ) { return; }
        if (BENIGN_TAGS[el.tagName] && !(res && RES_TAGS[el.tagName])) { return; }
        if (seen) { if (seen.has(el)) { return; } seen.add(el); }
        var r = el.getBoundingClientRect ? el.getBoundingClientRect() : { left: 0, top: 0, width: 0, height: 0 };
        var rec = { tag: String(el.tagName).toLowerCase().slice(0, 40), id: String(el.id || '').slice(0, 60),
                    cls: String((typeof el.className === 'string') ? el.className : '').slice(0, 80),
                    how: how, x: Math.round(r.left), y: Math.round(r.top),
                    w: Math.round(r.width), h: Math.round(r.height) };
        if (el.tagName === 'LINK' || el.tagName === 'SCRIPT') {
          rec.href = String(el.getAttribute('href') || el.getAttribute('src') || '').slice(0, 120);
          rec.rel = String(el.getAttribute('rel') || '').slice(0, 40);
        }
        if (el.parentNode === document.head) { rec.par = 'head'; }
        // iteration 4 (the page watch's injection record, moved here): a text
        // snippet of the foreign node, its shadow root, its attribute names
        rec.txt = String(el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40);
        if (el.shadowRoot) { rec.sh = 1; }
        try {
          var an = [];
          for (var a = 0; a < el.attributes.length && an.length < 8; a++) {
            an.push(String(el.attributes[a].name).slice(0, 20));
          }
          rec.at = an;
        } catch (e2) { /* none */ }
        nInj += 1;
        push([now(), 'J', rec]);
      } catch (e) { /* none */ }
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
          if (k.tagName.indexOf('-') >= 0 || k.shadowRoot || how !== 'scan-load') { note(k, how); }
        }
      } catch (e) { /* none */ }
    }
    var queued = false;
    try {
      new MutationObserver(function (muts) {
        try {
          if (loaded) {
            for (var i = 0; i < muts.length; i++) {
              var add = muts[i].addedNodes || [];
              for (var j = 0; j < add.length; j++) {
                var n = add[j];
                if (!n || n.nodeType !== 1) { continue; }
                var parent = n.parentNode;
                var top = parent === document.body || parent === document.documentElement;
                if (parent === document.head || (top && RES_TAGS[n.tagName])) {
                  if (RES_TAGS[n.tagName]) { note(n, 'added', true); }
                  continue;
                }
                if (top || String(n.tagName).indexOf('-') >= 0) { note(n, 'added'); }
              }
            }
          }
        } catch (e) { /* none */ }
        if (queued) { return; }
        queued = true;
        setTimeout(function () { queued = false; markerTick(); }, 0);
      }).observe(document.documentElement, { childList: true, subtree: true,
                                             attributes: true, attributeFilter: ['href', 'rel', 'id'] });
    } catch (e) { /* the poll still runs */ }
    setInterval(markerTick, MARKER_POLL_MS);
    // iteration 4 (the page watch's rule, moved here): every 2 s a scan of the
    // body-level children, so a foreign node an extension added while the
    // page was still being parsed (which the observer above skips) is noted
    setInterval(function () { if (loaded) { scanBody('scan'); } }, 2000);

    // ---- X: the page exit, the form channel and the beacon ------------------
    function writeFinal(form, via) {
      // via: the page exit ('submit' / 'script'); null = only write what is
      // pending (the submit CLICK: the browser may still refuse the submit on
      // a required field, and the page must keep recording then; the submit
      // event that follows a real submit writes again, with the exit)
      try {
        if (via) { finalEvents(via); }
        STREAM.writeForm(form);
      } catch (e) { /* never block a submit */ }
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
    document.addEventListener('click', function (ev) {
      try {
        var nav = navigating(ev.target);
        if (nav === 'link') { finalEvents('link'); flush(); beacon(); }
        else if (nav === 'submit') { writeFinal(ev.target, null); }
      } catch (e) { /* none */ }
    }, true);
    document.addEventListener('submit', function (ev) { writeFinal(ev.target, 'submit'); flush(); }, true);
    window.addEventListener('pagehide', function () { finalEvents('pagehide'); flush(); beacon(); });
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
      FP.__traceHooks.push(function () { writeFinal(this, 'script'); flush(); });
    } catch (e) { /* non-fatal */ }

    // ---- start ---------------------------------------------------------------
    function onReady() {
      try {
        loaded = true;
        if (TAB.ui) { buildTabUi(); }
        scanBody('scan-load');
        STREAM.hookRecv();
        markerTick();
      } catch (e) { /* none */ }
    }
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', onReady);
    } else {
      onReady();
    }
    window.addEventListener('load', STREAM.hookRecv);
    window.__screenrec = { load: LOAD, pi: PI, detect: detect, state: st,
                           marker: AI_LEVEL, markerUi: AI_UI, tabUi: !!TAB.ui, tabLevel: String(TAB.level || ''),
                           pending: function () { return pending(); },
                           count: function () { return STREAM.count(); },
                           p0: P0, ptr: ptrState };
  } catch (e) { /* never let the recorder break the page */ }
})();
