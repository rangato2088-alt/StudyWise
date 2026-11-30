"use strict";
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll('input[data-sw-duration][type="number"]').forEach(original => {
    const min = original.min === "" ? 0 : Number(original.min);
    const max = original.max === "" ? 4294967295 : Number(original.max);
    const initial = original.value === "" ? null : Number(original.value);
    const pair = document.createElement("div");
    pair.className = "sw-duration-pair";
    pair.setAttribute("role", "group");
    const heading = Array.from(original.form.querySelectorAll("label")).find(l => l.htmlFor === original.id);
    const caption = heading ? heading.textContent.trim() : "Focus time";
    pair.setAttribute("aria-label", caption);
    function field(part, text, limit, value) {
      const label = document.createElement("label");
      const title = document.createElement("span"); title.textContent = text;
      const input = document.createElement("input");
      input.type = "number"; input.min = "0"; input.max = String(limit);
      input.step = "1"; input.inputMode = "numeric";
      input.id = original.id + "_" + part;
      input.dataset.swDurationPart = part;
      input.value = value === null ? "" : String(value);
      label.append(title,input); pair.append(label); return input;
    }
    const hours = field("hours", "Hours", Math.floor(max/60), initial === null ? null : Math.floor(initial/60));
    const minutes = field("minutes", "Minutes", 59, initial === null ? null : initial%60);
    original.after(pair);
    if (heading) heading.htmlFor = hours.id;
    original.type = "hidden";
    function syncState() {
      for (const input of [hours, minutes]) {
        input.disabled = original.disabled;
        input.required = original.required;
      }
    }
    function syncValue(notify = true) {
      const h = hours.value === "" ? 0 : Number(hours.value);
      const m = minutes.value === "" ? 0 : Number(minutes.value);
      const total = h*60+m;
      const empty = hours.value === "" && minutes.value === "";
      const valid = !empty && Number.isSafeInteger(h) && Number.isSafeInteger(m) && h>=0 && m>=0 && m<=59 && total>=min && total<=max;
      minutes.setCustomValidity(original.disabled || valid || (empty && !original.required) ? "" : `Enter a valid duration between ${min} and ${max} total minutes (minutes: 0–59).`);
      original.value = valid ? String(total) : "";
      if (notify) original.dispatchEvent(new Event("input", {bubbles:true}));
    }
    for (const input of [hours, minutes]) input.addEventListener("input", () => syncValue());
    const observer = new MutationObserver(() => {syncState(); syncValue(false);});
    observer.observe(original, {attributes:true, attributeFilter:["disabled","required"]});
    // The existing progress script toggles the submitted field on outcome changes.
    original.form.addEventListener("change", () => {syncState(); syncValue(false);});
    original.form.addEventListener("submit", e => {
      syncState(); syncValue(false);
      if (!original.disabled && !pair.querySelectorAll("input")[0].checkValidity() || !original.disabled && !minutes.checkValidity()) {
        e.preventDefault(); original.form.reportValidity();
      }
    }, true);
    syncState(); syncValue(false);
  });
});
