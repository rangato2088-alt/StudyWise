'use strict';
document.addEventListener('DOMContentLoaded', () => {
  // Native modal keeps keyboard focus inside and makes the background inert.
  const savedDialog = document.getElementById('wi-saved');
  const savedOpen = document.querySelector('[data-wi-saved-open]');
  const savedFallback = document.getElementById('wi-saved-fallback');
  const savedList = document.querySelector('[data-wi-saved-list]');
  const savedBody = document.querySelector('[data-wi-saved-body]');
  if (savedDialog && typeof savedDialog.showModal === 'function' && savedOpen && savedFallback && savedList && savedBody) {
    savedBody.append(savedList);
    savedFallback.hidden = true;
    savedOpen.hidden = false;
    savedOpen.addEventListener('click', () => {
      if (!savedDialog.open) {
        savedDialog.showModal();
        savedBody.scrollTop = 0;
      }
    });
    for (const button of savedDialog.querySelectorAll('[data-wi-saved-close]')) {
      button.addEventListener('click', () => savedDialog.close());
    }
    // Only dismiss a click that both starts and ends on the backdrop.
    const outside = event => {
      const rect = savedDialog.getBoundingClientRect();
      return event.target === savedDialog && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom);
    };
    let backdropDown = false;
    savedDialog.addEventListener('pointerdown', event => { backdropDown = outside(event); });
    savedDialog.addEventListener('click', event => {
      if (backdropDown && outside(event)) savedDialog.close();
      backdropDown = false;
    });
    savedDialog.addEventListener('close', () => {
      backdropDown = false;
      savedOpen.focus({preventScroll:true});
    });
  }
  const panels = [...document.querySelectorAll('.wi-input-panel')];
  const choices = [...document.querySelectorAll('[data-wi-choice]')];
  function showPanel(hash, focus = false) {
    const target = panels.find(p => '#' + p.id === hash);
    if (!target) return;
    for (const panel of panels) panel.open = panel === target;
    if (focus) target.querySelector('summary').focus({preventScroll:true});
  }
  for (const a of choices) a.addEventListener('click', () => showPanel(a.hash, true));
  showPanel(location.hash);
  window.addEventListener('hashchange', () => showPanel(location.hash));
  const select = document.querySelector('[data-wi-task-type]');
  const other = document.querySelector('[data-wi-other]');
  if (select && other) {
    const input = other.querySelector('input');
    function sync() {
      const isOther = select.selectedOptions[0]?.dataset.other === 'yes';
      other.hidden = !isOther; input.disabled = !isOther; input.required = isOther;
    }
    select.addEventListener('change', sync); sync();
  }
  const availability = document.querySelector('[data-testid="scenario-availability"]');
  if (availability) {
    const start = availability.elements.start, end = availability.elements.end;
    const sync = () => end.setCustomValidity(start.value && end.value && end.value <= start.value ? 'End time must be after start time.' : '');
    start.addEventListener('input',sync); end.addEventListener('input',sync);
  }
  // Prevent an accidental double simulation request; does not change server data.
  const generate = document.querySelector('[data-testid="scenario-generate"]');
  if (generate) generate.addEventListener('submit', () => {
    const button = generate.querySelector('button');
    button.disabled = true; button.textContent = 'Running simulation…';
  });
  window.addEventListener('pageshow', () => {
    if (generate) { const button = generate.querySelector('button'); button.disabled = false; button.textContent = 'Run simulation →'; }
  });
});
