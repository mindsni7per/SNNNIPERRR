(function () {
  // >>> Set this to your API address, no trailing slash. Example: https://yourapi.example.com <<<
  const API_BASE = "https://api.sniper.arqen.site";

  const SUPPORT = "https://discord.gg/5aGgNVH9nz";
  const ADD = "https://discord.com/oauth2/authorize?client_id=1571238975090335884&permissions=8&response_type=code&redirect_uri=https%3A%2F%2Fdiscord.com%2Fchannels%2F1509295298365886474%2F1568262989679824990&integration_type=0&scope=bot+applications.commands+guilds";
  // Login link (Discord OAuth). The redirect_uri must be registered in the Discord developer portal.
  const LOGIN = "https://discord.com/oauth2/authorize?client_id=1571238975090335884&response_type=code&redirect_uri=https%3A%2F%2Fsniper.arqen.site%2F&integration_type=1&scope=email+identify+guilds";

  const features = [
    ["Levels", "/features/levels.html"],
    ["Moderation", "/features/moderation.html"],
    ["Tickets", "/features/tickets.html"],
    ["Giveaways", "/features/giveaways.html"],
    ["Logs", "/features/logs.html"],
  ];
  const item = (href, label) => `<a class="item" href="${href}">${label}</a>`;
  const extItem = (href, label) => `<a class="item" href="${href}" target="_blank" rel="noopener">${label}</a>`;

  const header = document.getElementById("site-header");
  if (header) {
    header.innerHTML = `
      <header class="topbar">
        <a href="/" class="brand">
          <svg width="32" height="32" viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="14" fill="#0f1117"/><circle cx="32" cy="32" r="20" fill="none" stroke="#e8b84a" stroke-width="5"/><circle cx="32" cy="32" r="9" fill="none" stroke="#c9d1dc" stroke-width="4"/><circle cx="32" cy="32" r="3" fill="#e8b84a"/></svg>
          <span>Sniper Bot</span>
        </a>
        <button class="menu-toggle" id="menuToggle" aria-label="Open menu" aria-expanded="false" aria-controls="nav">
          <span></span><span></span><span></span>
        </button>
      </header>
      <div class="scrim" id="scrim"></div>
      <nav class="nav" id="nav" aria-label="Main menu">
        <div class="nav-head">
          <span class="brand"><span>Menu</span></span>
          <button class="nav-close" id="navClose" aria-label="Close menu">×</button>
        </div>
        <p class="nav-title">Features</p>
        ${features.map(([l, h]) => item(h, l)).join("")}
        <p class="nav-title">Bot</p>
        ${item("/commands.html", "Commands")}
        ${item("/dashboard/", "Dashboard")}
        ${extItem(SUPPORT, "Support server")}
        <p class="nav-title">Legal</p>
        ${item("/terms/", "Terms of Service")}
        ${item("/privacy/", "Privacy Policy")}
        <a class="btn btn-primary" href="${ADD}" target="_blank" rel="noopener">Add to Discord</a>
        <a class="btn btn-ghost" data-login href="${LOGIN}">Login</a>
      </nav>`;
  }

  const toggle = document.getElementById("menuToggle");
  const nav = document.getElementById("nav");
  const scrim = document.getElementById("scrim");
  const closeBtn = document.getElementById("navClose");
  const setOpen = (open) => {
    nav.classList.toggle("is-open", open);
    scrim.classList.toggle("is-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("menu-open", open);
  };
  if (toggle && nav) {
    toggle.addEventListener("click", () => setOpen(!nav.classList.contains("is-open")));
    closeBtn.addEventListener("click", () => setOpen(false));
    scrim.addEventListener("click", () => setOpen(false));
    nav.querySelectorAll("a").forEach((a) => a.addEventListener("click", () => setOpen(false)));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") setOpen(false); });
  }

  document.querySelectorAll("[data-login]").forEach((a) => { a.href = LOGIN; });

  const footer = document.getElementById("site-footer");
  if (footer) {
    footer.innerHTML = `
      <footer class="footer">
        <span>© ${new Date().getFullYear()} Sniper Bot</span>
        <span>
          <a href="/terms/">Terms</a><a href="/privacy/">Privacy</a><a href="${SUPPORT}" target="_blank" rel="noopener">Support</a>
        </span>
      </footer>`;
  }

  // Live stats from the API. Expects { servers, users, commands, uptime }.
  fetch(API_BASE + "/api/stats", { credentials: "include" })
    .then((r) => (r.ok ? r.json() : null))
    .then((s) => {
      if (!s) return;
      for (const k in s) {
        const el = document.querySelector(`[data-stat="${k}"]`);
        if (el) el.textContent = typeof s[k] === "number" ? s[k].toLocaleString() : s[k];
      }
    })
    .catch(() => {});
})();
