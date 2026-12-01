"use strict";
(() => {
 const iso = d => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
 const parse = s => {const [y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d,12);};
 const shift = (s,n) => {const d=parse(s);d.setDate(d.getDate()+n);return iso(d);};
 function init(root){
  if(root.dataset.calReady)return;
  const tools=root.querySelector('.sw-cal-tools'), days=Array.from(root.querySelectorAll('[data-cal-day]'));
  if(!days.length || days.some(d=>!/^\d{4}-\d{2}-\d{2}$/.test(d.dataset.calDay)))return;
  root.dataset.calReady='yes';
  const view=tools.querySelector('[data-cal-view]'), date=tools.querySelector('[data-cal-date]'), kind=tools.querySelector('[data-cal-kind]'), status=tools.querySelector('[data-cal-status]');
  const prev=tools.querySelector('[data-cal-prev]'),next=tools.querySelector('[data-cal-next]');
  const dates=days.map(d=>d.dataset.calDay).sort();date.value=dates[0];
  function update(){
   if(!date.value)date.value=dates[0];
   const selected=date.value, start=view.value==='week'?shift(selected,-((parse(selected).getDay()+6)%7)):selected;
   const end=view.value==='week'?shift(start,6):start;
   let count=0,visibleDays=0;
   for(const day of days){
    const inRange=view.value==='all'||(day.dataset.calDay>=start&&day.dataset.calDay<=end);
    let daily=0;
    for(const block of day.querySelectorAll('[data-cal-block]')){
     const matches=kind.value==='all'||kind.value===block.dataset.calBlock||(kind.value==='locked'&&block.dataset.calLocked==='yes');
     block.hidden=!matches;if(inRange&&matches)daily++;
    }
    day.hidden=!inRange||daily===0;if(!day.hidden){visibleDays++;count+=daily;}
   }
   prev.disabled=next.disabled=date.disabled=view.value==='all';
   status.textContent=`${count} sessions across ${visibleDays} dates${count===0?' — no matching sessions. Change date or filter.':''}`;
  }
  view.addEventListener('change',update);date.addEventListener('change',update);kind.addEventListener('change',update);
  prev.addEventListener('click',()=>{date.value=shift(date.value,view.value==='week'?-7:-1);update();});
  next.addEventListener('click',()=>{date.value=shift(date.value,view.value==='week'?7:1);update();});
  tools.querySelector('[data-cal-today]').addEventListener('click',()=>{view.value='day';date.value=iso(new Date());update();});
  tools.hidden=false;update();
 }
 function boot(){document.querySelectorAll('[data-sw-calendar]').forEach(init);}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
})();
