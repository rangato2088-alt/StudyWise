'use strict';
document.addEventListener('DOMContentLoaded', () => {
  const select = document.querySelector('[data-wi-task-type]');
  const other = document.querySelector('[data-wi-other]');
  if (!select || !other) return;
  const input = other.querySelector('input');
  function sync() {
    const isOther = select.value === '8';
    other.hidden = !isOther;
    input.disabled = !isOther;
    input.required = isOther;
  }
  select.addEventListener('change', sync);
  sync();
});
