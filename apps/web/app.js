(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const body = document.body;

  let cachedServices = [];
  let activeDocPath = "MEMORY.md";
  let activeDocVersion = 1;
  let activeKnock = null;

  async function api(path, opts) {
    const res = await fetch(path, opts || {});
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_e) { data = { raw: text }; }
    return { ok: res.ok, status: res.status, data };
  }

  function setMode(mode) {
    const isExpert = mode === "expert";
    body.dataset.mode = isExpert ? "expert" : "mobile";
    $("btnMobile").classList.toggle("active", !isExpert);
    $("btnExpert").classList.toggle("active", isExpert);
    $("viewMobile").hidden = isExpert;
    $("viewExpert").hidden = !isExpert;
    if (isExpert) {
      loadServices(true);
      loadCards();
      loadVaultStatus();
    }
  }

  function appendMsg(cls, text) {
    const el = document.createElement("div");
    el.className = "msg " + cls;
    el.textContent = text;
    const list = $("timelineList");
    list.appendChild(el);
    list.scrollTop = list.scrollHeight;
  }

  // 1. Live 13-Service Discovery & Concurrent Health Probe
  function renderServices(services) {
    const grid = $("serviceGrid");
    grid.innerHTML = "";
    for (const svc of services) {
      const card = document.createElement("article");
      card.className = "svc-card";

      const top = document.createElement("div");
      top.className = "svc-top";

      const link = document.createElement("a");
      link.className = "svc-name";
      link.textContent = svc.name;
      link.href = svc.consoleHref || svc.repository;
      if (String(link.href).includes("github.com") || String(svc.consoleHref || "").startsWith("http")) {
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      }

      const layer = document.createElement("span");
      layer.className = "svc-layer";
      layer.textContent = svc.layer;
      top.appendChild(link);
      top.appendChild(layer);

      const desc = document.createElement("p");
      desc.className = "svc-desc";
      desc.textContent = svc.summary || "";

      const foot = document.createElement("div");
      foot.className = "svc-foot";

      const ifaces = document.createElement("span");
      ifaces.textContent = (svc.interfaces || []).join(" · ");

      const state = document.createElement("span");
      const h = svc.health || {};
      const stName = h.state || "unconfigured";
      const ms = h.latencyMs != null ? " " + Math.round(h.latencyMs) + "ms" : "";
      state.textContent = stName + ms;
      if (stName === "healthy") state.className = "state-healthy";
      else if (stName === "degraded") state.className = "state-degraded";

      foot.appendChild(ifaces);
      foot.appendChild(state);

      card.appendChild(top);
      card.appendChild(desc);
      card.appendChild(foot);
      grid.appendChild(card);
    }
  }

  async function loadServices(probe) {
    const r = await api(probe ? "./v1/services?probe=1" : "./v1/services?probe=1");
    const pill = $("gatewayStatus");
    if (!r.ok) {
      pill.textContent = "Gateway error (" + r.status + ")";
      pill.className = "status-pill";
      return;
    }
    cachedServices = r.data.services || [];
    renderServices(cachedServices);
    const healthy = cachedServices.filter((s) => s.health && s.health.state === "healthy").length;
    pill.textContent = "MSA Online · " + healthy + "/" + cachedServices.length + " healthy";
    pill.className = "status-pill ok";
  }

  // 2. Wayve Models & Routed Chat + Slash MSA Commands
  async function loadModels() {
    const r = await api("./v1/proxy/wayve/v1/models");
    if (!r.ok || !Array.isArray(r.data.data)) return;
    const sel = $("modelSelect");
    for (const m of r.data.data) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.id + " (" + m.owned_by + ")";
      sel.appendChild(opt);
    }
  }

  $("chatForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("chatInput");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    appendMsg("msg-user", q);

    if (q === "/probe") {
      await loadServices(true);
      const summary = cachedServices.map((s) => s.name + "=" + ((s.health && s.health.state) || "n/a")).join(", ");
      appendMsg("msg-system", "Live probe: " + summary);
      return;
    }
    if (q.startsWith("/exec ")) {
      const argv = q.slice(6).trim().split(/\s+/);
      const r = await api("./v1/proxy/kaged/v1/exec", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ argv }),
      });
      if (r.ok) {
        appendMsg("msg-assistant", "[kaged " + r.data.receiptId + " · exit=" + r.data.exitCode + " · " + r.data.durationMs + "ms]\n" + (r.data.stdout || r.data.stderr || "(empty)"));
      } else {
        appendMsg("msg-system", "[kaged blocked " + r.status + "] " + (r.data.detail || JSON.stringify(r.data)));
      }
      return;
    }
    if (q.startsWith("/knock ")) {
      await createKnock("approval", q.slice(7).trim() || "Approve requested agent action");
      appendMsg("msg-system", "Created 1-Tap approval request in knokup (see right panel).");
      return;
    }

    const model = $("modelSelect").value || "auto";
    const r = await api("./v1/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model, messages: [{ role: "user", content: q }] }),
    });
    if (r.ok && r.data.choices && r.data.choices[0] && r.data.choices[0].message) {
      appendMsg("msg-assistant", r.data.choices[0].message.content);
    } else {
      appendMsg("msg-system", "[wayve " + r.status + "] " + (r.data.detail || "Upstream busy or unconfigured."));
    }
  });

  // 3. Live 1-Tap HITL & Zero-Trace OTP (knokup)
  async function createKnock(kind, promptText) {
    const r = await api("./v1/proxy/knokup/v1/requests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind, prompt: promptText, risk: "high", ttlSeconds: 180 }),
    });
    if (!r.ok) {
      $("knokResult").textContent = "Error: " + (r.data.detail || r.status);
      return;
    }
    activeKnock = r.data;
    $("knokBadge").textContent = r.data.status;
    $("knokPrompt").textContent = "[" + kind.toUpperCase() + "] " + r.data.prompt;
    $("knokOtpInput").hidden = kind !== "otp";
    $("knokOtpInput").value = "";
    $("btnApprove").hidden = false;
    $("btnDeny").hidden = false;
    $("btnConsume").hidden = true;
    $("knokActiveBox").hidden = false;
    $("knokResult").textContent = "Request " + r.data.requestId + " waiting for human...";
  }

  async function decideKnock(action) {
    if (!activeKnock) return;
    const val = !$("knokOtpInput").hidden ? $("knokOtpInput").value.trim() : undefined;
    const r = await api("./v1/proxy/knokup/v1/requests/" + activeKnock.requestId + "/decide", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        callbackToken: activeKnock.callbackToken,
        csrfToken: activeKnock.csrfToken,
        value: val || undefined,
      }),
    });
    if (!r.ok) {
      $("knokResult").textContent = "Decide error: " + (r.data.detail || r.status);
      return;
    }
    $("knokBadge").textContent = r.data.status;
    $("btnApprove").hidden = true;
    $("btnDeny").hidden = true;
    if (action === "approve" && activeKnock.kind === "otp" && val) {
      $("btnConsume").hidden = false;
      $("knokResult").textContent = "Encrypted with AES-256-GCM in memory. Click Consume & Wipe to read once.";
    } else {
      $("knokActiveBox").hidden = true;
      $("knokResult").textContent = "Decision recorded: " + r.data.status + " (" + r.data.requestId + ")";
    }
  }

  $("btnNewApproval").addEventListener("click", () => createKnock("approval", "Approve production deployment & schema migration?"));
  $("btnNewOtp").addEventListener("click", () => createKnock("otp", "Enter one-shot 6-digit 2FA verification code"));
  $("btnApprove").addEventListener("click", () => decideKnock("approve"));
  $("btnDeny").addEventListener("click", () => decideKnock("deny"));
  $("btnConsume").addEventListener("click", async () => {
    if (!activeKnock) return;
    const r = await api("./v1/proxy/knokup/v1/requests/" + activeKnock.requestId + "/consume", { method: "POST" });
    $("knokActiveBox").hidden = true;
    if (r.ok) {
      $("knokBadge").textContent = "wiped";
      $("knokResult").textContent = "Consumed once (" + r.data.value + ") & memory zero-wiped=" + r.data.wiped;
    } else {
      $("knokResult").textContent = "Consume blocked: " + (r.data.detail || r.status);
    }
  });

  // 4. Live Personal Markdown Docs (relaypad /v1/docs)
  async function loadDoc(docPath) {
    activeDocPath = docPath;
    for (const b of document.querySelectorAll(".doc-tab")) {
      b.classList.toggle("active", b.dataset.doc === docPath);
    }
    const r = await api("./v1/proxy/relaypad/v1/docs?path=" + encodeURIComponent(docPath));
    if (r.ok && r.data.doc) {
      activeDocVersion = r.data.doc.version;
      $("docEditor").value = r.data.doc.content;
      $("docVersionBadge").textContent = "v" + activeDocVersion;
      $("docStatus").textContent = "Loaded " + docPath + " (v" + activeDocVersion + ")";
    } else if (r.status === 404) {
      activeDocVersion = 0;
      $("docEditor").value = "# " + docPath + "\n\n";
      $("docVersionBadge").textContent = "new";
      $("docStatus").textContent = "New document";
    } else {
      $("docStatus").textContent = "relaypad unavailable (" + r.status + ")";
    }
  }

  for (const b of document.querySelectorAll(".doc-tab")) {
    b.addEventListener("click", () => loadDoc(b.dataset.doc));
  }

  $("btnSaveDoc").addEventListener("click", async () => {
    const payload = {
      path: activeDocPath,
      title: activeDocPath,
      content: $("docEditor").value,
      expectedVersion: activeDocVersion,
    };
    const r = await api("./v1/proxy/relaypad/v1/docs", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (r.ok && r.data.doc) {
      activeDocVersion = r.data.doc.version;
      $("docVersionBadge").textContent = "v" + activeDocVersion;
      $("docStatus").textContent = "Saved " + activeDocPath + " -> v" + activeDocVersion;
    } else {
      $("docStatus").textContent = "Save conflict/error (" + r.status + "): " + (r.data.detail || "");
    }
  });

  // 5. Expert Mode: RelayPad QA Board
  async function loadCards() {
    const [rc, rh] = await Promise.all([
      api("./v1/proxy/relaypad/v1/cards"),
      api("./v1/proxy/relaypad/v1/handoffs"),
    ]);
    const box = $("cardList");
    box.innerHTML = "";
    const cards = (rc.ok && rc.data.cards) || [];
    if (!cards.length) {
      const empty = document.createElement("div");
      empty.className = "muted";
      empty.textContent = "No relay QA cards yet. Create one above to auto-assign cross-family teams.";
      box.appendChild(empty);
    }
    for (const c of cards.slice().reverse()) {
      const item = document.createElement("div");
      item.className = "card-item";
      const head = document.createElement("div");
      head.className = "row-between";
      const title = document.createElement("strong");
      title.textContent = "[" + c.status.toUpperCase() + "] " + c.title + " (" + (c.versionTag || "n/a") + " · v" + c.version + ")";
      const btns = document.createElement("div");
      btns.style.display = "flex";
      btns.style.gap = "6px";

      const bSec = document.createElement("button");
      bSec.className = "btn-sm ghost";
      bSec.type = "button";
      bSec.textContent = "+ QA Pass";
      bSec.onclick = async () => {
        await api("./v1/proxy/relaypad/v1/cards/" + c.cardId + "/sections", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ author: "verifier-1", family: "alpha", summary: "S1/T1/T2 verified clean (0 regressions)." }),
        });
        loadCards();
      };
      btns.appendChild(bSec);

      if (c.status !== "done") {
        const bDone = document.createElement("button");
        bDone.className = "btn-sm ok";
        bDone.type = "button";
        bDone.textContent = "Close";
        bDone.onclick = async () => {
          await api("./v1/proxy/relaypad/v1/cards/" + c.cardId + "/transition", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: "done", expectedVersion: c.version }),
          });
          loadCards();
        };
        btns.appendChild(bDone);
      }

      head.appendChild(title);
      head.appendChild(btns);
      const sub = document.createElement("div");
      sub.className = "muted";
      sub.textContent = "Teams: " + (c.teams || []).length + " · Sections: " + (c.sections || []).length + " · Active team #" + ((c.activeTeamIndex || 0) + 1);
      item.appendChild(head);
      item.appendChild(sub);
      box.appendChild(item);
    }
    const hos = (rh.ok && rh.data.handoffs) || [];
    $("handoffSummary").textContent = "Handoff ledger entries: " + hos.length;
  }

  $("cardForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = $("cardTitle").value.trim();
    if (!title) return;
    const plan = await api("./v1/proxy/relaypad/v1/relay/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        roster: [
          { id: "verifier-a", family: "claude" },
          { id: "verifier-b", family: "gemini" },
          { id: "verifier-c", family: "gpt" },
          { id: "verifier-d", family: "llama" },
        ],
        teamSize: 2,
        strictCrossFamily: true,
      }),
    });
    await api("./v1/proxy/relaypad/v1/cards", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        kind: "qa",
        versionTag: $("cardVer").value.trim() || "v1.0.0",
        timeoutMinutes: 10,
        teams: (plan.ok && plan.data.teams) || [],
      }),
    });
    $("cardTitle").value = "";
    loadCards();
  });
  $("btnRefreshCards").addEventListener("click", loadCards);

  // 6. Expert Mode: Kaged Isolated Runner
  for (const b of document.querySelectorAll(".chip-btn")) {
    b.addEventListener("click", () => { $("kagedInput").value = b.dataset.argv; });
  }
  async function runKaged(mode) {
    const argv = $("kagedInput").value.trim().split(/\s+/).filter(Boolean);
    const ep = mode === "check" ? "./v1/proxy/kaged/v1/check" : "./v1/proxy/kaged/v1/exec";
    const r = await api(ep, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ argv }),
    });
    $("kagedOut").textContent = JSON.stringify(r.data, null, 2);
  }
  $("btnKagedCheck").addEventListener("click", () => runKaged("check"));
  $("btnKagedExec").addEventListener("click", () => runKaged("exec"));

  // 7. Expert Mode: SafeDok & Wayve ToS Inspector
  async function loadVaultStatus() {
    const r = await api("./v1/proxy/safedok/v1/public-status");
    if (r.ok) {
      $("vaultBox").textContent =
        "SafeDok Vault: initialized=" + r.data.initialized +
        " · encrypted secrets=" + r.data.secretCount +
        " · D-7 expiring=" + r.data.expiringD7Count +
        " · D-1 expiring=" + r.data.expiringD1Count +
        " (0 plaintext exposed)";
    } else {
      $("vaultBox").textContent = "SafeDok status: HTTP " + r.status;
    }
  }
  $("btnTosOk").addEventListener("click", async () => {
    const r = await api("./v1/proxy/wayve/v1/tos/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ adapter: "bifrost", authMode: "official_api_key", keyRef: "{{vault:openai_key}}" }),
    });
    $("tosOut").textContent = JSON.stringify(r.data, null, 2);
  });
  $("btnTosBad").addEventListener("click", async () => {
    const r = await api("./v1/proxy/wayve/v1/tos/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ adapter: "openai_compat", authMode: "consumer_oauth", transport: "wreq-js" }),
    });
    $("tosOut").textContent = JSON.stringify(r.data, null, 2);
  });

  // 8. Expert Mode: RoleMD, AgentAPIs, UFQ-ID
  $("btnSearchRoles").addEventListener("click", async () => {
    const q = encodeURIComponent($("catalogQuery").value.trim());
    const r = await api("./v1/proxy/rolemd/api/rolemd/roles?q=" + q);
    const items = (r.ok && r.data.roles) ? r.data.roles.slice(0, 6) : r.data;
    $("catalogOut").textContent = JSON.stringify({ count: r.data.count, sample: items }, null, 2);
  });
  $("btnSearchApis").addEventListener("click", async () => {
    const q = encodeURIComponent($("catalogQuery").value.trim());
    const r = await api("./v1/proxy/agentapis/api/agentapis/query?q=" + q);
    const items = (r.ok && r.data.items) ? r.data.items.slice(0, 6) : r.data;
    $("catalogOut").textContent = JSON.stringify({ count: r.data.count, sample: items }, null, 2);
  });
  $("btnMintUfq").addEventListener("click", async () => {
    const r = await api("./v1/proxy/ufq-id/api/ufq-id/demo-ratchet", { method: "POST" });
    $("catalogOut").textContent = JSON.stringify(r.data, null, 2);
  });

  if ($("btnRunLoop")) {
    $("btnRunLoop").addEventListener("click", async () => {
      $("loopOut").textContent = "Running 6-stage v0.2.2 Reference Loop...";
      const r = await api("./v1/loop/execute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: $("loopQuery").value.trim() }),
      });
      $("loopOut").textContent = JSON.stringify(r.data, null, 2);
    });
  }

  $("btnMobile").addEventListener("click", () => setMode("mobile"));
  $("btnExpert").addEventListener("click", () => setMode("expert"));
  $("btnProbe").addEventListener("click", () => loadServices(true));

  // Initial boot
  loadServices(true);
  loadModels();
  loadDoc("MEMORY.md");
})();

