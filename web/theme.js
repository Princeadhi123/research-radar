/* Light or dark: what the reader chose with the button, or else what their computer is set to.
   Loaded before the page is drawn, so it never flashes in the wrong colours. */
(() => {
  const root = document.documentElement, system = matchMedia('(prefers-color-scheme: dark)');
  let own = null;
  try { own = localStorage.getItem('theme'); } catch { /* storage is blocked: the choice then lasts until the page is closed */ }
  const show = () => {
    const dark = own ? own === 'dark' : system.matches;
    root.dataset.theme = dark ? 'dark' : 'light';
    for (const b of document.querySelectorAll('[data-switch]')) { b.hidden = false; b.querySelector('span').textContent = dark ? 'Light mode' : 'Dark mode'; }
  };
  show();
  document.addEventListener('DOMContentLoaded', show);
  system.addEventListener('change', show);
  document.addEventListener('click', e => {
    if (!e.target.closest('[data-switch]')) return;
    own = root.dataset.theme === 'dark' ? 'light' : 'dark';
    try { localStorage.setItem('theme', own); } catch { /* as above */ }
    show();
  });
})();
