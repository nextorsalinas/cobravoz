/**
 * CobraVoz Orchestrator UI + Citas + Pendientes/Adelantos + Real-Time Dock.
 */
(() => {
  const state = {
    currentView: "cobravoz",
    currentCobro: null,
    resumen: null,
    movimientos: [],
    citas: [],
    selectedCategory: null,
    citaFilter: "todas",
    pendientesTab: "por_cobrar",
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
    badgeCitas: document.getElementById("badge-citas"),
    mbadgeCitas: document.getElementById("mbadge-citas"),
    badgePendientes: document.getElementById("badge-pendientes"),
    mbadgePendientes: document.getElementById("mbadge-pendientes"),
    stateReady: document.getElementById("state-ready"),
    stateActive: document.getElementById("state-active"),
    statePaid: document.getElementById("state-paid"),
    stateCitaOk: document.getElementById("state-cita-ok"),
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
    citaOkServicio: document.getElementById("cita-ok-servicio"),
    citaOkCliente: document.getElementById("cita-ok-cliente"),
    citaOkFecha: document.getElementById("cita-ok-fecha"),
    citaOkCat: document.getElementById("cita-ok-cat"),
    citaOkEstado: document.getElementById("cita-ok-estado"),
    goCitasBtn: document.getElementById("go-citas-btn"),
    doneCitaBtn: document.getElementById("done-cita-btn"),
    ingresosDate: document.getElementById("ingresos-date"),
    kpiPagado: document.getElementById("kpi-pagado"),
    kpiPendiente: document.getElementById("kpi-pendiente"),
    kpiAdelantos: document.getElementById("kpi-adelantos"),
    viewCategoryBars: document.getElementById("view-category-bars"),
    viewMovementsList: document.getElementById("view-movements-list"),
    viewCitasList: document.getElementById("view-citas-list"),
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
    sheetKpiAdelantos: document.getElementById("sheet-kpi-adelantos"),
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
    els.stateCitaOk.classList.toggle("hidden", view !== "cita");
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
    switchView("cobravoz");
    els.activeCategory.textContent = cobro.categoria;
    els.activeTipo.classList.toggle("hidden", cobro.tipo !== "adelanto");
    if (cobro.tipo === "adelanto") {
      els.activeTipo.textContent = cobro.cita_fecha
        ? `Adelanto · ${cobro.cita_fecha}`
        : "Adelanto";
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
    switchView("cobravoz");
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

  function renderCitaScheduled(cita) {
    hideError();
    switchView("cobravoz");
    els.citaOkServicio.textContent = cita.servicio;
    els.citaOkCliente.textContent = cita.cliente;
    els.citaOkFecha.textContent = cita.fecha_hora;
    els.citaOkCat.textContent = cita.categoria;
    els.citaOkEstado.textContent = cita.estado === "confirmada" ? "Confirmada" : "Agendada";
    showHarnessState("cita");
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
      const tipoLabel = m.tipo === "adelanto" ? ` · Adelanto${m.cita_fecha ? ` (${m.cita_fecha})` : ""}` : "";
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

  function citaStatusBadge(cita) {
    if (cita.estado === "confirmada") {
      return {
        cls: "status-pagado",
        label: cita.adelanto_monto ? `Confirmada · Adelanto ${formatMoney(cita.adelanto_monto)}` : "Confirmada",
      };
    }
    if (cita.estado === "pendiente_adelanto") {
      return {
        cls: "status-pendiente",
        label: cita.adelanto_monto ? `Esperando adelanto ${formatMoney(cita.adelanto_monto)}` : "Esperando adelanto",
      };
    }
    if (cita.estado === "agendada") return { cls: "status-pagado", label: "Agendada" };
    if (cita.estado === "completada") return { cls: "status-cancelado", label: "Completada" };
    return { cls: "status-cancelado", label: "Cancelada" };
  }

  async function updateCitaEstado(citaId, estado) {
    const resp = await fetch(`/api/citas/${citaId}/estado`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ estado }),
    });
    if (resp.ok) await refreshData();
  }

  function renderCitasList() {
    const container = els.viewCitasList;
    if (!container) return;
    container.innerHTML = "";

    const items =
      state.citaFilter === "todas"
        ? state.citas
        : state.citas.filter((c) => c.estado === state.citaFilter);

    if (items.length === 0) {
      const empty = document.createElement("li");
      empty.className = "movement-item";
      empty.innerHTML = `<span class="movement-sub">Sin citas registradas todavía.</span>`;
      container.appendChild(empty);
      return;
    }

    items.forEach((cita) => {
      const li = document.createElement("li");
      li.className = "movement-item";
      const badge = citaStatusBadge(cita);

      const left = document.createElement("div");
      left.innerHTML = `
        <div class="movement-title">${cita.servicio} · ${cita.cliente}</div>
        <div class="movement-sub">${cita.fecha_hora} · ${cita.categoria}</div>
      `;

      const right = document.createElement("div");
      right.className = "movement-right";
      right.innerHTML = `<span class="status-tag ${badge.cls}">${badge.label}</span>`;

      const actions = document.createElement("div");
      actions.className = "cita-actions";

      if (cita.estado === "pendiente_adelanto" && cita.cobro_id) {
        const linkedCobro = state.movimientos.find((m) => m.id === cita.cobro_id && m.estado === "pendiente");
        if (linkedCobro) {
          const qrBtn = document.createElement("button");
          qrBtn.type = "button";
          qrBtn.className = "mini-btn mini-btn-brand";
          qrBtn.textContent = "Ver QR";
          qrBtn.addEventListener("click", () => renderActiveCobro(linkedCobro));
          actions.appendChild(qrBtn);
        }
      }

      if (cita.estado !== "completada" && cita.estado !== "cancelada") {
        const chargeBtn = document.createElement("button");
        chargeBtn.type = "button";
        chargeBtn.className = "mini-btn";
        chargeBtn.textContent = "Cobrar";
        chargeBtn.addEventListener("click", () => {
          switchView("cobravoz");
          showHarnessState("ready");
          els.chargeInput.value = `Cobra a ${cita.cliente} por ${cita.servicio} `;
          updateSendButtonState();
          els.chargeInput.focus();
        });
        actions.appendChild(chargeBtn);

        const doneBtn = document.createElement("button");
        doneBtn.type = "button";
        doneBtn.className = "mini-btn";
        doneBtn.textContent = "Completar";
        doneBtn.addEventListener("click", () => updateCitaEstado(cita.id, "completada"));
        actions.appendChild(doneBtn);

        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "mini-btn mini-btn-danger";
        cancelBtn.textContent = "Cancelar";
        cancelBtn.addEventListener("click", () => updateCitaEstado(cita.id, "cancelada"));
        actions.appendChild(cancelBtn);
      }

      right.appendChild(actions);
      li.appendChild(left);
      li.appendChild(right);
      container.appendChild(li);
    });
  }

  function updateNavBadges(r) {
    const setBadge = (el, count) => {
      if (!el) return;
      el.textContent = String(count);
      el.classList.toggle("hidden", count <= 0);
    };
    setBadge(els.badgeCitas, r.conteo_citas || 0);
    setBadge(els.mbadgeCitas, r.conteo_citas || 0);
    setBadge(els.badgePendientes, r.conteo_pendientes || 0);
    setBadge(els.mbadgePendientes, r.conteo_pendientes || 0);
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
    els.kpiAdelantos.textContent = String(r.conteo_adelantos);
    els.sheetKpiPagado.textContent = formatMoney(r.total_pagado);
    els.sheetKpiPendiente.textContent = formatMoney(r.total_pendiente);
    els.sheetKpiAdelantos.textContent = String(r.conteo_adelantos);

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

    const pendientesItems =
      state.pendientesTab === "adelantos"
        ? state.movimientos.filter((m) => m.tipo === "adelanto")
        : state.movimientos.filter((m) => m.estado === "pendiente");
    const pendEmpty =
      state.pendientesTab === "adelantos"
        ? "Sin adelantos registrados hoy."
        : "No hay cobros pendientes.";
    renderMovementsInto(els.viewPendientesList, pendientesItems, pendEmpty);

    renderCitasList();
  }

  async function refreshData() {
    const [resumenResp, listResp, citasResp] = await Promise.all([
      fetch("/api/resumen-dia"),
      fetch("/api/cobros"),
      fetch("/api/citas"),
    ]);
    if (resumenResp.ok) state.resumen = await resumenResp.json();
    if (listResp.ok) state.movimientos = await listResp.json();
    if (citasResp.ok) state.citas = await citasResp.json();
    renderAllPanels();
  }

  function updateSendButtonState() {
    els.textSubmitBtn.disabled = els.chargeInput.value.trim().length === 0;
  }

  async function submitOrchestratorText(text) {
    hideError();
    els.textSubmitBtn.disabled = true;
    try {
      const resp = await fetch("/api/orquestar", {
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
            : String(detail || "Error al procesar la solicitud");
        showError("Error en API de Pey / CobraVoz", msg);
        return;
      }

      if (data.cobro) {
        renderActiveCobro(data.cobro);
      } else if (data.cita) {
        renderCitaScheduled(data.cita);
      }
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
        } else if (msg.type === "cita_created") {
          if (!msg.payload.codi_qr_id) {
            renderCitaScheduled(msg.payload);
          }
          await refreshData();
        } else if (msg.type === "cobro_updated" || msg.type === "cita_updated") {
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

  // Navigation & Filters
  els.sidebarToggle.addEventListener("click", () => {
    els.sidebar.classList.toggle("expanded");
  });

  [els.sidebarBrand, els.goHomeBtn].forEach((btn) => {
    btn.addEventListener("click", () => switchView("cobravoz"));
  });

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.getAttribute("data-view")));
  });

  document.querySelectorAll("#conceptos-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.selectedCategory = pill.getAttribute("data-cat") || null;
      renderAllPanels();
    });
  });

  document.querySelectorAll("#citas-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.citaFilter = pill.getAttribute("data-cita-filter") || "todas";
      document
        .querySelectorAll("#citas-filters .filter-pill")
        .forEach((p) => p.classList.toggle("active", p === pill));
      renderCitasList();
    });
  });

  document.querySelectorAll("#pendientes-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.pendientesTab = pill.getAttribute("data-pend-tab") || "por_cobrar";
      document
        .querySelectorAll("#pendientes-filters .filter-pill")
        .forEach((p) => p.classList.toggle("active", p === pill));
      renderAllPanels();
    });
  });

  // Orchestrator & Harness States
  els.chargeInput.addEventListener("input", updateSendButtonState);
  els.errorClose.addEventListener("click", hideError);

  els.textForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = els.chargeInput.value.trim();
    if (text) submitOrchestratorText(text);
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
  els.doneCitaBtn.addEventListener("click", () => showHarnessState("ready"));
  els.goCitasBtn.addEventListener("click", () => {
    showHarnessState("ready");
    switchView("citas");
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

  // CobraVoz Live Mic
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
        els.voiceStatus.textContent = "Escuchando… dicta un cobro o cita";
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
      ? "Cobra o agenda una cita..."
      : "Cobra o agenda una cita (ej. cita a Laura sábado 11am, adelanto $100)...";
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
        await deferredInstallPrompt.userChoice.catch(() => null);
        deferredInstallPrompt = null;
        setInstallAvailable(false);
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
