/* Dashboard filters are read-only and operate on the server-rendered five-item lists. */
(() => {
  'use strict';
  const root = document.querySelector('[data-sd-filter-root]');
  if (!root) return;
  const search = root.querySelector('#sd-search');
  const buttons = [...root.querySelectorAll('[data-sd-filter]')];
  const groups = [...root.querySelectorAll('[data-sd-group]')];
  const sessions = [...root.querySelectorAll('[data-sd-session]')];
  const deadlines = [...root.querySelectorAll('[data-sd-deadline]')];
  let filter = 'all';
  function render() {
    const query = search.value.trim().toLocaleLowerCase();
    let sessionCount = 0, deadlineCount = 0;
    for (const row of sessions) {
      const date = row.closest('[data-sd-group]').querySelector('.sd-day').textContent;
      row.hidden = !(row.textContent + ' ' + date).toLocaleLowerCase().includes(query);
      if (!row.hidden) sessionCount++;
    }
    for (const group of groups) group.hidden = !group.querySelector('[data-sd-session]:not([hidden])');
    for (const row of deadlines) {
      row.hidden = (filter !== 'all' && row.dataset.sdDeadline !== filter) || !row.textContent.toLocaleLowerCase().includes(query);
      if (!row.hidden) deadlineCount++;
    }
    root.querySelector('[data-sd-session-empty]').hidden = !sessions.length || sessionCount !== 0;
    root.querySelector('[data-sd-deadline-empty]').hidden = !deadlines.length || deadlineCount !== 0;
  }
  search.addEventListener('input', render);
  root.querySelector('[data-sd-clear]').addEventListener('click', () => { search.value = ''; render(); search.focus(); });
  for (const button of buttons) button.addEventListener('click', () => {
    filter = button.dataset.sdFilter;
    for (const item of buttons) item.setAttribute('aria-pressed', String(item === button));
    render();
  });
  for (const control of root.querySelectorAll('[data-sd-controls]')) control.hidden = false;
  render();
})();
