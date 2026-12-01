"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const timezone = document.getElementById("timezone_name");

  const styles = document.querySelectorAll('input[name="study_style"]');

  const trial = document.getElementById("temporary-trial");

  const trialOption = document.getElementById("trial-option");

  // Suggest browser timezone

  if (timezone && !timezone.value) {
    try {
      timezone.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    } catch {
      timezone.value = "";
    }
  }

  // Temporary trial is available only for UNSURE

  function updateTrialOption() {
    const selected = document.querySelector(
      'input[name="study_style"]:checked',
    );

    if (!selected || !trial || !trialOption) {
      return;
    }

    const isUnsure = selected.value === "UNSURE";

    trial.disabled = !isUnsure;

    trialOption.hidden = !isUnsure;

    if (!isUnsure) {
      trial.checked = false;
    }
  }

  styles.forEach((style) => {
    style.addEventListener("change", updateTrialOption);
  });

  updateTrialOption();
});
