
"use strict";

document.addEventListener("DOMContentLoaded", () => {

    const page = document.querySelector(".tasks-page");

    if (!page) {
        return;
    }


    // CUSTOM TASK CATEGORIES

    page.querySelectorAll(".task-category-fields")
        .forEach((container) => {

            const select = container.querySelector(
                ".task-type-select"
            );

            const other = container.querySelector(
                ".task-other-category"
            );

            const input = other.querySelector("input");

            function updateCategory() {

                const isOther = select.value === "8";

                other.hidden = !isOther;

                input.disabled = !isOther;

                input.required = isOther;
            }

            select.addEventListener(
                "change",
                updateCategory
            );

            updateCategory();
        });


    // TASK SEARCH

    const search = document.getElementById("task-search");

    const searchEmpty = document.getElementById(
        "task-search-empty"
    );

    if (search) {

        search.addEventListener("input", () => {

            const query = search.value
                .trim()
                .toLowerCase();

            let matches = 0;

            page.querySelectorAll(".task-item[data-search]")
                .forEach((item) => {

                    const visible = item.dataset.search
                        .toLowerCase()
                        .includes(query);

                    item.hidden = !visible;

                    if (visible) {
                        matches += 1;
                    }
                });

            if (searchEmpty) {

                searchEmpty.hidden = matches !== 0;
            }
        });
    }


    // SAFE DELETE CONFIRMATION

    page.querySelectorAll(".task-delete-form")
        .forEach((form) => {

            form.addEventListener("submit", (event) => {

                const confirmed = window.confirm(
                    "Delete this academic task? " +
                    "It will be removed from your active task list."
                );

                if (!confirmed) {
                    event.preventDefault();
                }
            });
        });


    // DURATION FIELDS

    function sanitizeInteger(value, minimum, maximum) {

        const parsed = Number.parseInt(value, 10);

        if (!Number.isFinite(parsed)) {
            return minimum;
        }

        return Math.min(
            maximum,
            Math.max(minimum, parsed)
        );
    }


    function syncDurationField(container) {

        const total = container.querySelector(
            "[data-duration-total]"
        );

        const hours = container.querySelector(
            "[data-duration-hours]"
        );

        const minutes = container.querySelector(
            "[data-duration-minutes]"
        );

        if (!total || !hours || !minutes) {
            return;
        }

        const safeHours = sanitizeInteger(
            hours.value,
            0,
            71582788
        );

        const safeMinutes = sanitizeInteger(
            minutes.value,
            0,
            59
        );

        hours.value = String(safeHours);
        minutes.value = String(safeMinutes);
        total.value = String(
            (safeHours * 60) + safeMinutes
        );
    }


    function initializeDurationFields(root = page) {

        root.querySelectorAll("[data-duration-field]")
            .forEach((container) => {

                if (container.dataset.durationReady === "yes") {
                    syncDurationField(container);
                    return;
                }

                const hours = container.querySelector(
                    "[data-duration-hours]"
                );

                const minutes = container.querySelector(
                    "[data-duration-minutes]"
                );

                [hours, minutes].forEach((input) => {

                    if (!input) {
                        return;
                    }

                    input.addEventListener(
                        "input",
                        () => syncDurationField(container)
                    );

                    input.addEventListener(
                        "blur",
                        () => syncDurationField(container)
                    );
                });

                container.dataset.durationReady = "yes";

                syncDurationField(container);
            });
    }


    // TASK STRUCTURE

    const mainForm = document.getElementById(
        "academic-task-form"
    );

    const standalone = document.getElementById(
        "standalone-fields"
    );

    const group = document.getElementById(
        "group-fields"
    );

    const list = document.getElementById(
        "subtask-list"
    );

    const template = document.getElementById(
        "subtask-template"
    );

    const addButton = document.getElementById(
        "add-subtask"
    );

    const preview = document.getElementById(
        "group-workload"
    );


    function updateWorkload() {

        if (!list || !preview) {
            return;
        }

        let totalMinutes = 0;

        list.querySelectorAll(
            'input[name="subtask_minutes[]"]'
        ).forEach((input) => {

            const value = Number.parseInt(
                input.value,
                10
            );

            if (Number.isSafeInteger(value) && value > 0) {

                totalMinutes += value;
            }
        });

        const hours = Math.floor(totalMinutes / 60);

        const minutes = String(totalMinutes % 60)
            .padStart(2, "0");

        preview.textContent = `${hours}h ${minutes}m`;
    }


    function updateRemoveButtons() {

        if (!list) {
            return;
        }

        const rows = list.querySelectorAll(".subtask-row");

        rows.forEach((row) => {

            const button = row.querySelector(
                ".remove-subtask"
            );

            button.disabled = rows.length <= 1;
        });
    }


    function addSubtask() {

        if (!template || !list) {
            return;
        }

        const fragment = template.content.cloneNode(true);

        list.appendChild(fragment);

        initializeDurationFields(list);

        updateRemoveButtons();

        updateWorkload();
    }


    function updateTaskKind() {

        if (!standalone || !group) {
            return;
        }

        const selected = page.querySelector(
            'input[name="task_kind"]:checked'
        );

        const isGroup = selected &&
            selected.value === "GROUP";

        standalone.hidden = isGroup;

        standalone.disabled = isGroup;

        group.hidden = !isGroup;

        group.disabled = !isGroup;

        if (
            isGroup &&
            list &&
            list.querySelectorAll(".subtask-row").length === 0
        ) {

            addSubtask();
        }

        updateWorkload();
    }


    if (addButton) {

        addButton.addEventListener(
            "click",
            addSubtask
        );
    }


    if (list) {

        list.addEventListener("input", updateWorkload);

        list.addEventListener("click", (event) => {

            const button = event.target.closest(
                ".remove-subtask"
            );

            if (!button) {
                return;
            }

            if (
                list.querySelectorAll(".subtask-row").length > 1
            ) {

                button.closest(".subtask-row").remove();

                updateRemoveButtons();

                updateWorkload();
            }
        });
    }


    page.querySelectorAll('input[name="task_kind"]')
        .forEach((input) => {

            input.addEventListener(
                "change",
                updateTaskKind
            );
        });


    if (mainForm) {

        mainForm.addEventListener("submit", (event) => {

            initializeDurationFields(mainForm);

            updateTaskKind();

            if (!mainForm.checkValidity()) {

                event.preventDefault();

                mainForm.reportValidity();
            }
        });
    }


    initializeDurationFields(page);

    updateTaskKind();

    updateRemoveButtons();

    updateWorkload();

});
