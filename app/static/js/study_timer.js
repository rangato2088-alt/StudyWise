
"use strict";

document.addEventListener("DOMContentLoaded", () => {

    const timer = document.getElementById("study-timer");

    if (!timer) return;

    const state = timer.dataset.state;

    const studyBase = Number(timer.dataset.study);

    const breakBase = Number(timer.dataset.break);

    const pausedBase = Number(timer.dataset.paused);

    const cycleBase = Number(timer.dataset.cycle);

    const currentBreakBase = Number(
        timer.dataset.currentBreak
    );

    const focusLimit = Number(timer.dataset.focusLimit);

    const breakLimit = Number(timer.dataset.breakLimit);

    const loadedAt = performance.now();

    const circumference = 2 * Math.PI * 105;

    const display = document.getElementById("timer-display");

    const label = document.getElementById("timer-label");

    const progress = document.getElementById("timer-progress");

    const reminder = document.getElementById("break-reminder");

    const endReminder = document.getElementById(
        "end-break-reminder"
    );

    const skipButton = document.getElementById("skip-break");

    const takeButton = document.getElementById("take-break");

    const form = document.getElementById("timer-action-form");

    const storageKey =
        `studywise-reminder-${timer.dataset.sessionId}` +
        `-${timer.dataset.cycleId}`;

    let nextReminder = focusLimit;

    let currentCycle = cycleBase;
    let submitted = false;

    try {

        const saved = Number(
            sessionStorage.getItem(storageKey)
        );

        if (Number.isFinite(saved) && saved > focusLimit) {

            nextReminder = saved;

        }

    } catch (error) {

        // Browser storage is optional.

    }

    progress.style.strokeDasharray = circumference;

    // ========================================
    // FORMAT DURATION
    // ========================================

    function formatTime(seconds) {

        const total = Math.max(
            0,
            Math.floor(seconds)
        );

        const hours = Math.floor(total / 3600);

        const minutes = Math.floor(
            (total % 3600) / 60
        );

        const remaining = total % 60;

        const mm = String(minutes).padStart(2, "0");

        const ss = String(remaining).padStart(2, "0");

        return hours > 0
            ? `${hours}:${mm}:${ss}`
            : `${mm}:${ss}`;

    }

    // ========================================
    // UPDATE TIMER RING
    // ========================================

    function updateRing(ratio) {

        const fraction = Math.min(
            1,
            Math.max(0, ratio)
        );

        progress.style.strokeDashoffset =
            circumference * fraction;

    }

    function showReminder(element, visible) {

        if (element && element.hidden === visible) {

            element.hidden = !visible;

        }

    }

    // ========================================
    // LIVE TIMER
    // ========================================

    function update() {

        const elapsed = (
            performance.now() - loadedAt
        ) / 1000;

        const study = studyBase + (
            state === "STUDYING" ? elapsed : 0
        );

        const breaks = breakBase + (
            state === "ON_BREAK" ? elapsed : 0
        );

        const paused = pausedBase + (
            state === "PAUSED" ? elapsed : 0
        );

        const cycle = cycleBase + (
            state === "STUDYING" ? elapsed : 0
        );

        const currentBreak = currentBreakBase + (
            state === "ON_BREAK" ? elapsed : 0
        );

        currentCycle = cycle;

        document.getElementById(
            "study-total"
        ).textContent = formatTime(study);

        document.getElementById(
            "break-total"
        ).textContent = formatTime(breaks);

        document.getElementById(
            "paused-total"
        ).textContent = formatTime(paused);

        showReminder(
            reminder,
            state === "STUDYING"
            && focusLimit > 0
            && cycle >= nextReminder
        );

        showReminder(
            endReminder,
            state === "ON_BREAK"
            && breakLimit > 0
            && currentBreak >= breakLimit
        );

        // Stopped session

        if (state === "STOPPED") {

            display.textContent = formatTime(study);

            label.textContent = "Session complete";

            updateRing(1);

            return;

        }

        // Paused session

        if (state === "PAUSED") {

            const remaining = Math.max(0, nextReminder - cycle);
            display.textContent = focusLimit > 0
                ? formatTime(Math.ceil(remaining)) : formatTime(study);
            label.textContent = focusLimit > 0 ? "Paused · focus remaining" : "Paused · focus stopwatch";
            updateRing(focusLimit > 0 ? 1 - remaining / focusLimit : 0);

            return;

        }

        // Individual break countdown

        if (state === "ON_BREAK") {

            progress.style.stroke = "#C69C43";

            if (breakLimit <= 0) {

                display.textContent = formatTime(
                    currentBreak
                );

                label.textContent = "Current break";

                updateRing(0);

                return;

            }

            const remaining = Math.max(
                0,
                breakLimit - currentBreak
            );

            if (remaining > 0) {

                display.textContent = formatTime(
                    Math.ceil(remaining)
                );

                label.textContent = "Break remaining";

            } else {

                display.textContent = formatTime(
                    currentBreak - breakLimit
                );

                label.textContent = "Extra break time";

            }

            updateRing(currentBreak / breakLimit);

            return;

        }

        // Stopwatch without a selected study style

        if (focusLimit <= 0) {

            display.textContent = formatTime(study);

            label.textContent = "Focus stopwatch";

            updateRing(0);

            return;

        }

        // Focus countdown

        const remaining = Math.max(
            0,
            nextReminder - cycle
        );

        if (remaining > 0) {

            display.textContent = formatTime(
                Math.ceil(remaining)
            );

            label.textContent = "Focus remaining";

        } else {

            display.textContent = formatTime(
                cycle - nextReminder
            );

            label.textContent = "Extra focus time";

        }

        updateRing(
            1 - remaining / focusLimit
        );

    }

    // ========================================
    // STUDENT REFUSES RECOMMENDED BREAK
    // ========================================

    if (skipButton) {

        skipButton.addEventListener("click", () => {

            nextReminder = currentCycle + focusLimit;

            try {

                sessionStorage.setItem(
                    storageKey,
                    String(nextReminder)
                );

            } catch (error) {

                // Continue without browser storage.

            }

            update();

        });

    }

    // ========================================
    // STUDENT ACCEPTS RECOMMENDED BREAK
    // ========================================

    if (takeButton && form) {

        takeButton.addEventListener("click", () => {

            const button = form.querySelector(
                '[value="START_BREAK"]'
            );

            if (button) {

                form.requestSubmit(button);

            }

        });

    }

    // ========================================
    // PREVENT DUPLICATE SUBMISSIONS
    // ========================================

    if (form) {

        form.addEventListener("submit", event => {

            if (submitted) {

                event.preventDefault();

                return;

            }

            submitted = true;

            form.setAttribute("aria-busy", "true");

        });

    }

    // ========================================
    // RESTORE AUTHORITATIVE SERVER STATE
    // ========================================

    document.addEventListener(
        "visibilitychange",
        () => {

            if (!document.hidden && state !== "STOPPED" && !submitted) {

                window.location.reload();

            }

        }
    );

    window.addEventListener("pageshow", event => {

        if (event.persisted) {
            submitted = false;

            window.location.reload();

        }

    });

    update();

    if (state !== "STOPPED") {

        window.setInterval(update, 250);

    }

});
