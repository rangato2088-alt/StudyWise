"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("verification-form");

  const inputs = Array.from(document.querySelectorAll(".otp-input"));

  const otpValue = document.getElementById("otp-value");
  const otpMessage = document.getElementById("otp-message");

  const resendButton = document.getElementById("resend-button");

  const countdownText = document.getElementById("resend-countdown");

  if (!form || inputs.length !== 6 || !otpValue || !otpMessage) {
    return;
  }

  // Collect and validate OTP digits

  function updateOTP() {
    const otp = inputs.map((input) => input.value).join("");

    otpValue.value = otp;

    inputs.forEach((input) => {
      input.classList.toggle("filled", input.value.length === 1);
    });

    if (/^[0-9]{6}$/.test(otp)) {
      otpMessage.textContent = "Verification code ready.";
      otpMessage.style.color = "var(--success)";
    } else {
      otpMessage.textContent = "";
    }
  }

  // Distribute pasted digits

  function distributeDigits(value, startIndex) {
    const digits = value.replace(/[^0-9]/g, "");

    if (!digits) {
      return;
    }

    if (digits.length === 6) {
      startIndex = 0;
    }

    let index = startIndex;

    for (const digit of digits) {
      if (index >= inputs.length) {
        break;
      }

      inputs[index].value = digit;
      index++;
    }

    inputs[Math.min(index, inputs.length - 1)].focus();

    updateOTP();
  }

  // OTP input controls

  inputs.forEach((input, index) => {
    input.addEventListener("input", () => {
      const digits = input.value.replace(/[^0-9]/g, "");

      if (digits.length > 1) {
        distributeDigits(digits, index);
        return;
      }

      input.value = digits.slice(0, 1);

      if (input.value && index < inputs.length - 1) {
        inputs[index + 1].focus();
      }

      updateOTP();
    });

    input.addEventListener("keydown", (event) => {
      if (event.key === "Backspace" && !input.value && index > 0) {
        event.preventDefault();

        inputs[index - 1].value = "";
        inputs[index - 1].focus();

        updateOTP();
      }

      if (event.key === "ArrowLeft" && index > 0) {
        event.preventDefault();
        inputs[index - 1].focus();
      }

      if (event.key === "ArrowRight" && index < inputs.length - 1) {
        event.preventDefault();
        inputs[index + 1].focus();
      }
    });

    input.addEventListener("paste", (event) => {
      event.preventDefault();

      const pastedValue = event.clipboardData.getData("text");

      distributeDigits(pastedValue, index);
    });

    input.addEventListener("focus", () => {
      input.select();
    });
  });

  // Database-driven resend countdown

  function initialiseResendCountdown() {
    if (!resendButton || !countdownText) {
      return;
    }

    const rawSeconds = resendButton.dataset.remaining;

    if (rawSeconds === undefined) {
      return;
    }

    const initialSeconds = Number(rawSeconds);

    if (
      !Number.isFinite(initialSeconds) ||
      initialSeconds < 0 ||
      initialSeconds > 60
    ) {
      return;
    }

    const deadline = Date.now() + initialSeconds * 1000;

    let timer = null;

    function updateCountdown() {
      const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));

      if (remaining > 0) {
        resendButton.disabled = true;

        countdownText.textContent = `Request another code in ${remaining} seconds.`;
      } else {
        resendButton.disabled = false;

        countdownText.textContent = "You can now request another code.";

        if (timer !== null) {
          clearInterval(timer);
        }
      }
    }

    timer = setInterval(updateCountdown, 1000);

    updateCountdown();
  }

  // Prevent submission until backend integration is complete

  // Activate secure OTP submission

  const verifyButton = document.getElementById("verify-button");

  const resendForm = document.getElementById("resend-form");

  function updateVerifyButton() {
    if (verifyButton) {
      const isComplete = inputs.every((input) => /^[0-9]$/.test(input.value));

      const isLivePage =
        resendButton && resendButton.hasAttribute("data-remaining");

      verifyButton.disabled = !isComplete || !isLivePage;
    }
  }

  inputs.forEach((input) => {
    input.addEventListener("input", updateVerifyButton);
    input.addEventListener("paste", updateVerifyButton);
    input.addEventListener("keydown", updateVerifyButton);
  });

  form.addEventListener("submit", (event) => {
    updateOTP();
    updateVerifyButton();

    if (
      !verifyButton ||
      verifyButton.disabled ||
      !/^[0-9]{6}$/.test(otpValue.value)
    ) {
      event.preventDefault();
      return;
    }

    verifyButton.disabled = true;
    verifyButton.textContent = "Verifying your email...";
  });

  if (resendForm && resendButton) {
    resendForm.addEventListener("submit", (event) => {
      if (resendButton.disabled) {
        event.preventDefault();
        return;
      }

      resendButton.disabled = true;
      resendButton.textContent = "Sending new code...";
    });
  }

  updateVerifyButton();

  updateOTP();
  initialiseResendCountdown();
});
