// Dark/light theme toggle, the same as the Diffplane web interface's header button.
// The choice is saved per browser ('diffplane-theme', the key the app uses); with no
// saved choice the page follows the system setting. The <head> sets the theme before
// the page is drawn, so it does not flash.
(function () {
  var root = document.documentElement;
  var btn = document.getElementById('theme-toggle');
  if (!btn) return;
  var icons = {
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'
  };
  function render() {
    var dark = root.dataset.theme === 'dark';
    btn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">' + icons[dark ? 'sun' : 'moon'] + '</svg>' + (dark ? 'Light' : 'Dark');
    btn.setAttribute('aria-pressed', dark ? 'true' : 'false');
    btn.title = dark ? 'Switch to the light theme' : 'Switch to the dark theme';
  }
  btn.addEventListener('click', function () {
    var next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    if (next === 'dark') root.dataset.theme = 'dark'; else delete root.dataset.theme;
    try { localStorage.setItem('diffplane-theme', next); } catch (e) {}
    render();
  });
  btn.hidden = false;
  render();
})();
