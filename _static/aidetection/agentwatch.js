/* AI-PANEL MARKERS, browser half (ported from the Experts study 2026-12-06;
   server: aidetection/agentmarker.py, README aidetection/README.md).

   Loaded from aidetection/html/assets.html when the session config
   ai_agent_marker is not 'off'. It RUNS only where the server put
   js_vars.AGENT_MARKER (agentmarker.js_vars, spread into the monitored pages'
   js_vars by core/common.monitor_js_vars*; on the `before` pages, while
   ai_agent_marker_pre_agreement is on, agentmarker.js_vars_before through
   aidetection/hooks.page_context, always mode 'record'): mode ('record' | 'warn' |
   'exclude'; the outro always gets 'record'), max, count, open (a counted
   showing is still open on this page index: a reload, not a new showing),
   page_index, and the overlay texts (one copy, on the server).

   DETECTS only these specific agent markers (never the bare unnamed div,
   never the side-panel width, clicks or timing):
     codex_overlay  #codex-agent-overlay-root             ChatGPT agent / Work mode
     codex_favicon  link[data-codex-favicon-badge]        ChatGPT agent / Work mode
     codex_sidebar  #codex-browser-sidebar-comments-root  ChatGPT app browser
     claude_icon    link[rel~=icon] with an SVG data-URI href without "codex"
                    (Claude in Chrome)
   A MutationObserver re-checks on every DOM change and a re-check runs every
   500 ms, so markers that DISAPPEAR are seen too.

   REPORTS, never decides: {type:'agent_marker', event_id, marker,
   phase:'shown'|'cleared'|'stuck'|'reload'|'appear'|'disappear', ms, t,
   page_index} over the page's live channel (core/livechannel.py), resent
   until acknowledged. On the server's 'disqualified' reply the page reloads
   and oTree routes to outro.Ended (exit -9).

   WARN / EXCLUDE: a fixed BlockOv overlay (variant 'neutral', lockScroll
   false: the page behind keeps its scrollbar, nothing moves). When the next
   showing would remove the participant a second paragraph says so. Hidden
   once no marker has been seen for 2 s ('cleared'). After 60 s still showing
   it gains a "Reload page" button; if the markers are STILL there after that
   reload, 'stuck' is reported and the participant continues on THIS PAGE
   without the overlay (record-only on this page; the next page warns again).
   RECORD: no overlay. Every step is wrapped: this must never break a page. */
