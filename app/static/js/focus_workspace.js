(() => {
  const toggle = document.getElementById('sw-focus-mode');
  if (!toggle) return;
  const setMode = (enabled) => {
    document.body.classList.toggle('sw-focus-active', enabled);
    toggle.setAttribute('aria-pressed', String(enabled));
    toggle.textContent = enabled ? 'Exit distraction-free mode' : 'Distraction-free mode';
  };
  toggle.hidden = false;
  toggle.addEventListener('click', () => setMode(toggle.getAttribute('aria-pressed') !== 'true'));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && toggle.getAttribute('aria-pressed') === 'true') {
      setMode(false); toggle.focus();
    }
  });
})();
