
"use strict";

document.addEventListener("DOMContentLoaded", () => {

    const predecessor = document.getElementById(
        "predecessor_task_id"
    );

    const successor = document.getElementById(
        "successor_task_id"
    );

    if (predecessor && successor) {

        function updateOptions() {

            for (const option of successor.options) {

                option.disabled = (
                    option.value !== "" &&
                    option.value === predecessor.value
                );
            }

            if (
                predecessor.value &&
                predecessor.value === successor.value
            ) {

                successor.value = "";
            }
        }

        predecessor.addEventListener(
            "change",
            updateOptions
        );

        updateOptions();
    }

    document.querySelectorAll(
        ".dependency-delete-form"
    ).forEach((form) => {

        form.addEventListener("submit", (event) => {

            if (!window.confirm(
                "Are you sure you want to remove this dependency?"
            )) {

                event.preventDefault();
            }
        });
    });

});
