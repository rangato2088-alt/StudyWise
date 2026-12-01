"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("reset-password-form");

  const password = document.getElementById("password");

  const confirmPassword = document.getElementById("confirm-password");

  const button = document.getElementById("reset-password-button");

  if (!form || !password || !confirmPassword || !button) {
    return;
  }

  const originalContent = button.innerHTML;

  // Validate password confirmation

  function validatePasswordMatch() {
    confirmPassword.setCustomValidity(
      password.value === confirmPassword.value ? "" : "Passwords do not match.",
    );
  }

  password.addEventListener("input", validatePasswordMatch);

  confirmPassword.addEventListener("input", validatePasswordMatch);

  // Validate form and display loading feedback

  form.addEventListener("submit", (event) => {
    validatePasswordMatch();

    if (!form.checkValidity()) {
      event.preventDefault();
      form.reportValidity();

      return;
    }

    button.disabled = true;

    button.setAttribute("aria-busy", "true");

    button.innerHTML = `
            <span class="button-spinner"
                  aria-hidden="true"></span>
            Resetting password...
        `;
  });

  // Restore button after browser navigation

  window.addEventListener("pageshow", () => {
    button.disabled = false;

    button.innerHTML = originalContent;

    button.removeAttribute("aria-busy");

    validatePasswordMatch();
  });
});
