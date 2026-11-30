
"use strict";

document.addEventListener("DOMContentLoaded", () => {

    const page = document.querySelector(".subjects-page");

    if (!page) {
        return;
    }

    const nameInput = document.getElementById("subject_name");

    if (nameInput) {

        const counter = document.createElement("p");

        counter.id = "subject-character-counter";

        counter.style.textAlign = "right";
        counter.style.fontSize = "0.85rem";

        nameInput.insertAdjacentElement(
            "afterend",
            counter
        );

        const describedBy = nameInput.getAttribute(
            "aria-describedby"
        );

        nameInput.setAttribute(
            "aria-describedby",
            [describedBy, counter.id]
                .filter(Boolean)
                .join(" ")
        );

        function validateName() {

            const cleanedName = nameInput.value
                .trim()
                .replace(/\s+/g, " ");

            const length = nameInput.value.length;

            counter.textContent = `${length} / 120 characters`;

            nameInput.setCustomValidity("");

            if (!cleanedName) {

                nameInput.setCustomValidity(
                    "Please enter a subject name."
                );
            }

            if (length > 120) {

                nameInput.setCustomValidity(
                    "Subject name cannot exceed 120 characters."
                );
            }
        }

        nameInput.addEventListener(
            "input",
            validateName
        );

        if (nameInput.form) {

            nameInput.form.addEventListener(
                "submit",
                (event) => {

                    validateName();

                    if (!nameInput.form.checkValidity()) {

                        event.preventDefault();

                        nameInput.form.reportValidity();
                    }
                }
            );
        }

        validateName();
    }

});
