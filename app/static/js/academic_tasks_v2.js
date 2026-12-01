"use strict";
document.addEventListener("DOMContentLoaded", () => {
 const page=document.querySelector(".sw-tasks-v2");
 if(!page)return;
 const pills=page.querySelector(".sw-status-pills"), state=page.querySelector("#academic-state"), search=page.querySelector("#task-search");
 if(!pills || !state || !search)return;
 const buttons=[...pills.querySelectorAll("[data-filter-state]")];
 function sync(){buttons.forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.filterState===state.value)));}
 buttons.forEach(b=>b.addEventListener("click",()=>{state.value=b.dataset.filterState;state.dispatchEvent(new Event("change"));}));
 state.addEventListener("change",sync);
 page.querySelector("#academic-reset").addEventListener("click",sync);
 pills.hidden=false;sync();
 document.addEventListener("keydown",e=>{if(e.key==="/"&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!e.target.closest("input,textarea,select,button,[contenteditable]")){e.preventDefault();search.focus();}});
});
