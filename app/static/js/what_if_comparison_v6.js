'use strict';
// Presentation only. No fetch, timers, local storage, POSTs or changes to academic data.
document.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('[data-wic-root]');
  const make = (tag, cls, text) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  };
  const format = n => `${Math.floor(n / 60)}h ${String(n % 60).padStart(2, '0')}m`;
  const riskControls = document.querySelector('[data-wic-risk-controls]');
  if (riskControls) {
    const cards = [...document.querySelectorAll('[data-wic-risk-card]')];
    const buttons = [...riskControls.querySelectorAll('[data-wic-risk]')];
    const status = riskControls.querySelector('[data-wic-risk-status]');
    const matches = (card, filter) => filter === 'all' ||
      (filter === 'changed' && card.dataset.impacted === 'yes') ||
      (filter === 'attention' && ['AT_RISK','OVERDUE','UNRESOLVED'].includes(card.dataset.after)) ||
      (filter === 'track' && card.dataset.after === 'ON_TRACK');
    function selectRisk(filter) {
      let count = 0;
      cards.forEach(card => { card.hidden = !matches(card, filter); if (!card.hidden) count++; });
      buttons.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.wicRisk === filter)));
      status.textContent = count ? `${count} of ${cards.length} study units shown` : 'No study units match this filter.';
    }
    if (cards.length) {
      buttons.forEach(b => {
        b.textContent += ` (${cards.filter(c => matches(c,b.dataset.wicRisk)).length})`;
        b.addEventListener('click', () => selectRisk(b.dataset.wicRisk));
      });
      selectRisk('all'); riskControls.hidden = false;
    }
  }
  if (!root) return;
  const q = s => root.querySelector(s);
  const qa = s => [...root.querySelectorAll(s)];
  const blocks = qa('[data-wic-block]');
  const daySections = qa('[data-wic-day]');
  const old = new Map(), next = new Map();
  for (const block of blocks) {
    const map = block.dataset.side === 'original' ? old : next;
    map.set(block.dataset.key, block);
  }
  const from = new Map(), to = new Map();
  for (const pair of qa('[data-wic-moves] [data-from]')) {
    const a = old.get(pair.dataset.from), b = next.get(pair.dataset.to);
    // Only use pairs already established by the server; never guess identity.
    if (a && b && !next.has(pair.dataset.from) && !old.has(pair.dataset.to)) {
      from.set(a,b); to.set(b,a);
    }
  }
  const labels = {keep:'Unchanged', moved:'Matched move', added:'Added', removed:'Removed'};
  for (const b of blocks) {
    const original = b.dataset.side === 'original';
    const key = b.dataset.key;
    const change = (original ? next.has(key) : old.has(key)) ? 'keep' :
      (original ? from.has(b) : to.has(b)) ? 'moved' : original ? 'removed' : 'added';
    b.dataset.change = change;
    const badge = b.querySelector('[data-wic-badge]');
    badge.textContent = labels[change]; badge.hidden = false;
  }
  const date = q('[data-wic-date]'), task = q('[data-wic-task]'), kind = q('[data-wic-kind]');
  const search = q('[data-wic-search]'), only = q('[data-wic-only]');
  const modes = qa('[data-wic-mode]'), panels = qa('[data-wic-panel]');
  const taskOptions = new Map();
  for (const b of blocks) if (b.dataset.kind === 'study' && b.dataset.task) taskOptions.set(b.dataset.task,b.dataset.title);
  for (const [id,title] of [...taskOptions].sort((a,b) => a[1].localeCompare(b[1]) || a[0].localeCompare(b[0]))) {
    const opt = make('option','',title); opt.value = id; task.append(opt);
  }
  let mode = 'split';
  function matches(b) {
    const d = b.dataset;
    return (!date.value || d.date === date.value) && (!task.value || d.task === task.value) &&
      (!kind.value || d.kind === kind.value) && (!(only.checked || mode === 'changes') || d.change !== 'keep') &&
      (!search.value.trim() || `${d.title} ${d.date} ${d.kind} ${b.textContent}`.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase()));
  }
  function renderChanges(visible) {
    const container = q('[data-wic-changes]');
    const visibleSet = new Set(visible);
    const items = [];
    for (const b of blocks) {
      if (b.dataset.change === 'keep' || to.has(b)) continue;
      const paired = from.get(b);
      if (!visibleSet.has(b) && (!paired || !visibleSet.has(paired))) continue;
      items.push({b, paired});
    }
    items.sort((a,b) => a.b.dataset.start.localeCompare(b.b.dataset.start));
    const fragment = document.createDocumentFragment();
    for (const {b,paired} of items) {
      const card = make('article','wic-diff'); card.dataset.change = b.dataset.change;
      const heading = make('div','wic-diff-head');
      heading.append(make('strong','',labels[b.dataset.change]), make('span','',b.dataset.title));
      card.append(heading);
      const row = make('div','wic-diff-pair');
      const show = (block, name) => {
        const col = make('div','wic-diff-col'); col.append(make('p','wic-diff-label',name));
        if (block) {
          col.append(make('p','wic-diff-date',block.dataset.date));
          const clone = block.cloneNode(true); clone.hidden = false; clone.removeAttribute('data-wic-block');
          // Avoid duplicate test hooks; clones are read-only display content.
          clone.querySelectorAll('[data-testid]').forEach(x=>x.removeAttribute('data-testid'));
          col.append(clone);
        } else col.append(make('p','wic-empty','No corresponding block'));
        return col;
      };
      if (b.dataset.side === 'original') row.append(show(b,'Original'),show(paired,'Simulated'));
      else row.append(show(null,'Original'),show(b,'Simulated'));
      card.append(row); fragment.append(card);
    }
    if (!items.length) fragment.append(make('p','wic-empty','No changed blocks match these filters.'));
    container.replaceChildren(fragment);
  }
  function renderDensity(visible) {
    const totals = new Map();
    for (const b of visible) {
      const d=b.dataset;
      if (!totals.has(d.date)) totals.set(d.date,{original:0,simulated:0,originalCount:0,simulatedCount:0});
      const day=totals.get(d.date); day[d.side+'Count']++;
      if (d.kind === 'study') day[d.side] += Number(d.minutes) || 0;
    }
    const max = Math.max(1,...[...totals.values()].flatMap(t=>[t.original,t.simulated]));
    const fragment = document.createDocumentFragment();
    for (const section of daySections) {
      const total=totals.get(section.dataset.wicDay); if (!total) continue;
      const card=make('article','wic-density-card');
      const head=make('div','wic-density-head'); const diff=total.simulated-total.original;
      head.append(make('strong','',section.dataset.label),make('span','wic-density-delta',`Focus change: ${diff>0?'+':diff<0?'−':''}${format(Math.abs(diff))}`)); card.append(head);
      for (const side of ['original','simulated']) {
        const row=make('div','wic-density-row'); row.dataset.side=side;
        const label=make('div','wic-density-label'); label.append(make('span','',side==='original'?'Original':'Simulated'),make('strong','',`${format(total[side])} · ${total[side+'Count']} blocks`));
        const bar=make('progress','wic-density-bar'); bar.max=max; bar.value=total[side]; bar.setAttribute('aria-label',`${section.dataset.label}, ${side} focus minutes`);
        row.append(label,bar); card.append(row);
      }
      fragment.append(card);
    }
    if (!totals.size) fragment.append(make('p','wic-empty','No dates match these filters.'));
    q('[data-wic-density]').replaceChildren(fragment);
  }
  function render() {
    const visible = blocks.filter(matches), set = new Set(visible);
    for (const b of blocks) b.hidden = !set.has(b);
    for (const day of daySections) {
      let count=0;
      for (const col of day.querySelectorAll('[data-wic-side]')) {
        const n=[...col.querySelectorAll('[data-wic-block]')].filter(b=>set.has(b)).length;
        count+=n; col.querySelector('[data-wic-side-count]').textContent=`${n} ${n===1?'block':'blocks'}`; col.querySelector('[data-wic-empty]').hidden=n>0;
      }
      day.hidden=count===0;
    }
    q('[data-wic-no-results]').hidden=visible.length>0 || blocks.length===0;
    q('[data-wic-status]').textContent = `${visible.length} of ${blocks.length} block entries shown across both calendars.`;
    if (mode==='changes') renderChanges(visible);
    else q('[data-wic-changes]').replaceChildren();
    if (mode==='days') renderDensity(visible);
    else q('[data-wic-density]').replaceChildren();
  }
  function selectMode(value) {
    mode=value; modes.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.wicMode===mode)));
    panels.forEach(p=>p.hidden=p.dataset.wicPanel!==mode);
    // Change list is intrinsically changes-only; keep the user's checkbox preference for other modes.
    only.disabled=mode==='changes'; render();
  }
  modes.forEach(b=>b.addEventListener('click',()=>selectMode(b.dataset.wicMode)));
  [date,task,kind,only].forEach(el=>el.addEventListener('change',render));
  search.addEventListener('input',render);
  function reset() { date.value=task.value=kind.value=search.value=''; only.checked=false; }
  q('[data-wic-reset]').addEventListener('click',()=>{reset();render();});
  document.querySelectorAll('[data-wic-jump]').forEach(button=>{
    const target=(button.dataset.wicJumpSide==='original'?old:next).get(button.dataset.wicJump);
    if (!target) return;
    button.hidden=false;
    button.addEventListener('click',()=>{
      reset(); date.value=target.dataset.date; selectMode('split');
      root.querySelectorAll('.wic-located').forEach(el=>el.classList.remove('wic-located'));
      target.classList.add('wic-located'); target.tabIndex=-1;
      target.focus({preventScroll:true}); target.scrollIntoView({block:'center'});
    });
  });
  q('[data-wic-controls]').hidden=false;
  render();
});
