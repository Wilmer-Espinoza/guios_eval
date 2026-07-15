(() => {
  "use strict";

  const closeDropdowns = (except = null) => {
    document.querySelectorAll("[data-dropdown]").forEach((dropdown) => {
      if (dropdown === except) return;
      dropdown.querySelector("[data-dropdown-panel]")?.classList.remove("is-open");
      dropdown.querySelector("[data-dropdown-trigger]")?.setAttribute("aria-expanded", "false");
    });
  };

  document.querySelectorAll("[data-dropdown]").forEach((dropdown) => {
    const trigger = dropdown.querySelector("[data-dropdown-trigger]");
    const panel = dropdown.querySelector("[data-dropdown-panel]");
    trigger?.addEventListener("click", (event) => {
      event.stopPropagation();
      const willOpen = !panel.classList.contains("is-open");
      closeDropdowns(dropdown);
      panel.classList.toggle("is-open", willOpen);
      trigger.setAttribute("aria-expanded", String(willOpen));
    });
  });

  document.addEventListener("click", () => closeDropdowns());
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeDropdowns();
  });

  const sidebar = document.querySelector("#sidebar");
  const backdrop = document.querySelector("#sidebar-backdrop");
  const openSidebar = () => {
    sidebar?.classList.remove("-translate-x-full");
    backdrop?.classList.remove("hidden");
  };
  const closeSidebar = () => {
    sidebar?.classList.add("-translate-x-full");
    backdrop?.classList.add("hidden");
  };
  document.querySelector("[data-sidebar-open]")?.addEventListener("click", openSidebar);
  document.querySelectorAll("[data-sidebar-close]").forEach((button) => button.addEventListener("click", closeSidebar));

  const showToast = (message) => {
    const container = document.querySelector("#toast-container");
    if (!container || !message) return;
    const toast = document.createElement("div");
    toast.className = "pointer-events-auto max-w-sm translate-y-2 rounded-xl bg-guios-navy px-4 py-3 text-sm font-medium text-white opacity-0 shadow-dropdown transition";
    toast.textContent = message;
    container.appendChild(toast);
    requestAnimationFrame(() => toast.classList.remove("translate-y-2", "opacity-0"));
    window.setTimeout(() => {
      toast.classList.add("translate-y-2", "opacity-0");
      window.setTimeout(() => toast.remove(), 200);
    }, 2800);
  };

  document.querySelectorAll("[data-toast]").forEach((element) => {
    element.addEventListener("click", () => showToast(element.dataset.toast));
  });
  document.querySelectorAll("[data-dismiss-message]").forEach((button) => {
    button.addEventListener("click", () => button.closest("[data-flash-message]")?.remove());
  });

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  const aiPanels = Array.from(document.querySelectorAll("[data-ai-panel]"));
  const readPanelState = (key) => {
    if (!key) return null;
    try { return window.localStorage.getItem(key); } catch (_) { return null; }
  };
  const storePanelState = (key, expanded) => {
    if (!key) return;
    try { window.localStorage.setItem(key, String(expanded)); } catch (_) { /* Storage is optional. */ }
  };
  const updateAIToggle = (button, expanded) => {
    button.setAttribute("aria-expanded", String(expanded));
    const label = button.querySelector("[data-ai-toggle-label]");
    if (label) label.textContent = expanded
      ? (button.dataset.labelClose || "Ocultar")
      : (button.dataset.labelOpen || "Mostrar");
  };
  const panelToggles = (panel) => {
    const toggles = Array.from(panel.querySelectorAll("[data-ai-toggle]"));
    if (panel.id) {
      document.querySelectorAll("[data-ai-toggle-external]").forEach((button) => {
        if (button.dataset.aiToggleExternal === panel.id) toggles.push(button);
      });
    }
    return toggles;
  };
  const setAIPanelState = (panel, expanded, persist = true) => {
    if (!panel) return;
    if (expanded && panel.dataset.aiGroup) {
      aiPanels.forEach((other) => {
        if (other !== panel && other.dataset.aiGroup === panel.dataset.aiGroup) {
          other.dataset.aiExpanded = "false";
          panelToggles(other).forEach((button) => updateAIToggle(button, false));
          storePanelState(other.dataset.aiStorageKey, false);
        }
      });
    }
    panel.dataset.aiExpanded = String(expanded);
    panelToggles(panel).forEach((button) => updateAIToggle(button, expanded));
    if (persist) storePanelState(panel.dataset.aiStorageKey, expanded);
  };

  aiPanels.forEach((panel) => {
    const stored = readPanelState(panel.dataset.aiStorageKey);
    const sourceRow = panel.closest("[data-ai-expansion-row]")?.previousElementSibling;
    const generatedTarget = sourceRow?.id && window.location.hash === `#${sourceRow.id}`;
    const expanded = generatedTarget || (stored === null ? !panel.dataset.aiGroup : stored === "true");
    setAIPanelState(panel, expanded, false);
  });
  document.querySelectorAll("[data-ai-toggle], [data-ai-toggle-external]").forEach((button) => {
    button.addEventListener("click", () => {
      const panel = button.dataset.aiToggleExternal
        ? document.getElementById(button.dataset.aiToggleExternal)
        : button.closest("[data-ai-panel]");
      setAIPanelState(panel, panel?.dataset.aiExpanded !== "true");
    });
  });
  document.querySelectorAll("[data-ai-regenerate]").forEach((control) => {
    const prepareOpenState = () => storePanelState(control.dataset.aiTargetKey, true);
    if (control.tagName === "FORM") control.addEventListener("submit", prepareOpenState);
    else control.addEventListener("click", prepareOpenState);
  });

  const factorAutosaveForm = document.querySelector("[data-factor-autosave-form]");
  if (factorAutosaveForm) {
    const status = factorAutosaveForm.querySelector("[data-autosave-status]");
    const statusLabel = factorAutosaveForm.querySelector("[data-autosave-label]");
    const csrfToken = factorAutosaveForm.querySelector("[name=csrfmiddlewaretoken]")?.value;
    const continueButton = factorAutosaveForm.querySelector("[data-continue-button]");

    const setSaveStatus = (state, label) => {
      if (!status || !statusLabel) return;
      status.classList.remove("is-saving", "is-saved", "is-error");
      status.classList.add(`is-${state}`);
      statusLabel.textContent = label;
    };

    const updateFactorRow = (payload) => {
      document.querySelectorAll("[data-completed-count]").forEach((element) => {
        element.textContent = payload.evaluated_count;
      });
      document.querySelectorAll("[data-progress-label]").forEach((element) => {
        element.textContent = payload.progress_label;
      });
      const row = factorAutosaveForm.querySelector(
        `[data-factor-row="${payload.evaluation_factor_id}"]`
      );
      if (!row) return;
      const relative = row.querySelector("[data-relative-badge]");
      const relevance = row.querySelector("[data-relevance-badge]");
      const scope = row.querySelector("[data-scope-badge]");
      if (relative) {
        relative.className = payload.importancia_relativa_badge_class;
        relative.textContent = payload.importancia_relativa_label;
      }
      if (relevance) {
        relevance.className = payload.estado_badge_class;
        relevance.textContent = payload.estado_label;
      }
      if (scope) {
        scope.className = payload.alcance_badge_class;
        const scopeLabel = scope.matches("[data-scope-label]")
          ? scope
          : scope.querySelector("[data-scope-label]");
        if (scopeLabel) scopeLabel.textContent = payload.alcance_label;
      }
      if (continueButton) {
        continueButton.disabled = !payload.can_continue;
        continueButton.title = payload.can_continue
          ? ""
          : "Completa todos los factores antes de continuar";
      }
    };

    const setControlTone = (control) => {
      const tone = control.value || "pending";
      control.dataset.tone = tone;
      const wrapper = control.closest(".decision-select-wrap");
      if (wrapper) wrapper.dataset.tone = tone;
    };

    const saveFactor = async (row) => {
      const factorId = row?.dataset.factorRow;
      const decision = row?.querySelector("[data-factor-autosave]");
      if (!factorId || !csrfToken) {
        setSaveStatus("error", "Error al guardar");
        showToast("No se pudo preparar el guardado seguro. Recarga la página.");
        return;
      }
      decision.disabled = true;
      setSaveStatus("saving", "Guardando…");
      const data = new FormData();
      data.set("evaluation_factor_id", factorId);
      data.set("importancia_decisor", decision.value);
      const basePath = window.location.pathname.endsWith("/")
        ? window.location.pathname
        : `${window.location.pathname}/`;
      const autosaveUrl = `${basePath}${factorId}/autosave/`;
      try {
        const response = await fetch(autosaveUrl, {
          method: "POST",
          body: data,
          headers: {
            "X-CSRFToken": csrfToken,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
          },
          credentials: "same-origin",
          redirect: "error",
        });
        const contentType = response.headers.get("content-type") || "";
        const isJson = contentType.includes("application/json");
        if (!response.ok) {
          const errorPayload = isJson ? await response.json() : null;
          throw new Error(errorPayload?.message || `No se pudo guardar (${response.status}).`);
        }
        if (!isJson) throw new Error("El servidor no devolvió una respuesta JSON válida.");
        const payload = await response.json();
        if (!payload.success) throw new Error(payload.message || "No se pudo guardar el cambio.");
        decision.value = payload.importancia_decisor_value === null
          ? ""
          : String(payload.importancia_decisor_value);
        decision.dataset.lastSaved = decision.value;
        setControlTone(decision);
        updateFactorRow(payload);
        setSaveStatus("saved", "Guardado");
        if (payload.downstream_invalidated) showToast(payload.message);
      } catch (error) {
        decision.value = decision.dataset.lastSaved || "";
        setControlTone(decision);
        row?.classList.add("autosave-row-error");
        window.setTimeout(() => row?.classList.remove("autosave-row-error"), 2200);
        setSaveStatus("error", "Error al guardar");
        showToast(error.message || "No se pudo guardar el cambio. Inténtalo nuevamente.");
      } finally {
        decision.disabled = false;
      }
    };

    factorAutosaveForm.querySelectorAll("[data-factor-autosave]").forEach((control) => {
        control.dataset.lastSaved = control.value;
        control.addEventListener("change", () => {
          const row = control.closest("[data-factor-row]");
          setControlTone(control);
          setSaveStatus("saving", "Guardando…");
          window.clearTimeout(row.autosaveTimer);
          row.autosaveTimer = window.setTimeout(() => saveFactor(row), 180);
        });
    });
  }

  const subfactorAutosaveForm = document.querySelector("[data-subfactor-autosave-form]");
  if (subfactorAutosaveForm) {
    const status = subfactorAutosaveForm.querySelector("[data-subfactor-autosave-status]");
    const statusLabel = subfactorAutosaveForm.querySelector("[data-subfactor-autosave-label]");
    const csrfToken = subfactorAutosaveForm.querySelector("[name=csrfmiddlewaretoken]")?.value;
    const resultButton = subfactorAutosaveForm.querySelector("[data-view-result-button]");
    const activeSaves = new Set();

    const setSubfactorSaveStatus = (state, label) => {
      if (!status || !statusLabel) return;
      status.classList.remove("is-saving", "is-saved", "is-error");
      status.classList.add(`is-${state}`);
      statusLabel.textContent = label;
    };

    const updateSubfactorInterface = (payload) => {
      const row = subfactorAutosaveForm.querySelector(
        `[data-subfactor-row="${payload.evaluation_subfactor_id}"]`
      );
      if (row) {
        const weightValue = row.querySelector("[data-subfactor-weight-value]");
        const weightScale = row.querySelector("[data-subfactor-weight-scale]");
        const weightBar = row.querySelector("[data-subfactor-weight-bar]");
        const state = row.querySelector("[data-subfactor-status]");
        if (weightValue) {
          weightValue.textContent = payload.ponderacion_label;
          weightValue.classList.remove("text-slate-400");
          weightValue.classList.add("text-guios-navy");
        }
        weightScale?.classList.toggle("hidden", payload.ponderacion === null);
        if (weightBar) weightBar.style.width = `${payload.ponderacion_percent}%`;
        if (state) {
          state.className = payload.estado_badge_class;
          state.textContent = payload.estado_label;
        }
      }

      const factorItem = document.querySelector(
        `[data-factor-progress="${payload.evaluation_factor_id}"]`
      );
      if (factorItem) {
        const factorBar = factorItem.querySelector("[data-factor-progress-bar]");
        const factorLabel = factorItem.querySelector("[data-factor-progress-label]");
        const factorIcon = factorItem.querySelector("[data-factor-complete-icon]");
        if (factorBar) factorBar.style.width = `${payload.factor_progress_percent}%`;
        if (factorLabel) {
          factorLabel.textContent = `${payload.factor_completed_count} / ${payload.factor_total_count} evaluados`;
        }
        factorIcon?.classList.toggle(
          "hidden",
          payload.factor_completed_count !== payload.factor_total_count
        );
      }

      document.querySelectorAll("[data-global-progress-label]").forEach((element) => {
        element.textContent = `${payload.global_completed_count} de ${payload.global_total_count} subfactores completados`;
      });
      document.querySelectorAll("[data-global-progress-percent]").forEach((element) => {
        element.textContent = `${payload.global_progress_percent}%`;
      });
      document.querySelectorAll("[data-global-progress-bar]").forEach((element) => {
        element.style.width = `${payload.global_progress_percent}%`;
      });
      if (resultButton) {
        resultButton.disabled = !payload.can_view_result;
        resultButton.title = payload.can_view_result
          ? ""
          : "Completa todos los subfactores para continuar";
      }
    };

    const restoreComplianceSelection = (group) => {
      const lastSaved = group?.dataset.lastSaved || "";
      group?.querySelectorAll("[data-subfactor-autosave]").forEach((input) => {
        input.checked = input.value === lastSaved;
      });
    };

    const saveSubfactor = async (row, selectedControl) => {
      const subfactorId = row?.dataset.subfactorRow;
      const group = selectedControl?.closest("[data-compliance-group]");
      const controls = group?.querySelectorAll("[data-subfactor-autosave]") || [];
      if (!subfactorId || !csrfToken || !group) {
        restoreComplianceSelection(group);
        setSubfactorSaveStatus("error", "Error al guardar");
        showToast("No se pudo preparar el guardado seguro. Recarga la página.");
        return false;
      }

      controls.forEach((control) => { control.disabled = true; });
      setSubfactorSaveStatus("saving", "Guardando…");
      const data = new FormData();
      data.set("evaluation_subfactor_id", subfactorId);
      data.set("nivel_cumplimiento", selectedControl.value);
      const basePath = window.location.pathname.endsWith("/")
        ? window.location.pathname
        : `${window.location.pathname}/`;
      const autosaveUrl = `${basePath}${subfactorId}/autosave/`;

      try {
        const response = await fetch(autosaveUrl, {
          method: "POST",
          body: data,
          headers: {
            "X-CSRFToken": csrfToken,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
          },
          credentials: "same-origin",
          redirect: "error",
        });
        const contentType = response.headers.get("content-type") || "";
        const isJson = contentType.includes("application/json");
        if (!response.ok) {
          const errorPayload = isJson ? await response.json() : null;
          throw new Error(errorPayload?.message || `No se pudo guardar (${response.status}).`);
        }
        if (!isJson) throw new Error("El servidor no devolvió una respuesta JSON válida.");
        const payload = await response.json();
        if (!payload.success) throw new Error(payload.message || "No se pudo guardar el cambio.");

        selectedControl.checked = true;
        group.dataset.lastSaved = String(payload.nivel_cumplimiento_value);
        updateSubfactorInterface(payload);
        setSubfactorSaveStatus("saved", "Guardado");
        if (payload.downstream_invalidated) showToast(payload.message);
        return true;
      } catch (error) {
        restoreComplianceSelection(group);
        row?.classList.add("autosave-row-error");
        window.setTimeout(() => row?.classList.remove("autosave-row-error"), 2200);
        setSubfactorSaveStatus("error", "Error al guardar");
        showToast(error.message || "No se pudo guardar el cambio. Inténtalo nuevamente.");
        return false;
      } finally {
        controls.forEach((control) => { control.disabled = false; });
      }
    };

    subfactorAutosaveForm.querySelectorAll("[data-subfactor-autosave]").forEach((control) => {
      control.addEventListener("change", () => {
        const row = control.closest("[data-subfactor-row]");
        const saveTask = saveSubfactor(row, control);
        activeSaves.add(saveTask);
        saveTask.finally(() => activeSaves.delete(saveTask));
      });
    });

    document.querySelectorAll("[data-factor-nav-link]").forEach((link) => {
      link.addEventListener("click", (event) => {
        if (!activeSaves.size) return;
        event.preventDefault();
        const pendingSaves = Array.from(activeSaves);
        Promise.all(pendingSaves).then((results) => {
          if (results.every(Boolean)) window.location.assign(link.href);
        });
      });
    });
  }
})();
