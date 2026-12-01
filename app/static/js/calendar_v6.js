"use strict";
(() => {
  const iso = d => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
  const parse = s => { const [y,m,d]=s.split('-').map(Number); return new Date(y,m-1,d,12); };
  const shift = (s,n) => { const d=parse(s); d.setDate(d.getDate()+n); return iso(d); };
  const monthShift = (s,n) => { const d=parse(s); return iso(new Date(d.getFullYear(),d.getMonth()+n,1,12)); };
  const element = (tag, cls, text) => { const e=document.createElement(tag); if(cls)e.className=cls; if(text!==undefined)e.textContent=text; return e; };
  function init(root) {
    if(root.dataset.calReady)return;
    const tools=root.querySelector('.sw-cal-tools'), days=Array.from(root.querySelectorAll('[data-cal-day]'));
    if(!tools || !days.length || days.some(d=>!/^\d{4}-\d{2}-\d{2}$/.test(d.dataset.calDay)))return;
    root.dataset.calReady='yes';
    const view=tools.querySelector('[data-cal-view]'), date=tools.querySelector('[data-cal-date]'), kind=tools.querySelector('[data-cal-kind]'), search=tools.querySelector('[data-cal-search]'), status=tools.querySelector('[data-cal-status]'), month=root.querySelector('[data-cal-month]');
    const prev=tools.querySelector('[data-cal-prev]'), next=tools.querySelector('[data-cal-next]');
    const dates=days.map(d=>d.dataset.calDay).sort(); date.value=dates[0];
    const records=days.map(day=>({day, date:day.dataset.calDay, blocks:[...day.querySelectorAll('[data-cal-block]')].map(block=>({block, kind:block.dataset.calBlock, locked:block.dataset.calLocked==='yes', title:(block.querySelector('[data-cal-title]')?.textContent || '').toLowerCase()}))}));
    function renderMonth(selected,counts) {
      const d=parse(selected), y=d.getFullYear(), m=d.getMonth();
      const first=new Date(y,m,1,12), length=new Date(y,m+1,0,12).getDate();
      const grid=element('div','sw-cal-month-grid');
      const title=element('h3','',first.toLocaleDateString(undefined,{month:'long',year:'numeric'}));
      for(const label of ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'])grid.append(element('span','sw-cal-weekday',label));
      for(let i=0;i<(first.getDay()+6)%7;i++){const blank=element('span','sw-cal-month-blank');blank.setAttribute('aria-hidden','true');grid.append(blank);}
      for(let i=1;i<=length;i++){
        const key=iso(new Date(y,m,i,12)), data=counts.get(key), cell=element('button','sw-cal-month-cell'); cell.type='button';
        if(key===selected)cell.setAttribute('aria-current','date');
        cell.append(element('strong','',String(i)));
        if(data && data.total){for(const [name,label] of [['study','Study'],['break','Break'],['reserve','Reserve']])if(data[name])cell.append(element('span',`sw-cal-month-tag sw-cal-tone-${name}`,`${data[name]} ${label}`));}
        else cell.append(element('small','','No sessions'));
        cell.setAttribute('aria-label',`${key}, ${data?.total || 0} matching sessions. Open day agenda`);
        cell.addEventListener('click',()=>{date.value=key;view.value='day';update();view.focus();});grid.append(cell);
      }
      month.replaceChildren(title,grid);
    }
    function update(){
      if(!date.value)date.value=dates[0];
      const selected=date.value, mode=view.value, query=search.value.trim().toLowerCase();
      const start=mode==='week'?shift(selected,-((parse(selected).getDay()+6)%7)):mode==='month'?selected.slice(0,7)+'-01':selected;
      const end=mode==='week'?shift(start,6):mode==='month'?shift(monthShift(start,1),-1):start;
      let count=0,visibleDays=0; const counts=new Map();
      for(const record of records){
        const inRange=mode==='all'||(record.date>=start&&record.date<=end), daily={total:0,study:0,break:0,reserve:0};
        for(const entry of record.blocks){
          const matchesKind=kind.value==='all'||kind.value===entry.kind||(kind.value==='locked'&&entry.kind==='study'&&entry.locked);
          const matches=matchesKind&&(!query||entry.title.includes(query));
          entry.block.hidden=!matches;
          if(matches){daily.total++; if(entry.kind in daily)daily[entry.kind]++;}
        }
        if(inRange&&daily.total){visibleDays++;count+=daily.total;counts.set(record.date,daily);}
        record.day.hidden=mode==='month'||!inRange||daily.total===0;
      }
      month.hidden=mode!=='month'; if(mode==='month')renderMonth(selected,counts);else month.replaceChildren();
      prev.disabled=next.disabled=mode==='all'; date.disabled=false;
      status.textContent=`${count} sessions across ${visibleDays} dates${count===0?' — no matching sessions. Change date or filter.':''}`;
    }
    view.addEventListener('change',update);kind.addEventListener('change',update);search.addEventListener('input',update);
    date.addEventListener('change',()=>{if(view.value==='all')view.value='day';update();});
    const navigate=n=>{date.value=view.value==='month'?monthShift(date.value,n):shift(date.value,n*(view.value==='week'?7:1));update();};
    prev.addEventListener('click',()=>navigate(-1));next.addEventListener('click',()=>navigate(1));
    tools.querySelector('[data-cal-today]').addEventListener('click',()=>{view.value='day';date.value=iso(new Date());update();});
    tools.hidden=false;update();
  }
  function boot(){document.querySelectorAll('[data-sw-calendar]').forEach(init);}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
})();
