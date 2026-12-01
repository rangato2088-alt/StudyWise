"use strict";

const ThemeManager = (() => {
  const STORAGE_KEY = "studywise-theme";

  const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");

  const validThemes = ["light", "dark", "system"];

  function getPreference() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);

      return validThemes.includes(saved) ? saved : "system";
    } catch {
      return "system";
    }
  }

  let currentPreference = getPreference();

  function applyTheme() {
    const theme =
      currentPreference === "system"
        ? systemTheme.matches
          ? "dark"
          : "light"
        : currentPreference;

    document.documentElement.dataset.theme = theme;

    document.documentElement.dataset.themePreference = currentPreference;

    document.querySelectorAll("[data-theme-option]").forEach((button) => {
      const isActive = button.dataset.themeOption === currentPreference;

      button.classList.toggle("active", isActive);

      button.setAttribute("aria-pressed", String(isActive));
    });
  }

  function setTheme(preference) {
    if (!validThemes.includes(preference)) {
      return;
    }

    currentPreference = preference;

    try {
      localStorage.setItem(STORAGE_KEY, preference);
    } catch {
      // Keep the preference for the current page.
    }

    applyTheme();
  }

  // Apply theme before displaying the page.
  applyTheme();

  // Follow operating system theme changes.
  systemTheme.addEventListener("change", () => {
    if (currentPreference === "system") {
      applyTheme();
    }
  });

  // Initialise theme buttons.
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-theme-option]").forEach((button) => {
      button.addEventListener("click", () => {
        setTheme(button.dataset.themeOption);
      });
    });

    applyTheme();
  });

  return {
    setTheme,
    getPreference: () => currentPreference,
  };
})();
