/* Navigation enhancement only. Existing forms and timers remain authoritative. */
(() => {
  'use strict';
  const toggle = document.getElementById('sw-nav-toggle');
  const dialog = document.getElementById('sw-command-dialog');
  const opener = document.getElementById('sw-command-open');
  const query = document.getElementById('sw-command-query');
  const results = document.getElementById('sw-command-results');
  const status = document.getElementById('sw-command-status');
  if (!toggle || !dialog || !opener || !query || !results || !status) return;
  const links = [...document.querySelectorAll('.sw-desktop-nav .sw-nav a')];
  const key = 'studywise-sidebar-compact-v3';
  let compact = false;
  try { compact = localStorage.getItem(key) === 'true'; } catch (_) {}
  function updateSidebar() {
    document.body.classList.toggle('sw-nav-compact', compact);
    toggle.setAttribute('aria-expanded', String(!compact));
    links.forEach(link => { link.title = link.textContent.trim(); });
  }
  updateSidebar();
  toggle.addEventListener('click', () => {
    compact = !compact; updateSidebar();
    try { localStorage.setItem(key, String(compact)); } catch (_) {}
  });
  let previousFocus;
  function filter() {
    const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const matches = links.filter(link => words.every(word => link.textContent.toLowerCase().includes(word)));
    results.replaceChildren(...matches.map(link => {
      const copy = link.cloneNode(true);
      copy.removeAttribute('aria-current');
      copy.removeAttribute('title');
      return copy;
    }));
    status.textContent = matches.length ? `${matches.length} destinations` : 'No matching workspace pages.';
  }
  function open() {
    if (dialog.open || document.body.classList.contains('sw-focus-active')) return;
    previousFocus = document.activeElement;
    query.value = ''; filter(); dialog.showModal(); query.focus();
  }
  opener.addEventListener('click', open);
  document.getElementById('sw-command-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { if (previousFocus instanceof HTMLElement) previousFocus.focus(); });
  dialog.addEventListener('keydown', event => { if (event.key === 'Escape') { event.preventDefault(); dialog.close(); } });
  query.addEventListener('input', filter);
  query.addEventListener('keydown', event => {
    if (event.key === 'Enter') { event.preventDefault(); results.querySelector('a')?.click(); }
    if (event.key === 'ArrowDown') { event.preventDefault(); results.querySelector('a')?.focus(); }
  });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && !document.body.classList.contains('sw-focus-active')) { event.preventDefault(); open(); }
  });
})();