(function () {
  'use strict';
  try {
    var C = (window.js_vars && window.js_vars.AGENT_MARKER) || null;
    if (!C || window.__agentwatch) { return; }
    var MODE = String(C.mode || 'off');
    if (MODE === 'off') { return; }
    var WARN = (MODE === 'warn' || MODE === 'exclude');
    var IDX = parseInt(C.page_index, 10);
    if (isNaN(IDX)) { IDX = null; }

    var TITLE = String(C.title || '');
    var TEXT = String(C.text || '');
    var TEXT_LAST = String(C.text_last || '');
    var RELOAD = String(C.reload_label || 'Reload page');
    var MAX = parseInt(C.max, 10);
    var COUNT = parseInt(C.count, 10);
    var OPEN = !!C.open;
    if (isNaN(MAX)) { MAX = 2; }
    if (isNaN(COUNT)) { COUNT = 0; }
    var OV_ID = 'blockov-agent';
    var CLEAR_MS = 2000, RELOAD_AFTER_MS = 60000, POLL_MS = 500, RESEND_MS = 2500, MAX_TRIES = 10;
    var FLAG_KEY = 'agentwatch_reload';
    var T0 = Date.now();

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

    // ---- the reload flag ("Reload page" pressed on this page index) -------
    function readFlag() {
      try { return JSON.parse(window.sessionStorage.getItem(FLAG_KEY) || 'null'); } catch (e) { return null; }
    }
    function writeFlag(f) { try { window.sessionStorage.setItem(FLAG_KEY, JSON.stringify(f)); } catch (e) { /* none */ } }
    function clearFlag() { try { window.sessionStorage.removeItem(FLAG_KEY); } catch (e) { /* none */ } }

    // ---- transport ---------------------------------------------------------
    var pending = [];
    function hookRecv() {
      try {
        var cur = window.liveRecv;
        if (cur && cur.__agentwatch) { return; }
        var prev = cur;
        var f = function (d) {
          if (d && d.type === 'agent_marker') { onReply(d); return; }
          if (typeof prev === 'function') { return prev(d); }
        };
        f.__agentwatch = true;
        window.liveRecv = f;
      } catch (e) { /* none */ }
    }
    function flush() {
      hookRecv();
      if (typeof window.liveSend !== 'function') { return; }
      var now = Date.now();
      pending = pending.filter(function (p) { return p.tries < MAX_TRIES; });
      for (var i = 0; i < pending.length; i++) {
        var p = pending[i];
        if (p.last && now - p.last < RESEND_MS) { continue; }
        try { window.liveSend(p.m); p.tries += 1; p.last = now; } catch (e) { /* socket not open yet */ }
      }
    }
    function send(phase, eid, marker, ms) {
      pending.push({ m: { type: 'agent_marker', event_id: eid, phase: phase, marker: marker,
                          ms: Math.max(0, Math.round(ms)), t: Date.now(), page_index: IDX }, tries: 0, last: 0 });
      flush();
    }
    // per-marker appear / disappear (capped per page so a flapping node
    // cannot flood the channel)
    var prevFound = {}, fineN = 0, FINE_MAX = 60;
    function fine(found, now) {
      try {
        var cur = {};
        for (var i = 0; i < found.length; i++) { cur[found[i]] = true; }
        var k;
        for (k in cur) { if (!prevFound[k] && fineN < FINE_MAX) { fineN += 1; send('appear', uid() + '-a', k, now - T0); } }
        for (k in prevFound) { if (!cur[k] && fineN < FINE_MAX) { fineN += 1; send('disappear', uid() + '-d', k, now - T0); } }
        prevFound = cur;
      } catch (e) { /* none */ }
    }
    function onReply(d) {
      try {
        pending = pending.filter(function (p) {
          return !(p.m.event_id === d.event_id && (!d.phase || p.m.phase === d.phase));
        });
        if (d.action === 'disqualified' && WARN) {
          window.location.reload();
          return;
        }
        // the server's count is the truth: correct the "happens again" line
        if (typeof d.count === 'number' && d.phase === 'shown' && d.event_id === st.eid) {
          var wasLast = isLast();
          COUNT = d.count;
          if (st.shown && isLast() !== wasLast) { showOverlay(st.btn); }
        }
      } catch (e) { /* none */ }
    }

    // ---- state -------------------------------------------------------------
    var st = { on: false, eid: null, since: 0, absent: 0, markers: '', shown: false, btn: false };
    var stuck = false;
    var flag = readFlag();
    if (flag && flag.idx !== IDX) { clearFlag(); flag = null; }

    function uid() {
      return 'am-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 9);
    }
    function isLast() {
      // this showing is warning MAX-1: the next one excludes (warn mode only)
      return MODE === 'warn' && MAX > 1 && COUNT === MAX - 1;
    }
    function showOverlay(withButton) {
      if (!window.BlockOv) { return; }
      var o = { variant: 'neutral', id: OV_ID, title: TITLE, text: TEXT, lockScroll: false };
      if (isLast()) { o.text2 = TEXT_LAST; }
      if (withButton) {
        o.action = { label: RELOAD, onClick: function () {
          writeFlag({ idx: IDX, eid: st.eid, t: Date.now() });
          send('reload', st.eid, st.markers, Date.now() - T0);
          setTimeout(function () { window.location.reload(); }, 400);
        } };
      }
      window.BlockOv.show(o);
      st.shown = true;
      st.btn = !!withButton;
    }
    function start(found, now) {
      st.on = true; st.since = now; st.absent = 0; st.btn = false; st.shown = false;
      st.markers = found.join(',');
      if (flag) {
        // still detected after the participant reloaded: let them continue
        st.eid = flag.eid || uid();
        clearFlag(); flag = null;
        stuck = true;
        send('stuck', st.eid, st.markers, now - T0);
        return;
      }
      st.eid = uid();
      // a new showing counts one more warning, unless it continues the one
      // still open on this page (a reload); the server's reply corrects COUNT
      if (!stuck) {
        if (!OPEN) { COUNT += 1; }
        OPEN = false;
      }
      send('shown', st.eid, st.markers, now - T0);
      if (WARN && !stuck) { showOverlay(false); }
    }
    function clear(now) {
      if (st.shown && window.BlockOv) { window.BlockOv.hide(OV_ID); }
      send('cleared', st.eid, st.markers, now - st.since);
      st.on = false; st.eid = null; st.shown = false; st.btn = false;
    }
    function tick() {
      try {
        var now = Date.now();
        var found = detect();
        fine(found, now);
        if (found.length) {
          st.absent = 0;
          if (!st.on) { start(found, now); }
          else if (st.shown && !st.btn && now - st.since >= RELOAD_AFTER_MS) { showOverlay(true); }
        } else {
          if (flag && now - T0 >= CLEAR_MS) {
            // the reload closed it: the showing that asked for the reload ends
            send('cleared', flag.eid || uid(), 'unknown', now - (flag.t || now));
            clearFlag(); flag = null;
          }
          if (st.on) {
            if (!st.absent) { st.absent = now; }
            else if (now - st.absent >= CLEAR_MS) { clear(now); }
          }
        }
        flush();
      } catch (e) { /* never break the page */ }
    }

    var queued = false;
    try {
      new MutationObserver(function () {
        if (queued) { return; }
        queued = true;
        setTimeout(function () { queued = false; tick(); }, 0);
      }).observe(document.documentElement, { childList: true, subtree: true,
                                             attributes: true, attributeFilter: ['href', 'rel', 'id'] });
    } catch (e) { /* the poll still runs */ }
    setInterval(tick, POLL_MS);
    document.addEventListener('DOMContentLoaded', function () { hookRecv(); tick(); });
    window.addEventListener('load', hookRecv);
    window.__agentwatch = { detect: detect, state: st, mode: MODE };
    tick();
  } catch (e) { /* never break the page */ }
})();
