
"use strict";

document.addEventListener("DOMContentLoaded", function () {

    // ========================================
    // DYNAMIC CAPACITY ALLOCATION BAR
    // ========================================

    document.querySelectorAll(
        ".availability-page [data-percentage]"
    ).forEach(function (element) {

        const percentage = Number(
            element.dataset.percentage
        );

        if (
            Number.isFinite(percentage) &&
            percentage >= 0 &&
            percentage <= 100
        ) {

            element.style.width = `${percentage}%`;

        }

    });


    // ========================================
    // AVAILABILITY FORM
    // ========================================

    const form = document.getElementById(
        "availability-form"
    );

    if (form) {

        const ruleTypes = form.querySelectorAll(
            'input[name="rule_kind"]'
        );

        const weeklyFields = document.getElementById(
            "weekly-fields"
        );

        const specificFields = document.getElementById(
            "specific-date-fields"
        );

        const weekday = document.getElementById(
            "iso_weekday"
        );

        const specificDate = document.getElementById(
            "specific_local_date"
        );

        const validFrom = document.getElementById(
            "valid_from_date"
        );

        const validTo = document.getElementById(
            "valid_to_date"
        );

        const startTime = document.getElementById(
            "start_local_time"
        );

        const endTime = document.getElementById(
            "end_local_time"
        );

        const durationPreview = document.getElementById(
            "duration-preview"
        );


        // ========================================
        // VALIDATE REPEATING DATE RANGE
        // ========================================

        function validateDateRange() {

            validTo.setCustomValidity("");

            if (
                !validTo.disabled &&
                validFrom.value &&
                validTo.value &&
                validTo.value < validFrom.value
            ) {

                validTo.setCustomValidity(
                    "Repeat-until date cannot be before repeat-from date."
                );

            }

        }


        // ========================================
        // SWITCH AVAILABILITY TYPE
        // ========================================

        function updateRuleFields() {

            const selectedType = form.querySelector(
                'input[name="rule_kind"]:checked'
            ).value;

            const isWeekly = selectedType === "WEEKLY";

            weeklyFields.hidden = !isWeekly;

            specificFields.hidden = isWeekly;

            weekday.disabled = !isWeekly;

            weekday.required = isWeekly;

            validFrom.disabled = !isWeekly;

            validTo.disabled = !isWeekly;

            specificDate.disabled = isWeekly;

            specificDate.required = !isWeekly;

            validateDateRange();

        }


        // ========================================
        // CALCULATE LIVE DURATION
        // ========================================

        function updateDuration() {

            endTime.setCustomValidity("");

            if (!startTime.value || !endTime.value) {

                durationPreview.textContent =
                    "Select your start and end times.";

                return;

            }

            const startParts =
                startTime.value.split(":").map(Number);

            const endParts =
                endTime.value.split(":").map(Number);

            const startMinutes =
                startParts[0] * 60 + startParts[1];

            const endMinutes =
                endParts[0] * 60 + endParts[1];

            const duration =
                endMinutes - startMinutes;

            if (duration <= 0) {

                endTime.setCustomValidity(
                    "End time must be after start time."
                );

                durationPreview.textContent =
                    "End time must be after start time.";

                return;

            }

            const hours = Math.floor(duration / 60);

            const minutes = duration % 60;

            durationPreview.textContent =
                `Duration: ${hours}h ${
                    String(minutes).padStart(2, "0")
                }m`;

        }


        // ========================================
        // EVENT LISTENERS
        // ========================================

        ruleTypes.forEach(function (radio) {

            radio.addEventListener(
                "change",
                updateRuleFields
            );

        });

        startTime.addEventListener(
            "input",
            updateDuration
        );

        endTime.addEventListener(
            "input",
            updateDuration
        );

        validFrom.addEventListener(
            "change",
            validateDateRange
        );

        validTo.addEventListener(
            "change",
            validateDateRange
        );

        form.addEventListener("submit", function (event) {

            updateDuration();

            validateDateRange();

            if (!form.checkValidity()) {

                event.preventDefault();

                form.reportValidity();

            }

        });

        updateRuleFields();

        updateDuration();

    }


    // ========================================
    // DELETE CONFIRMATION
    // ========================================

    document.querySelectorAll(
        ".availability-delete-form"
    ).forEach(function (deleteForm) {

        deleteForm.addEventListener(
            "submit",
            function (event) {

                const confirmed = window.confirm(
                    "Are you sure you want to delete this availability rule?"
                );

                if (!confirmed) {

                    event.preventDefault();

                }

            }
        );

    });

});
