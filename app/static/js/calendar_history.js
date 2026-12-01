"use strict";
(() => {
  function boot(){
    const root=document.querySelector('.sw-calendar-v6');
    if(!root || root.dataset.historyReady || !window.HTMLDialogElement || typeof HTMLDialogElement.prototype.showModal!=='function')return;
    const actions=root.querySelector('[data-history-actions]');
    const panels=[...root.querySelectorAll('[data-history-panel]')];
    if(!actions || !panels.length)return;
    root.dataset.historyReady='yes';
    for(const panel of panels){
      const trigger=actions.querySelector(`[data-history-open="${panel.id}"]`), close=panel.querySelector('[data-history-close]');
      if(!trigger || !close)continue;
      const dialog=document.createElement('dialog');
      dialog.id=panel.id+'-dialog';dialog.className='sw-cal-history-dialog';dialog.setAttribute('aria-labelledby',panel.id+'-title');
      panel.before(dialog);dialog.append(panel);close.hidden=false;
      trigger.addEventListener('click',()=>{if(!dialog.open){dialog.showModal();document.documentElement.classList.add('sw-cal-dialog-open');close.focus();}});
      close.addEventListener('click',()=>dialog.close());
      let downOutside=false;
      dialog.addEventListener('pointerdown',event=>{downOutside=event.target===dialog;});
      dialog.addEventListener('click',event=>{if(downOutside&&event.target===dialog)dialog.close();downOutside=false;});
      dialog.addEventListener('close',()=>{document.documentElement.classList.remove('sw-cal-dialog-open');trigger.focus();});
    }
    actions.hidden=false;
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
})();
