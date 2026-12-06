/* Behaviour for the SLIDER ELICITATION component (_static/global/css/slider.css,
   markup in main/game.html and the specimen in
   _static/global/html/template.html).

   ONE implementation, wiring EVERY `.slider-elicit` on the page by the ids/
   classes each widget defines within its own root, so a page may carry more
   than one. It is behaviour only: it records nothing and knows nothing about
   the study — it just manages the readout, the no-starting-value rule, and how
   an untouched slider posts EMPTY.

   PROGRESSIVE ENHANCEMENT, LOAD-BEARING. The server renders a plain, fully
   usable named range with NO `value` attribute. THIS FILE is what turns it into
   a no-starting-value control:
     * on load it adds `.is-unset` (the stylesheet hides the thumb) and shows
       the em-dash readout — so nothing reads as a pre-made answer;
     * on the first move it removes `.is-unset` and shows the live value;
     * on submit, if the slider was never moved, it STRIPS THE NAME so the field
       posts empty (a range with no value attribute otherwise posts the midpoint
       of min..max — a value nobody chose). The name is restored on the next
       tick, so a cancelled or failed submit leaves a working control behind.
   A participant whose scripts never run therefore meets an ordinary range with
   a visible thumb, and the SERVER stores whatever it posts (the field is
   blank=True / field_maybe_none) — never a 500. Never move the locking into the
   template: it must degrade to the plain control.

   TOUCH (ported from the Experts study, 2026-12-04; decision in
   .claude/decisions/task_and_treatments.md). iOS Safari moves a native range
   ONLY by dragging its thumb: a tap on the line does nothing. With the thumb
   hidden until the first answer there is nothing to tap and nothing visible to
   grab, so on an iPhone the slider could not be placed at all (measured on a
   real iPhone in Experts). And Chrome on Android jumps the value to where a
   swipe STARTS, so scrolling the page with a finger that lands on the line
   overwrote the answer (measured here, slider_touch_browser_check.py). So on a
   touch screen this file places the value from the finger itself
   (touchSlider): a TAP sets the value under the finger, a SIDEWAYS drag moves
   it and the page does not scroll, a mostly UP/DOWN swipe scrolls the page and
   sets nothing (decided on the first move, where iOS decides scrolling). While
   a finger is on the line, and briefly after, the browser's own range handling
   is ignored. The touch value goes through the same path as a mouse move
   (touched + showValue), with NO synthetic DOM event: an untrusted 'input' is
   what script-activity detectors look for. Mouse and keyboard are untouched.

   Wrapped end to end: instrumentation and enhancement must never break a page
   (CLAUDE.md). */
