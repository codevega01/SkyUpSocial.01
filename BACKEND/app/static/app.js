(() => {
  const THEME_KEY = "sky-theme";

  function readTheme() {
    try {
      const saved = JSON.parse(localStorage.getItem(THEME_KEY) || "null");
      if (saved && (saved.mode === "light" || saved.mode === "dark")) {
        return { mode: saved.mode, bg: saved.bg || "plain" };
      }
    } catch {}
    return { mode: "light", bg: "plain" };
  }

  function applyTheme(theme) {
    const root = document.documentElement;
    root.dataset.mode = theme.mode;
    root.dataset.bg = theme.bg || "plain";
    const toggleBtn = document.getElementById("theme-toggle-btn");
    if (toggleBtn) {
      toggleBtn.textContent = theme.mode === "dark" ? "Light mode" : "Dark mode";
    }
    try {
      localStorage.setItem(THEME_KEY, JSON.stringify(theme));
    } catch {}
  }

  applyTheme(readTheme());

  async function apiRequest(path, options = {}) {
    const { json, ...fetchOptions } = options;
    const headers = new Headers(options.headers || {});
    if (json !== undefined) {
      headers.set("Content-Type", "application/json");
    }
    const response = await fetch(path, {
      ...fetchOptions,
      credentials: "same-origin",
      headers,
      body: json === undefined ? options.body : JSON.stringify(json),
    });
    const data = response.status === 204 ? null : await response.json().catch(() => null);
    if (response.status === 401 && !path.startsWith("/api/auth/")) {
      window.location.replace("/login");
      throw new Error("Sign in to continue.");
    }
    if (!response.ok) {
      const detail = data?.detail;
      const message = Array.isArray(detail) ? detail.map((item) => item.msg).join(", ") : detail;
      throw new Error(message || `Request failed (${response.status}).`);
    }
    return data;
  }

  document.addEventListener("DOMContentLoaded", () => {
    applyTheme(readTheme());
    const toggleBtn = document.getElementById("theme-toggle-btn");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        const cur = readTheme();
        applyTheme({ mode: cur.mode === "dark" ? "light" : "dark", bg: cur.bg });
      });
    }
  });

  window.SkyApp = {
    request: apiRequest,
    readTheme,
    applyTheme,
  };
})();
