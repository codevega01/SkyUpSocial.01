(() => {
  const readAuth = () => {
    try { return JSON.parse(localStorage.getItem("sky-auth") || "null"); }
    catch { return null; }
  };

  const apiBase = () => (localStorage.getItem("sky-api-url") || (location.port === "5500" ? "http://127.0.0.1:8000" : location.origin)).replace(/\/$/, "");

  async function request(path, options = {}) {
    const {json, ...fetchOptions} = options;
    const headers = new Headers(options.headers || {});
    const auth = readAuth();
    if (!auth?.access_token && !path.startsWith("/api/auth/")) {
      location.replace("Auth.dc.html");
      throw new Error("Sign in to continue.");
    }
    if (auth?.access_token) headers.set("Authorization", `Bearer ${auth.access_token}`);
    if (json !== undefined) headers.set("Content-Type", "application/json");

    const response = await fetch(`${apiBase()}${path}`, {
      ...fetchOptions,
      headers,
      body: json === undefined ? options.body : JSON.stringify(json),
    });
    const data = response.status === 204 ? null : await response.json().catch(() => null);

    if (response.status === 401 && auth) {
      localStorage.removeItem("sky-auth");
      if (!location.pathname.endsWith("Auth.dc.html")) location.replace("Auth.dc.html");
    }
    if (!response.ok) {
      const detail = data?.detail;
      const message = Array.isArray(detail) ? detail.map((item) => item.msg).join(", ") : detail;
      throw new Error(message || `Request failed (${response.status}).`);
    }
    return data;
  }

  const workspaceName = () => readAuth()?.tenant?.name || "Workspace";
  const platformIcon = (name) => {
    const key = ({"Facebook":"facebook", "Instagram":"instagram", "TikTok":"tiktok", "X":"x", "LinkedIn":"linkedin", "WhatsApp Business":"whatsapp", "Meta":"meta"})[name] || "meta";
    return `./assets/social/${key}.svg`;
  };

  window.SkyAPI = { request, readAuth, workspaceName, platformIcon, apiBase };

  window.SkyTheme = {
    values(mode, bg, update) {
      const dark = mode === "dark";
      const vars = dark
        ? "--bg:#0E1512;--card:#17211C;--ink:#EAF1EC;--muted:#A9B8AF;--line:#2A3830;--line2:#3D4D44;--soft:#222E28;--tint:#1E3A2E;--tintink:#8FE0BC;--accent:#0F6B4F;--ai:#5FD0A5;--warnbg:#3A2E12;--warn:#F0C168;"
        : "--bg:#F6F7F4;--card:#fff;--ink:#14201B;--muted:#4F5D56;--line:#DDE3DE;--line2:#BFC9C3;--soft:#EEF0EE;--tint:#E6F2EC;--tintink:#0B5A41;--accent:#0F6B4F;--ai:#0F6B4F;--warnbg:#FFF3DC;--warn:#7A4E00;";
      const backgrounds = {
        plain: "none",
        copperbelt: dark ? "linear-gradient(160deg,#2B1D11 0%,#0E1512 45%)" : "linear-gradient(160deg,#F3E3D0 0%,#F6F7F4 45%)",
        lake: dark ? "linear-gradient(160deg,#102431 0%,#0E1512 45%)" : "linear-gradient(160deg,#D8E8F2 0%,#F6F7F4 45%)",
        savanna: dark ? "radial-gradient(circle at 90% 0%,#1F2A12 0%,#0E1512 55%)" : "radial-gradient(circle at 90% 0%,#E4EDCF 0%,#F6F7F4 55%)",
      };
      return {
        themeVars: `${vars}background-image:${backgrounds[bg] || "none"};background-repeat:no-repeat;`,
        modeLabel: dark ? "Light mode" : "Dark mode",
        toggleMode: () => {
          const next = dark ? "light" : "dark";
          try { localStorage.setItem("sky-theme", JSON.stringify({mode: next, bg})); } catch {}
          update(next);
        },
      };
    },
  };
})();