(function () {
    // The thumb's width in base.css (input[type="range"]::-webkit-slider-thumb).
    // The native control runs the thumb's CENTRE from half a thumb in at each
    // end; the finger mapping below does the same, so a tap lands where a
    // mouse click on the same spot would.
    var THUMB_PX = 30;
    var TAP_PX = 10;          // a touch that moved less than this is a tap
    var SETTLE_MS = 500;      // native range events ignored this long after a touch

    function touchSlider(input, place) {
        var g = null;         // the gesture: {id, x, y, mode: 'pending'|'drag'|'scroll'}
        var lastEnd = -1e9;
        function valueAt(clientX) {
            var r = input.getBoundingClientRect();
            var min = input.min === '' ? 0 : Number(input.min);
            var max = input.max === '' ? 100 : Number(input.max);
            var step = Number(input.step) || 1;
            var th = Math.min(THUMB_PX, r.width / 2);
            var frac = (clientX - r.left - th / 2) / Math.max(1, r.width - th);
            frac = Math.min(1, Math.max(0, frac));
            return Math.min(max, min + Math.round(frac * (max - min) / step) * step);
        }
        function touchOf(e) {
            var lists = [e.changedTouches, e.touches];
            for (var l = 0; l < lists.length; l++) {
                var L = lists[l];
                if (!L) { continue; }
                for (var i = 0; i < L.length; i++) {
                    if (L[i].identifier === g.id) { return L[i]; }
                }
            }
            return null;
        }
        try {
            input.addEventListener('touchstart', function (e) {
                try {
                    if (input.disabled || !e.touches || e.touches.length !== 1) { g = null; return; }
                    var t = e.touches[0];
                    g = { id: t.identifier, x: t.clientX, y: t.clientY, mode: 'pending' };
                } catch (err) { g = null; }
            }, { passive: true });
            input.addEventListener('touchmove', function (e) {
                try {
                    if (!g || input.disabled) { return; }
                    var t = touchOf(e);
                    if (!t) { return; }
                    if (g.mode === 'pending') {
                        var dx = Math.abs(t.clientX - g.x), dy = Math.abs(t.clientY - g.y);
                        g.mode = dx > dy ? 'drag' : 'scroll';
                    }
                    if (g.mode === 'drag') {
                        if (e.cancelable) { e.preventDefault(); }
                        place(valueAt(t.clientX));
                    }
                } catch (err) { /* never break the page */ }
            }, { passive: false });
            input.addEventListener('touchend', function (e) {
                try {
                    if (!g) { return; }
                    var s = g, t = touchOf(e);
                    g = null;
                    lastEnd = Date.now();
                    if (input.disabled || !t) { return; }
                    var moved = Math.abs(t.clientX - s.x) + Math.abs(t.clientY - s.y);
                    if (s.mode === 'drag' || moved < TAP_PX) {
                        place(valueAt(t.clientX));
                        // no emulated mouse events / click after it: the browser's
                        // own tap handling would move the native control again
                        if (e.cancelable) { e.preventDefault(); }
                    }
                } catch (err) { /* never break the page */ }
            }, { passive: false });
            input.addEventListener('touchcancel', function () { g = null; lastEnd = Date.now(); },
                                   { passive: true });
        } catch (e) { /* the slider keeps its native behaviour */ }
        return { busy: function () { return g !== null || Date.now() - lastEnd < SETTLE_MS; } };
    }

    function initOne(root) {
        try {
            var slider = root.querySelector('input[type="range"]');
            if (!slider) { return; }
            var valueEl = root.querySelector('.slider-value');
            var UNSET = root.getAttribute('data-unset-display') || '—';
            var NAME = slider.getAttribute('name') || '';

            // touched = the participant has moved the slider at least once. Until
            // then there is no chosen value: the thumb is hidden and the readout
            // is the em-dash.
            var touched = false;

            function showUnset() {
                root.classList.add('is-unset');
                if (valueEl) { valueEl.textContent = UNSET; }
                slider.setAttribute('aria-valuetext', 'No value set yet');
            }
            function showValue() {
                root.classList.remove('is-unset');
                if (valueEl) { valueEl.textContent = String(slider.value); }
                slider.setAttribute('aria-valuetext', String(slider.value));
            }

            showUnset();

            // The value the participant chose (null until the first answer).
            // Touch and mouse both land here.
            var chosen = null;
            function place(v) {
                slider.value = v;
                chosen = Number(slider.value);
                touched = true;
                showValue();
            }
            var touch = touchSlider(slider, place);

            slider.addEventListener('input', function () {
                // A finger is on the line (or just left it): the value under
                // the finger decides, not the browser's own range handling.
                if (touch.busy()) {
                    if (chosen !== null) { slider.value = chosen; }
                    else { showUnset(); }
                    return;
                }
                chosen = Number(slider.value);
                touched = true;
                showValue();
            });

            // STRIP THE NAME so an untouched slider posts nothing. The form is
            // serialised AFTER submit listeners run, so removing the name here
            // makes this field carry no value; error-tolerant server code then
            // stores it as empty (field_maybe_none). Restored next tick so a
            // submit that does not navigate leaves the control usable.
            function onSubmit() {
                if (!touched && NAME) {
                    slider.removeAttribute('name');
                    setTimeout(function () { slider.setAttribute('name', NAME); }, 0);
                }
            }
            var form = document.getElementById('form') || document.querySelector('form');
            if (form) { form.addEventListener('submit', onSubmit); }
        } catch (e) { /* never let the enhancement break the page */ }
    }

    function init() {
        try {
            var roots = document.querySelectorAll('.slider-elicit');
            for (var i = 0; i < roots.length; i++) { initOne(roots[i]); }
        } catch (e) { /* never let the enhancement break the page */ }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
    // Exposed in case a page swaps a widget in after load.
    window.initSliderElicit = init;
})();
