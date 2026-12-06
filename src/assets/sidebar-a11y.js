/* The docked input panel is not modal, but Bootstrap's Offcanvas JS re-applies
 * role="dialog" and aria-modal="true" during its open sequence - after the
 * class change that would otherwise trigger a fix. A single mutation reaction
 * loses that race, so this re-checks on a short timer as well as on mutation.
 */
(function () {
  function fix(panel) {
    if (!panel) return;
    if (panel.getAttribute('role') !== 'region') {
      panel.setAttribute('role', 'region');
    }
    if (panel.getAttribute('aria-modal') !== 'false') {
      panel.setAttribute('aria-modal', 'false');
    }
    if (!panel.getAttribute('aria-label') && !panel.getAttribute('aria-labelledby')) {
      panel.setAttribute('aria-label', 'Input parameters');
    }
  }

  function scan() {
    fix(document.getElementById('input_sidebar'));
  }

  var observer = new MutationObserver(scan);

  function start() {
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['role', 'aria-modal', 'class'],
    });
    scan();
    // Bootstrap settles the attributes a few frames after the open class lands.
    var ticks = 0;
    var timer = setInterval(function () {
      scan();
      if (++ticks > 60) clearInterval(timer);
    }, 200);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
