(function () {
  "use strict";

  const body = document.body;
  const btnMobile = document.getElementById("btnMobile");
  const btnExpert = document.getElementById("btnExpert");
  const viewMobile = document.getElementById("viewMobile");
  const viewExpert = document.getElementById("viewExpert");
  const gatewayStatus = document.getElementById("gatewayStatus");
  const serviceGrid = document.getElementById("serviceGrid");
  const btnProbe = document.getElementById("btnProbe");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
  const timelineList = document.getElementById("timelineList");

  let cachedServices = [];

  function setMode(mode) {
    const isExpert = mode === "expert";
    body.dataset.mode = isExpert ? "expert" : "mobile";
    btnMobile.classList.toggle("active", !isExpert);
    btnExpert.classList.toggle("active", isExpert);
    viewMobile.hidden = isExpert;
    viewExpert.hidden = !isExpert;
  }

  function appendMsg(cls, text) {
    const el = document.createElement("div");
    el.className = "msg " + cls;
    el.textContent = text;
    timelineList.appendChild(el);
    timelineList.scrollTop = timelineList.scrollHeight;
  }

  function renderServices(services) {
    serviceGrid.innerHTML = "";
    for (const svc of services) {
      const card = document.createElement("article");
      card.className = "svc-card";

      const top = document.createElement("div");
      top.className = "svc-top";

      const link = document.createElement("a");
      link.className = "svc-name";
      link.textContent = svc.name;
      link.href = svc.repository;
      link.target = "_blank";
      link.rel = "noopener noreferrer";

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
      const hState = (svc.health && svc.health.state) || "unconfigured";
      state.textContent = hState;
      if (hState === "healthy") state.className = "state-healthy";
      if (hState === "degraded") state.className = "state-degraded";

      foot.appendChild(ifaces);
      foot.appendChild(state);

      card.appendChild(top);
      card.appendChild(desc);
      card.appendChild(foot);
      serviceGrid.appendChild(card);
    }
  }

  async function loadServices(probe) {
    try {
      const res = await fetch(probe ? "/v1/services?probe=1" : "/v1/services");
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      cachedServices = data.services || [];
      renderServices(cachedServices);
      gatewayStatus.textContent = "Gateway OK · " + cachedServices.length + " services";
      gatewayStatus.className = "status-pill ok";
    } catch (_err) {
      gatewayStatus.textContent = "Gateway offline";
      gatewayStatus.className = "status-pill";
    }
  }

  btnMobile.addEventListener("click", () => setMode("mobile"));
  btnExpert.addEventListener("click", () => setMode("expert"));
  btnProbe.addEventListener("click", () => loadServices(true));

  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = chatInput.value.trim();
    if (!q) return;
    chatInput.value = "";
    appendMsg("msg-user", q);
    const match = cachedServices.find((s) => q.toLowerCase().includes(s.name));
    if (match) {
      appendMsg("msg-system", match.name + " (" + match.layer + "): " + (match.summary || ""));
    } else {
      appendMsg("msg-system", "Thin-shell preview active. Bind wayve/safedok/relaypad URLs in .env to execute live workflows.");
    }
  });

  loadServices(false);
})();
