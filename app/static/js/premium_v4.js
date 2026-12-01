'use strict';
(() => {
  const root = document.querySelector('[data-premium-page]');
  if (!root) return;
  const filters = root.querySelector('[data-plan-filters]');
  if (!filters) return;
  const currency = filters.querySelector('[data-currency]');
  const cycle = filters.querySelector('[data-cycle]');
  const cards = [...root.querySelectorAll('[data-price-card]')];
  const empty = root.querySelector('[data-plan-empty]');
  function update() {
    let visible = 0;
    for (const card of cards) {
      const match = (currency.value === 'all' || card.dataset.currency === currency.value) &&
        (cycle.value === 'all' || card.dataset.cycle === cycle.value);
      card.hidden = !match;
      if (match) visible++;
    }
    empty.hidden = visible > 0;
  }
  filters.hidden = false;
  currency.addEventListener('change', update);
  cycle.addEventListener('change', update);
  update();
})();
