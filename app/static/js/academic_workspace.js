"use strict";
document.addEventListener("DOMContentLoaded", () => {
 const filters=document.getElementById("academic-filters");
 if(!filters)return;
 const search=document.getElementById("task-search"), state=document.getElementById("academic-state"), sort=document.getElementById("academic-sort"), count=document.getElementById("academic-count"), empty=document.getElementById("task-search-empty");
 const cards=Array.from(document.querySelectorAll(".task-item[data-state][data-search]"));
 if(!cards.length)return;
 const list=cards[0].parentElement;
 function update(){
  const q=search.value.trim().toLowerCase();
  const ordered=cards.slice();
  if(sort.value==="importance")ordered.sort((a,b)=>Number(b.dataset.importance)-Number(a.dataset.importance));
  if(sort.value==="workload")ordered.sort((a,b)=>Number(b.dataset.workload)-Number(a.dataset.workload));
  if(sort.value==="deadline")ordered.sort((a,b)=>(a.dataset.deadline||"9999").localeCompare(b.dataset.deadline||"9999"));
  let visible=0;
  ordered.forEach(card=>{card.hidden=!(card.dataset.search.toLowerCase().includes(q)&&(!state.value||card.dataset.state===state.value));if(!card.hidden)visible++;list.appendChild(card);});
  count.textContent=`Showing ${visible} of ${cards.length} tasks`;
  empty.hidden=visible!==0;
 }
 search.addEventListener("input",update);state.addEventListener("change",update);sort.addEventListener("change",update);
 document.getElementById("academic-reset").addEventListener("click",()=>{search.value="";state.value="";sort.value="original";update();search.focus();});
 filters.hidden=false;update();
});
