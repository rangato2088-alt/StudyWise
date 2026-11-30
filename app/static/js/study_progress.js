
"use strict";

document.addEventListener("DOMContentLoaded", () => {

    const form = document.getElementById(
        "progress-form"
    );

    if (!form) return;

    const choices = form.querySelectorAll(
        'input[name="outcome"]'
    );

    const remainingSection = document.getElementById(
        "remaining-work-section"
    );

    const remainingInput = document.getElementById(
        "remaining_minutes"
    );

    const workloadDisplay = document.getElementById(
        "updated-workload"
    );

    const original = Number(
        workloadDisplay.dataset.original
    );

    function update() {

        const selected = form.querySelector(
            'input[name="outcome"]:checked'
        );

        const outcome = selected
            ? selected.value
            : null;

        const partial = outcome === "PARTIAL";

        remainingSection.hidden = !partial;

        remainingInput.disabled = !partial;

        remainingInput.required = partial;

        if (outcome === "COMPLETED") {

            workloadDisplay.textContent =
                "0 minutes";

        } else if (partial) {

            const value = Number(
                remainingInput.value
            );

            const valid = (
                Number.isSafeInteger(value)
                && value >= 1
                && value <= 4294967295
            );

            workloadDisplay.textContent = valid
                ? `${value} minutes`
                : "Enter a valid workload";

        } else {

            workloadDisplay.textContent =
                `${original} minutes`;

        }

    }

    choices.forEach(choice => {

        choice.addEventListener(
            "change",
            update
        );

    });

    remainingInput.addEventListener(
        "input",
        update
    );

    let submitted = false;

    form.addEventListener("submit", event => {

        if (submitted) {

            event.preventDefault();

            return;

        }

        submitted = true;

        form.setAttribute(
            "aria-busy",
            "true"
        );

    });

    window.addEventListener("pageshow", event => {
        if (event.persisted) {
            submitted = false;
            form.removeAttribute("aria-busy");
            update();
        }
    });

    update();

});
