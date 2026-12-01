"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("login-form");

  const password = document.getElementById("password");

  const passwordToggle = document.getElementById("password-toggle");

  const loginButton = document.getElementById("login-button");

  if (!form || !password || !passwordToggle || !loginButton) {
    return;
  }

  // Enable password visibility control

  passwordToggle.disabled = false;

  passwordToggle.addEventListener("click", () => {
    const isHidden = password.type === "password";

    password.type = isHidden ? "text" : "password";

    passwordToggle.setAttribute("aria-pressed", String(isHidden));

    passwordToggle.setAttribute(
      "aria-label",
      isHidden ? "Hide password" : "Show password",
    );

    passwordToggle.title = isHidden ? "Hide password" : "Show password";
  });

  // Preserve original button content

  const originalButtonContent = loginButton.innerHTML;

  // Display loading feedback

  function showLoading() {
    loginButton.disabled = true;

    loginButton.setAttribute("aria-busy", "true");

    loginButton.innerHTML = `
            <span class="button-spinner"
                  aria-hidden="true"></span>
            Signing in...
        `;
  }

  // Reset button after browser navigation

  window.addEventListener("pageshow", () => {
    loginButton.innerHTML = originalButtonContent;

    loginButton.removeAttribute("aria-busy");

    loginButton.disabled = loginButton.type !== "submit";
  });

  // Validate login form

  form.addEventListener("submit", (event) => {
    // Prevent submission during design testing

    if (loginButton.type !== "submit") {
      event.preventDefault();
      return;
    }

    if (!form.checkValidity()) {
      event.preventDefault();
      form.reportValidity();

      return;
    }

    showLoading();
  });
});
