
"use strict";

document.addEventListener("DOMContentLoaded", () => {

    const form = document.querySelector(".planning-form");

    if (!form) {
        return;
    }

    const startInput = document.getElementById("start_date");
    const endInput = document.getElementById("end_date");

    const customEndContainer =
        document.getElementById("custom-end-date");

    const lengthOptions = document.querySelectorAll(
        'input[name="length_kind"]'
    );

    const allocationOptions = document.querySelectorAll(
        'input[name="allocation_percent"]'
    );

    const normalBar =
        document.getElementById("normal-allocation");

    const normalPercent =
        document.getElementById("normal-percent");

    const reservePercent =
        document.getElementById("reserve-percent");

    const summary =
        document.getElementById("period-summary");


    // ========================================
    // STUDENT TIMEZONE DATE FROM SERVER
    // ========================================

    const studentToday = startInput.getAttribute("min");

    if (
        !studentToday ||
        !/^\d{4}-\d{2}-\d{2}$/.test(studentToday)
    ) {

        console.error(
            "StudyWise student date is missing or invalid."
        );

        summary.textContent =
            "Unable to validate your planning date. " +
            "Please refresh this page.";

        summary.classList.add("summary-error");

        startInput.setCustomValidity(
            "Please refresh the page."
        );

        form.addEventListener("submit", (event) => {

            event.preventDefault();

            form.reportValidity();
        });

        return;
    }

    function getToday() {

        return studentToday;
    }

    function applyDateLimits() {

        startInput.min = getToday();

        endInput.min = (
            startInput.value &&
            startInput.value > getToday()
        ) ? startInput.value : getToday();
    }


    // ========================================
    // READ SELECTED VALUES
    // ========================================

    function getSelectedLength() {

        const selected = document.querySelector(
            'input[name="length_kind"]:checked'
        );

        return selected ? selected.value : "7_DAYS";
    }

    function getSelectedAllocation() {

        const selected = document.querySelector(
            'input[name="allocation_percent"]:checked'
        );

        return selected ? Number(selected.value) : 80;
    }


    // ========================================
    // DATE UTILITIES
    // ========================================

    function parseDate(value) {

        if (!value) {
            return null;
        }

        const result = new Date(
            value + "T00:00:00Z"
        );

        return Number.isNaN(result.getTime())
            ? null
            : result;
    }

    function formatDate(value) {

        return new Intl.DateTimeFormat("en-GB", {
            day: "numeric",
            month: "long",
            year: "numeric",
            timeZone: "UTC"
        }).format(value);
    }


    // ========================================
    // CALCULATE END DATE
    // ========================================

    function calculateEndDate(start, kind) {

        const result = new Date(start.getTime());

        if (kind === "7_DAYS") {

            result.setUTCDate(
                result.getUTCDate() + 6
            );

            return result;
        }

        if (kind === "14_DAYS") {

            result.setUTCDate(
                result.getUTCDate() + 13
            );

            return result;
        }

        if (kind === "CALENDAR_MONTH") {

            const originalDay = result.getUTCDate();

            result.setUTCDate(1);

            result.setUTCMonth(
                result.getUTCMonth() + 1
            );

            const lastDay = new Date(result.getTime());

            lastDay.setUTCMonth(
                lastDay.getUTCMonth() + 1
            );

            lastDay.setUTCDate(0);

            if (originalDay > lastDay.getUTCDate()) {

                result.setUTCDate(
                    lastDay.getUTCDate()
                );

            } else {

                result.setUTCDate(originalDay - 1);
            }

            return result;
        }

        if (kind === "CUSTOM") {

            return parseDate(endInput.value);
        }

        return null;
    }


    // ========================================
    // CUSTOM DATE FIELD
    // ========================================

    function updateCustomDateField() {

        const isCustom =
            getSelectedLength() === "CUSTOM";

        customEndContainer.hidden = !isCustom;

        endInput.required = isCustom;

        endInput.disabled = !isCustom;

        applyDateLimits();

        if (!isCustom) {

            endInput.setCustomValidity("");
        }
    }


    // ========================================
    // ALLOCATION PREVIEW
    // ========================================

    function updateAllocation() {

        const normal = getSelectedAllocation();

        const reserve = 100 - normal;

        normalBar.style.width = `${normal}%`;

        normalPercent.textContent = `${normal}%`;

        reservePercent.textContent = `${reserve}%`;

        normalBar.parentElement.setAttribute(
            "aria-label",
            `${normal}% normal allocation, ` +
            `${reserve}% reserve capacity`
        );
    }


    // ========================================
    // VALIDATE AND PREVIEW PLANNING PERIOD
    // ========================================

    function updateSummary() {

        applyDateLimits();

        const start = parseDate(startInput.value);

        const kind = getSelectedLength();

        summary.classList.remove("summary-error");

        startInput.setCustomValidity("");
        endInput.setCustomValidity("");

        if (!start) {

            summary.textContent =
                "Choose your start date to preview your plan.";

            return;
        }

        if (startInput.value < getToday()) {

            const message =
                "Planning periods cannot start in the past.";

            summary.textContent = message;

            summary.classList.add("summary-error");

            startInput.setCustomValidity(message);

            return;
        }

        const end = calculateEndDate(start, kind);

        if (!end) {

            summary.textContent =
                "Choose your custom end date.";

            return;
        }

        if (end < start) {

            const message =
                "End date cannot be before start date.";

            summary.textContent = message;

            summary.classList.add("summary-error");

            endInput.setCustomValidity(message);

            return;
        }

        const millisecondsPerDay =
            24 * 60 * 60 * 1000;

        const totalDays = Math.round(
            (end.getTime() - start.getTime()) /
            millisecondsPerDay
        ) + 1;

        summary.textContent =
            `${formatDate(start)} — ${formatDate(end)}` +
            ` · ${totalDays} ${totalDays === 1 ? "day" : "days"}`;
    }


    // ========================================
    // EVENT HANDLERS
    // ========================================

    lengthOptions.forEach((option) => {

        option.addEventListener("change", () => {

            updateCustomDateField();
            updateSummary();
        });
    });

    allocationOptions.forEach((option) => {

        option.addEventListener(
            "change",
            updateAllocation
        );
    });

    startInput.addEventListener("input", () => {

        updateCustomDateField();
        updateSummary();
    });

    endInput.addEventListener(
        "input",
        updateSummary
    );

    window.addEventListener("focus", () => {

        updateCustomDateField();
        updateSummary();
    });

    form.addEventListener("submit", (event) => {

        updateSummary();

        if (!form.checkValidity()) {

            event.preventDefault();

            form.reportValidity();
        }
    });


    // ========================================
    // INITIALIZE
    // ========================================

    if (!startInput.value) {

        startInput.value = getToday();
    }

    applyDateLimits();

    updateCustomDateField();

    updateAllocation();

    updateSummary();

});
