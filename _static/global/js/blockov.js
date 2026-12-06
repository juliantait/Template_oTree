/* THE BLOCKING OVERLAY, script half (ported from the Experts study,
   2026-12-03). Builds the SAME DOM as the server partial
   _static/global/html/blockov.html; styles in _static/global/css/blockov.css.
   On the notification ladder (base.css) it is a TIER 3 TAKEOVER: the classes
   `popup popup--takeover` give the frame, `blockov blockov--<variant>` the skin.

     BlockOv.show({variant: 'excluded'|'device'|'neutral', title, text, text2,
                   id, action: {label, onClick}, lockScroll})  -> the element
     BlockOv.hide(id)

   `id` defaults to 'blockov'; a second show() with the same id replaces it.
   `lockScroll: false` keeps the page's scrollbar, so nothing underneath moves
   when the overlay opens. `action` is for an action that does NOT dismiss
   (reload the page, say): a takeover has no close control, and a notice that
   needs one is a tier-2 modal instead.

   NO CALLER IN THE SHIPPED FLOW YET: the device lock (core/devicelock.py) is
   server-rendered and runs no script. This exists so a later client-side
   notice (a warn mode for an AI side panel is the planned one) reuses one
   component instead of inventing its own overlay. The specimen in
   template.html drives it through `data-blockov-show` buttons (below).

   Text is set with textContent (never innerHTML): callers may pass any string.
   Every call is wrapped: an overlay must never break a page. */
(function () {
    'use strict';
    if (window.BlockOv) { return; }
    var B = window.BlockOv = {};
    var VARIANTS = { excluded: 1, device: 1, neutral: 1 };

    B.show = function (o) {
        try {
            o = o || {};
            var id = o.id || 'blockov';
            var variant = VARIANTS[o.variant] ? o.variant : 'neutral';
            var old = document.getElementById(id);
            if (old && old.parentNode) { old.parentNode.removeChild(old); }
            var ov = document.createElement('div');
            ov.id = id;
            ov.className = 'popup popup--takeover blockov blockov--' + variant + ' is-visible';
            ov.setAttribute('role', 'alertdialog');
            ov.setAttribute('aria-modal', 'true');
            ov.setAttribute('aria-labelledby', id + '-title');
            var box = document.createElement('div');
            box.className = 'blockov__box';
            var h = document.createElement('h2');
            h.className = 'blockov__title';
            h.id = id + '-title';
            h.textContent = o.title || '';
            box.appendChild(h);
            [o.text, o.text2].forEach(function (t) {
                if (!t) { return; }
                var p = document.createElement('p');
                p.className = 'blockov__text';
                p.textContent = t;
                box.appendChild(p);
            });
            if (o.action && o.action.label) {
                var row = document.createElement('div');
                row.className = 'blockov__actions';
                var b = document.createElement('button');
                b.type = 'button';
                b.className = 'blockov__btn';
                b.textContent = o.action.label;
                b.addEventListener('click', function () {
                    try { o.action.onClick(); } catch (e) { /* never block */ }
                });
                row.appendChild(b);
                box.appendChild(row);
            }
            ov.appendChild(box);
            document.body.appendChild(ov);
            if (o.lockScroll !== false) {
                document.documentElement.classList.add('blockov-open');
            }
            return ov;
        } catch (e) { return null; }
    };

    B.hide = function (id) {
        try {
            var el = document.getElementById(id || 'blockov');
            if (el && el.parentNode) { el.parentNode.removeChild(el); }
            if (!document.querySelector('.blockov.is-visible')) {
                document.documentElement.classList.remove('blockov-open');
            }
        } catch (e) { /* nothing */ }
    };

    // SPECIMEN WIRING (template.html only): a button carrying
    // data-blockov-show="<variant>" + data-blockov-title / -text opens the
    // overlay with a "Close (demonstration only)" action, so the reference page
    // stays usable. No participant page carries these attributes.
    function wireSpecimens() {
        try {
            var btns = document.querySelectorAll('[data-blockov-show]');
            Array.prototype.forEach.call(btns, function (btn) {
                btn.addEventListener('click', function () {
                    B.show({
                        id: 'blockov-specimen',
                        variant: btn.getAttribute('data-blockov-show'),
                        title: btn.getAttribute('data-blockov-title') || '',
                        text: btn.getAttribute('data-blockov-text') || '',
                        action: { label: 'Close (demonstration only)',
                                  onClick: function () { B.hide('blockov-specimen'); } }
                    });
                });
            });
        } catch (e) { /* never block */ }
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', wireSpecimens);
    } else {
        wireSpecimens();
    }
})();
