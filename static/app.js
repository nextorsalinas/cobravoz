/**
 * CobraVoz Harness UI + Real-Time Dock & VoicePharma-inspired navigation.
 */
(() => {
  const state = {
    currentView: "cobrar",
    currentCobro: null,
    resumen: null,
    movimientos: [],
    selectedCategory: null,
    privacyHidden: false,
    countdownTimer: null,
    eventsWs: null,
  };

  const els = {
    splash: document.getElementById("splash"),
    sidebar: document.getElementById("sidebar"),
    sidebarToggle: document.getElementById("sidebar-toggle"),
    sidebarBrand: document.getElementById("sidebar-brand"),
    headerLeft: document.getElementById("header-left"),
    goHomeBtn: document.getElementById("go-home-btn"),
    installAppBtn: document.getElementById("install-app-btn"),
    errorBanner: document.getElementById("error-banner"),
    errorTitle: document.getElementById("error-title"),
    errorMessage: document.getElementById("error-message"),
    errorClose: document.getElementById("error-close"),
    badgeApartados: document.getElementById("badge-apartados"),
    badgePendientes: document.getElementById("badge-pendientes"),
    mbadgePendientes: document.getElementById("mbadge-pendientes"),
    stateReady: document.getElementById("state-ready"),
    stateActive: document.getElementById("state-active"),
    statePaid: document.getElementById("state-paid"),
    micBtn: document.getElementById("mic-btn"),
    voiceStatus: document.getElementById("voice-status"),
    transcriptBox: document.getElementById("transcript-box"),
    transcriptUser: document.getElementById("transcript-user"),
    transcriptAi: document.getElementById("transcript-ai"),
    textForm: document.getElementById("text-charge-form"),
    chargeInput: document.getElementById("charge-input"),
    textSubmitBtn: document.getElementById("text-submit-btn"),
    activeCategory: document.getElementById("active-category"),
    activeTipo: document.getElementById("active-tipo"),
    activeAmount: document.getElementById("active-amount"),
    activeConcept: document.getElementById("active-concept"),
    activeClient: document.getElementById("active-client"),
    activeQrImg: document.getElementById("active-qr-img"),
    activeQrPlaceholder: document.getElementById("active-qr-placeholder"),
    activeRef: document.getElementById("active-ref"),
    activeCountdown: document.getElementById("active-countdown"),
    cancelChargeBtn: document.getElementById("cancel-charge-btn"),
    newFromActiveBtn: document.getElementById("new-from-active-btn"),
    paidAmount: document.getElementById("paid-amount"),
    paidConcept: document.getElementById("paid-concept"),
    paidClient: document.getElementById("paid-client"),
    paidCategory: document.getElementById("paid-category"),
    paidRef: document.getElementById("paid-ref"),
    paidTxn: document.getElementById("paid-txn"),
    nextChargeBtn: document.getElementById("next-charge-btn"),
    ingresosDate: document.getElementById("ingresos-date"),
    kpiPagado: document.getElementById("kpi-pagado"),
    kpiPendiente: document.getElementById("kpi-pendiente"),
    kpiApartados: document.getElementById("kpi-apartados"),
    viewCategoryBars: document.getElementById("view-category-bars"),
    viewMovementsList: document.getElementById("view-movements-list"),
    viewApartadosList: document.getElementById("view-apartados-list"),
    viewPendientesList: document.getElementById("view-pendientes-list"),
    realtimeDock: document.getElementById("realtime-dock"),
    dockToggle: document.getElementById("dock-toggle"),
    dockTotal: document.getElementById("dock-total"),
    dockCount: document.getElementById("dock-count"),
    privacyBtn: document.getElementById("privacy-btn"),
    eyeOpenIcon: document.getElementById("eye-open-icon"),
    eyeClosedIcon: document.getElementById("eye-closed-icon"),
    sheetBackdrop: document.getElementById("sheet-backdrop"),
    bottomSheet: document.getElementById("bottom-sheet"),
    sheetClose: document.getElementById("sheet-close"),
    sheetDate: document.getElementById("sheet-date"),
    sheetKpiPagado: document.getElementById("sheet-kpi-pagado"),
    sheetKpiPendiente: document.getElementById("sheet-kpi-pendiente"),
    sheetKpiApartados: document.getElementById("sheet-kpi-apartados"),
    sheetCategoryBars: document.getElementById("sheet-category-bars"),
    clearFilterBtn: document.getElementById("clear-filter-btn"),
    sheetMovementsList: document.getElementById("sheet-movements-list"),
  };

  function formatMoney(value) {
    return new Intl.NumberFormat("es-MX", {
      style: "currency",
      currency: "MXN",
      minimumFractionDigits: 2,
    }).format(Number(value || 0));
  }

  function showError(title, message) {
    els.errorTitle.textContent = title;
    els.errorMessage.textContent = message;
    els.errorBanner.classList.remove("hidden");
  }

  function hideError() {
    els.errorBanner.classList.add("hidden");
  }

  function switchView(viewName) {
    state.currentView = viewName;
    document.querySelectorAll(".view").forEach((el) => el.classList.add("hidden"));
    const target = document.getElementById(`view-${viewName}`);
    if (target) target.classList.remove("hidden");

    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-view") === viewName);
    });
  }

  function showHarnessState(view) {
    els.stateReady.classList.toggle("hidden", view !== "ready");
    els.stateActive.classList.toggle("hidden", view !== "active");
    els.statePaid.classList.toggle("hidden", view !== "paid");
    if (view !== "active" && state.countdownTimer) {
      clearInterval(state.countdownTimer);
      state.countdownTimer = null;
    }
  }

  function startCountdown(seconds) {
    if (state.countdownTimer) clearInterval(state.countdownTimer);
    if (!seconds || seconds <= 0) {
      els.activeCountdown.textContent = "Sin expiración";
      return;
    }
    let remaining = seconds;
    const render = () => {
      const mins = Math.floor(remaining / 60);
      const secs = String(remaining % 60).padStart(2, "0");
      els.activeCountdown.textContent = `${mins}:${secs}`;
    };
    render();
    state.countdownTimer = setInterval(() => {
      remaining = Math.max(0, remaining - 1);
      render();
      if (remaining === 0) {
        clearInterval(state.countdownTimer);
        state.countdownTimer = null;
      }
    }, 1000);
  }

  function renderActiveCobro(cobro) {
    state.currentCobro = cobro;
    hideError();
    switchView("cobrar");
    els.activeCategory.textContent = cobro.categoria;
    els.activeTipo.classList.toggle("hidden", cobro.tipo !== "apartado");
    if (cobro.tipo === "apartado") {
      els.activeTipo.textContent = cobro.cita_fecha
        ? `Apartado · ${cobro.cita_fecha}`
        : "Apartado";
    }
    els.activeAmount.textContent = formatMoney(cobro.amount);
    els.activeConcept.textContent = cobro.concept;
    els.activeClient.textContent = cobro.cliente;
    els.activeRef.textContent = cobro.num_ref;

    if (cobro.qr_image_data_url) {
      els.activeQrImg.src = cobro.qr_image_data_url;
      els.activeQrImg.classList.remove("hidden");
      els.activeQrPlaceholder.classList.add("hidden");
    } else {
      els.activeQrImg.classList.add("hidden");
      els.activeQrPlaceholder.classList.remove("hidden");
    }

    startCountdown(cobro.expiration);
    showHarnessState("active");
  }

  function renderPaidCobro(cobro) {
    state.currentCobro = cobro;
    switchView("cobrar");
    els.paidAmount.textContent = formatMoney(cobro.amount);
    els.paidConcept.textContent = cobro.concept;
    els.paidClient.textContent = cobro.cliente;
    els.paidCategory.textContent = cobro.categoria;
    els.paidRef.textContent = cobro.num_ref;
    els.paidTxn.textContent = cobro.transaction_id || "Confirmado";
    showHarnessState("paid");
    els.realtimeDock.classList.add("bump");
    setTimeout(() => els.realtimeDock.classList.remove("bump"), 350);
  }

  function renderCategoryBarsInto(container, porCategoria) {
    container.innerHTML = "";
    porCategoria.forEach((cat) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cat-row" + (state.selectedCategory === cat.categoria ? " active" : "");
      btn.innerHTML = `
        <div class="cat-row-top">
          <span>${cat.categoria} <span class="mono" style="color:var(--slate-500);font-weight:500;">(${cat.conteo})</span></span>
          <span class="mono">${formatMoney(cat.total)} · ${cat.porcentaje}%</span>
        </div>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, cat.porcentaje)}%"></div></div>
      `;
      btn.addEventListener("click", () => {
        state.selectedCategory = state.selectedCategory === cat.categoria ? null : cat.categoria;
        renderAllPanels();
      });
      container.appendChild(btn);
    });
  }

  function renderMovementsInto(container, items, emptyText) {
    container.innerHTML = "";
    if (items.length === 0) {
      const empty = document.createElement("li");
      empty.className = "movement-item";
      empty.innerHTML = `<span class="movement-sub">${emptyText}</span>`;
      container.appendChild(empty);
      return;
    }

    items.forEach((m) => {
      const li = document.createElement("li");
      const isPending = m.estado === "pendiente";
      li.className = "movement-item" + (isPending ? " clickable" : "");
      const timeLabel = m.created_at
        ? new Date(m.created_at).toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" })
        : "";
      const tipoLabel = m.tipo === "apartado" ? ` · Apartado${m.cita_fecha ? ` (${m.cita_fecha})` : ""}` : "";
      li.innerHTML = `
        <div>
          <div class="movement-title">${m.concept}</div>
          <div class="movement-sub">${timeLabel} · ${m.cliente} · ${m.categoria}${tipoLabel}</div>
        </div>
        <div class="movement-right">
          <div class="movement-title mono">${formatMoney(m.amount)}</div>
          <span class="status-tag status-${m.estado}">${m.estado}</span>
        </div>
      `;
      if (isPending) {
        li.addEventListener("click", () => {
          openSheet(false);
          renderActiveCobro(m);
        });
      }
      container.appendChild(li);
    });
  }

  function updateNavBadges(r) {
    const setBadge = (el, count) => {
      if (!el) return;
      el.textContent = String(count);
      el.classList.toggle("hidden", count <= 0);
    };
    setBadge(els.badgeApartados, r.conteo_apartados);
    setBadge(els.badgePendientes, r.conteo_pendientes);
    setBadge(els.mbadgePendientes, r.conteo_pendientes);
  }

  function renderAllPanels() {
    const r = state.resumen;
    if (!r) return;

    els.dockTotal.textContent = state.privacyHidden ? "••••••" : formatMoney(r.total_pagado);
    els.dockCount.textContent = `${r.conteo_pagados} pagados · ${r.conteo_pendientes} pend.`;

    els.ingresosDate.textContent = r.fecha;
    els.sheetDate.textContent = r.fecha;
    els.kpiPagado.textContent = formatMoney(r.total_pagado);
    els.kpiPendiente.textContent = formatMoney(r.total_pendiente);
    els.kpiApartados.textContent = String(r.conteo_apartados);
    els.sheetKpiPagado.textContent = formatMoney(r.total_pagado);
    els.sheetKpiPendiente.textContent = formatMoney(r.total_pendiente);
    els.sheetKpiApartados.textContent = String(r.conteo_apartados);

    updateNavBadges(r);
    renderCategoryBarsInto(els.viewCategoryBars, r.por_categoria);
    renderCategoryBarsInto(els.sheetCategoryBars, r.por_categoria);
    els.clearFilterBtn.classList.toggle("hidden", !state.selectedCategory);

    document.querySelectorAll("#conceptos-filters .filter-pill").forEach((pill) => {
      const cat = pill.getAttribute("data-cat") || null;
      pill.classList.toggle("active", cat === state.selectedCategory);
    });

    const filteredConceptos = state.selectedCategory
      ? state.movimientos.filter((m) => m.categoria === state.selectedCategory)
      : state.movimientos;

    renderMovementsInto(
      els.sheetMovementsList,
      filteredConceptos,
      `Sin movimientos hoy${state.selectedCategory ? ` en ${state.selectedCategory}` : ""}.`
    );
    renderMovementsInto(
      els.viewMovementsList,
      filteredConceptos,
      `Sin movimientos hoy${state.selectedCategory ? ` en ${state.selectedCategory}` : ""}.`
    );
    renderMovementsInto(
      els.viewApartadosList,
      state.movimientos.filter((m) => m.tipo === "apartado"),
      "Sin apartados registrados hoy."
    );
    renderMovementsInto(
      els.viewPendientesList,
      state.movimientos.filter((m) => m.estado === "pendiente"),
      "No hay cobros pendientes."
    );
  }

  async function refreshData() {
    const [resumenResp, listResp] = await Promise.all([
      fetch("/api/resumen-dia"),
      fetch("/api/cobros"),
    ]);
    if (resumenResp.ok) state.resumen = await resumenResp.json();
    if (listResp.ok) state.movimientos = await listResp.json();
    renderAllPanels();
  }

  function updateSendButtonState() {
    els.textSubmitBtn.disabled = els.chargeInput.value.trim().length === 0;
  }

  async function submitTextCharge(text) {
    hideError();
    els.textSubmitBtn.disabled = true;
    try {
      const resp = await fetch("/api/cobros/texto", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        const detail = data.detail;
        const msg =
          typeof detail === "object"
            ? `${detail.error_type}: ${detail.message}`
            : String(detail || "Error al generar QR");
        showError("Error en API de Pey / CobraVoz", msg);
        return;
      }
      renderActiveCobro(data);
      await refreshData();
      els.chargeInput.value = "";
    } catch (err) {
      showError("Error de red", String(err.message || err));
    } finally {
      updateSendButtonState();
    }
  }

  function openSheet(open) {
    els.bottomSheet.classList.toggle("hidden", !open);
    els.sheetBackdrop.classList.toggle("hidden", !open);
    els.dockToggle.setAttribute("aria-expanded", String(open));
  }

  function connectEventsWs() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/events`);
    state.eventsWs = ws;

    ws.onopen = () => {};

    ws.onmessage = async (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "resumen_updated") {
          state.resumen = msg.payload;
          renderAllPanels();
        } else if (msg.type === "cobro_created") {
          renderActiveCobro(msg.payload);
          await refreshData();
        } else if (msg.type === "cobro_paid") {
          if (state.currentCobro && state.currentCobro.id === msg.payload.id) {
            renderPaidCobro(msg.payload);
          }
          await refreshData();
        } else if (msg.type === "cobro_updated") {
          await refreshData();
        } else if (msg.type === "pey_error") {
          showError(msg.payload.error_type || "Error Pey", msg.payload.message);
        }
      } catch (_) {}
    };

    ws.onclose = () => {
      setTimeout(connectEventsWs, 2500);
    };
  }

  // Navigation & Sidebar
  els.sidebarToggle.addEventListener("click", () => {
    els.sidebar.classList.toggle("expanded");
  });

  [els.sidebarBrand, els.goHomeBtn].forEach((btn) => {
    btn.addEventListener("click", () => switchView("cobrar"));
  });

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.getAttribute("data-view")));
  });

  document.querySelectorAll("#conceptos-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const cat = pill.getAttribute("data-cat") || null;
      state.selectedCategory = cat;
      renderAllPanels();
    });
  });

  // Charge form & harness states
  els.chargeInput.addEventListener("input", updateSendButtonState);
  els.errorClose.addEventListener("click", hideError);

  els.textForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = els.chargeInput.value.trim();
    if (text) submitTextCharge(text);
  });

  els.cancelChargeBtn.addEventListener("click", async () => {
    if (!state.currentCobro) return;
    await fetch(`/api/cobros/${state.currentCobro.id}/cancelar`, { method: "POST" });
    state.currentCobro = null;
    showHarnessState("ready");
    await refreshData();
  });

  els.newFromActiveBtn.addEventListener("click", () => showHarnessState("ready"));
  els.nextChargeBtn.addEventListener("click", () => {
    state.currentCobro = null;
    showHarnessState("ready");
  });

  // Bottom Dock & Sheet
  els.dockToggle.addEventListener("click", () => {
    const isOpen = !els.bottomSheet.classList.contains("hidden");
    openSheet(!isOpen);
  });
  els.sheetClose.addEventListener("click", () => openSheet(false));
  els.sheetBackdrop.addEventListener("click", () => openSheet(false));

  els.clearFilterBtn.addEventListener("click", () => {
    state.selectedCategory = null;
    renderAllPanels();
  });

  els.privacyBtn.addEventListener("click", () => {
    state.privacyHidden = !state.privacyHidden;
    els.eyeOpenIcon.classList.toggle("hidden", state.privacyHidden);
    els.eyeClosedIcon.classList.toggle("hidden", !state.privacyHidden);
    renderAllPanels();
  });

  // Gemini Live Mic
  els.micBtn.addEventListener("click", async () => {
    if (window.CobraVoiceClient.isActive()) {
      await window.CobraVoiceClient.stop();
      els.micBtn.classList.remove("listening");
      els.voiceStatus.classList.add("hidden");
      return;
    }

    hideError();
    els.micBtn.classList.add("listening");
    els.voiceStatus.textContent = "Conectando con CobraVoz…";
    els.voiceStatus.classList.remove("hidden");

    await window.CobraVoiceClient.start({
      onReady: () => {
        els.voiceStatus.textContent = "Escuchando… dicta tu cobro";
      },
      onTranscriptUser: (text) => {
        els.transcriptBox.classList.remove("hidden");
        els.transcriptUser.textContent = `Tú: ${text}`;
      },
      onTranscriptAi: (text) => {
        els.transcriptBox.classList.remove("hidden");
        els.transcriptAi.textContent = `CobraVoz: ${text}`;
      },
      onError: (msg) => {
        showError("Voz (CobraVoz)", msg);
      },
      onStopped: () => {
        els.micBtn.classList.remove("listening");
        els.voiceStatus.classList.add("hidden");
      },
    });
  });

  let deferredInstallPrompt = null;

  function setInstallAvailable(available) {
    if (els.installAppBtn) {
      els.installAppBtn.classList.toggle("hidden", !available);
    }
    if (els.headerLeft) {
      els.headerLeft.classList.toggle("show-install", available);
    }
  }

  function syncPlaceholder() {
    if (!els.chargeInput) return;
    const isMobile = window.matchMedia("(max-width: 639px)").matches;
    els.chargeInput.placeholder = isMobile
      ? "Dicta o escribe tu cobro..."
      : "Dime qué cobrar (ej. cobra $250 a Ana por tinte)...";
  }

  function setupPwa() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    const isInstalled =
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true;
    if (isInstalled) {
      setInstallAvailable(false);
      return;
    }
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredInstallPrompt = event;
      setInstallAvailable(true);
    });
    window.addEventListener("appinstalled", () => {
      deferredInstallPrompt = null;
      setInstallAvailable(false);
    });
    if (els.installAppBtn) {
      els.installAppBtn.addEventListener("click", async () => {
        if (!deferredInstallPrompt) return;
        deferredInstallPrompt.prompt();
        const choice = await deferredInstallPrompt.userChoice.catch(() => null);
        deferredInstallPrompt = null;
        if (choice && choice.outcome === "accepted") {
          setInstallAvailable(false);
        } else {
          setInstallAvailable(false);
        }
      });
    }
  }

  async function init() {
    syncPlaceholder();
    window.matchMedia("(max-width: 639px)").addEventListener("change", syncPlaceholder);
    setupPwa();
    setTimeout(() => {
      if (els.splash) {
        els.splash.classList.add("fade-out");
        setTimeout(() => els.splash.remove(), 260);
      }
    }, 3000);

    await refreshData();
    connectEventsWs();
  }

  init();
})();
