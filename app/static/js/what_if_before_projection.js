'use strict';
// Display-only controls over the saved before-projection rows. No network or writes.
document.addEventListener('DOMContentLoaded', () => {
  for (const root of document.querySelectorAll('[data-wib-root]')) {
    const q = s => root.querySelector(s);
    const days = [...root.querySelectorAll('[data-wib-day]')].map(el => ({el, blocks:[...el.querySelectorAll('[data-wib-block]')]}));
    const blocks = days.flatMap(d => d.blocks);
    const date=q('[data-wib-date]'), task=q('[data-wib-task]'), kind=q('[data-wib-kind]'), search=q('[data-wib-search]');
    const buttons=[...root.querySelectorAll('[data-wib-mode]')];
    const tasks=new Map();
    for(const b of blocks) if(b.dataset.kind==='study' && b.dataset.task) tasks.set(b.dataset.task,b.dataset.title);
    for(const [id,title] of [...tasks].sort((a,b)=>a[1].localeCompare(b[1]) || a[0].localeCompare(b[0]))) {
      const option=document.createElement('option'); option.value=id; option.textContent=title; task.append(option);
    }
    const format=n=>`${Math.floor(n/60)}h ${String(n%60).padStart(2,'0')}m`;
    let mode='timeline';
    function render(){
      const term=search.value.trim().toLocaleLowerCase();
      let visible=0, activeDays=0, maxFocus=1;
      const bars=[];
      for(const {el,blocks:dayBlocks} of days){
        const totals={study:0,break:0,reserve:0}; let count=0;
        for(const b of dayBlocks){
          const d=b.dataset;
          const match=(!date.value || el.dataset.wibDay===date.value) && (!task.value || d.task===task.value) && (!kind.value || d.kind===kind.value) && (!term || `${d.title} ${d.kind} ${b.textContent}`.toLocaleLowerCase().includes(term));
          b.hidden=!match;
          if(match){count++; if(Object.hasOwn(totals,d.kind)) totals[d.kind]+=Number(d.minutes)||0;}
        }
        el.hidden=count===0; visible+=count; if(count) activeDays++;
        el.querySelector('[data-wib-count]').textContent=`${count} ${count===1?'block':'blocks'}`;
        for(const [key,selector] of [['study','focus'],['break','break'],['reserve','reserve']]){
          const target=el.querySelector(`[data-wib-${selector}]`); if(target) target.textContent=format(totals[key]);
        }
        el.querySelector('[data-wib-list]').hidden=mode==='days';
        el.querySelector('[data-wib-meter]').hidden=mode!=='days';
        maxFocus=Math.max(maxFocus,totals.study); bars.push([el.querySelector('[data-wib-bar]'),totals.study]);
      }
      for(const [bar,n] of bars){bar.max=maxFocus;bar.value=n;}
      q('[data-wib-empty]').hidden=visible>0 || blocks.length===0;
      q('[data-wib-status]').textContent=`${visible} of ${blocks.length} blocks across ${activeDays} ${activeDays===1?'date':'dates'}. Daily totals follow filters.`;
    }
    for(const b of buttons) b.addEventListener('click',()=>{mode=b.dataset.wibMode;buttons.forEach(x=>x.setAttribute('aria-pressed',String(x===b)));render();});
    for(const el of [date,task,kind]) el.addEventListener('change',render);
    search.addEventListener('input',render);
    q('[data-wib-reset]').addEventListener('click',()=>{date.value=task.value=kind.value=search.value='';render();});
    q('[data-wib-controls]').hidden=false;render();
  }
});