// RFC-001 (v2) Headless Store + 4-Stage Modular Theme Engine
(function initThemeEngine() {
  const store = {
    activeTheme: "minimal-assistant",
    soundEnabled: false,
    themes: {},
    buddies: [
      { actor_id: "agt_orch", name: "Core Assistant", status: "ready", group: "Agents" },
      { actor_id: "agt_qa", name: "Relay QA", status: "idle", group: "Agents" },
      { actor_id: "usr_owner", name: "Owner", status: "online", group: "Owners" }
    ],
    messages: [
      { sender: "self", text: "Check cross-room policy invariants before posting.", unread: 1 },
      { sender: "other", text: "Verified: external rooms require JCS-bound knokup approval.", unread: 0 }
    ],
    pendingApproval: null
  };

  function playChime(kind) {
    if (!store.soundEnabled || !window.AudioContext) return;
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = kind === "knock" ? 320 : 660;
      gain.gain.value = 0.04;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.08);
    } catch (_) {}
  }

  function renderHeadless() {
    const shell = document.getElementById("messengerPreview");
    const meta = document.getElementById("themeMeta");
    const buddies = document.getElementById("buddyPane");
    const msgs = document.getElementById("roomMessages");
    const appr = document.getElementById("approvalSlot");
    const theme = store.themes[store.activeTheme];
    if (!shell || !theme) return;

    shell.setAttribute("data-layout-preset", theme.layout_preset);
    Object.entries(theme.slots || {}).forEach(([k, v]) => shell.setAttribute(`data-slot-${k}`, String(v)));
    Object.entries(theme.tokens || {}).forEach(([k, v]) => shell.style.setProperty(k, String(v)));
    if (meta) {
      meta.textContent = `${theme.display_name} · ${theme.layout_preset} · routing=${theme.default_routing_mode}`;
    }
    if (buddies) {
      buddies.innerHTML = store.buddies.map((b) => `<div class="buddy-row"><span>${b.name}</span><span class="muted">${b.status}</span></div>`).join("");
    }
    if (msgs) {
      msgs.innerHTML = store.messages.map((m) => {
        const badge = m.unread > 0 ? `<span class="unread-badge">${theme.slots.read_indicator === "assistant_status_pill" ? "pending" : m.unread}</span>` : "";
        return `<div class="msg-bubble ${m.sender}">${m.text}${badge}</div>`;
      }).join("");
    }
    if (appr) {
      appr.textContent = `Approval slot (${theme.slots.approval_card}): fail-closed, JCS-bound one-shot ready.`;
    }
    document.querySelectorAll("#themeSwitcher [data-theme-id]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-theme-id") === store.activeTheme);
    });
  }

  document.querySelectorAll("#themeSwitcher [data-theme-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      store.activeTheme = btn.getAttribute("data-theme-id") || "minimal-assistant";
      playChime("ding");
      renderHeadless();
    });
  });
  const soundBtn = document.getElementById("btnThemeSound");
  if (soundBtn) {
    soundBtn.addEventListener("click", () => {
      store.soundEnabled = !store.soundEnabled;
      soundBtn.textContent = `Sound: ${store.soundEnabled ? "On" : "Off"}`;
    });
  }

  fetch("./v1/themes").then((r) => r.json()).then((d) => {
    (d.themes || []).forEach((t) => { store.themes[t.theme_id] = t; });
    renderHeadless();
  }).catch(() => {});
})();
