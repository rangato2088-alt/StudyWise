"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const password = document.getElementById("password");
  const confirmPassword = document.getElementById("confirm_password");

  const strengthText = document.getElementById("password-strength-text");

  const matchText = document.getElementById("password-match");

  const segments = document.querySelectorAll(".strength-segment");

  const form = document.getElementById("register-form");

  if (!form || !password || !confirmPassword) {
    return;
  }

  // Password visibility controls

  document.querySelectorAll("[data-password-target]").forEach((button) => {
    const input = document.getElementById(button.dataset.passwordTarget);

    if (!input) {
      return;
    }

    button.disabled = false;

    button.addEventListener("click", () => {
      const isHidden = input.type === "password";

      input.type = isHidden ? "text" : "password";

      button.setAttribute("aria-pressed", String(isHidden));

      button.setAttribute(
        "aria-label",
        isHidden ? "Hide password" : "Show password",
      );

      button.title = isHidden ? "Hide password" : "Show password";
    });
  });

  // Password strength estimation

  function calculateStrength(value) {
    if (!value) {
      return 0;
    }

    if (value.length < 12) {
      return 1;
    }

    let score = 2;

    if (value.length >= 16) {
      score++;
    }

    const characterTypes = [
      /[a-z]/.test(value),
      /[A-Z]/.test(value),
      /[0-9]/.test(value),
      /[^A-Za-z0-9]/.test(value),
    ].filter(Boolean).length;

    if (characterTypes >= 3) {
      score++;
    }

    return Math.min(score, 4);
  }

  function updateStrength() {
    const score = calculateStrength(password.value);

    const labels = [
      "Password strength",
      "Weak — use at least 12 characters",
      "Fair — consider a longer password",
      "Good",
      "Strong (estimated)",
    ];

    const level = score === 1 ? "weak" : score === 2 ? "medium" : "strong";

    segments.forEach((segment, index) => {
      segment.classList.remove("weak", "medium", "strong");

      if (index < score) {
        segment.classList.add(level);
      }
    });

    strengthText.textContent = labels[score];
  }

  // Password confirmation

  function validatePasswordMatch() {
    if (!confirmPassword.value) {
      matchText.textContent = "";
      matchText.className = "field-hint";

      confirmPassword.setCustomValidity("");
      confirmPassword.removeAttribute("aria-invalid");

      return false;
    }

    if (password.value !== confirmPassword.value) {
      matchText.textContent = "Passwords do not match.";
      matchText.className = "field-error";

      confirmPassword.setCustomValidity("Passwords do not match.");

      confirmPassword.setAttribute("aria-invalid", "true");

      return false;
    }

    matchText.textContent = "Passwords match.";
    matchText.className = "field-success";

    confirmPassword.setCustomValidity("");
    confirmPassword.removeAttribute("aria-invalid");

    return true;
  }

  // Real-time feedback

  password.addEventListener("input", () => {
    updateStrength();
    validatePasswordMatch();
  });

  confirmPassword.addEventListener("input", validatePasswordMatch);

  // Prevent submission during design testing

  // Validate registration before submission

  form.addEventListener("submit", (event) => {
    if (!validatePasswordMatch()) {
      event.preventDefault();
      confirmPassword.reportValidity();

      return;
    }

    if (!form.checkValidity()) {
      event.preventDefault();
      form.reportValidity();

      return;
    }

    const registerButton = document.getElementById("register-button");

    if (registerButton) {
      registerButton.disabled = true;

      registerButton.textContent = "Creating your account...";
    }
  });

  updateStrength();
  validatePasswordMatch();
});
