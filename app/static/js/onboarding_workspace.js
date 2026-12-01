(() => {
  const button = document.getElementById('sw-device-timezone');
  const input = document.getElementById('timezone_name');
  const status = document.getElementById('sw-timezone-status');
  if (!button || !input || !status) return;
  button.addEventListener('click', () => {
    try {
      const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (!zone || zone.length > 64) throw new Error('Unavailable');
      input.value = zone;
      input.dispatchEvent(new Event('input', {bubbles:true}));
      status.textContent = 'Device timezone selected. Confirm it before saving.';
    } catch (_) { status.textContent = 'Device timezone unavailable. Enter your timezone manually.'; }
  });
  button.hidden = false;
})();
