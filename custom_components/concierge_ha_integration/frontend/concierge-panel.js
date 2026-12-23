/* Concierge panel: native HA cards and a dependency-free monthly chart. */
const PERIODS = [3, 6, 12, 24];
const PERIOD_KEY = "concierge.panel.months";
const SERVICE_NAMES = {
  water: { en: "Water", es: "Agua", de: "Wasser", fr: "Eau", pt: "Água" },
  electricity: { en: "Electricity", es: "Electricidad", de: "Strom", fr: "Électricité", pt: "Eletricidade" },
  gas: { en: "Gas", es: "Gas", de: "Gas", fr: "Gaz", pt: "Gás" },
  telecom: { en: "Telecom", es: "Telecomunicaciones", de: "Telekommunikation", fr: "Télécommunications", pt: "Telecomunicações" },
  common_expenses: { en: "Common Expenses", es: "Gastos comunes", de: "Gemeinschaftskosten", fr: "Charges communes", pt: "Despesas comuns" },
  hot_water: { en: "Hot Water", es: "Agua caliente", de: "Warmwasser", fr: "Eau chaude", pt: "Água quente" },
};
const UI = {
  en: {
    settings: "Settings", address: "Household address", customerNumber: "Customer / account number",
    save: "Save", saved: "Saved. The integration is reloading.", loading: "Loading settings…",
    saveFirst: "Save this customer number before rescanning.",
    settingsHelp: "Leave a customer number empty to accept all accounts. Save changes before starting a rescan.",
    detectedNumber: number => `Detected on the current bill: ${number}. Verify that it belongs to this address.`,
    rescan: "Rescan this service", rescanHelp: "Re-analyze saved PDFs and check all INBOX messages. Only missing PDFs are downloaded. Existing valid history is preserved if some documents cannot be read.",
    rescanStates: { queued: "Queued", running: "Rescanning…", complete: "Rescan complete", partial: "Rescan finished with incomplete results. Some files or messages could not be read.", empty: "No matching bills found. Existing data was kept.", failed: "Rescan failed. Existing data was kept.", cancelled: "Rescan interrupted" },
    rescanSummary: (bills, files) => `${bills} bill dates read; ${files} saved PDFs checked.`,
    adminOnly: "Only administrators can view or change these settings.",
    settingsError: "Could not complete the action. Check the connection and wait for any active rescan to finish before saving settings.",
    includesHotWater: "These amounts include hot water, which is also shown separately.",
    heading: "Monthly costs", period: "Chart period", months: n => `${n} months`,
    total: "Period total", average: "Monthly average", latest: "Latest amount", missing: "No data",
    coverage: (known, n) => `${known} of ${n} months with data`,
    description: "Amounts are grouped by the month each bill was issued.",
    empty: "Add a service in Concierge settings to get started.",
    error: "Could not load Concierge. The panel will retry automatically.",
    chart: name => `Monthly costs for ${name}; values are available in the detail table`,
    details: "View monthly amounts", month: "Month", entities: "Entities by service",
    disabled: n => `Disabled entities (${n})`, unavailable: "Unavailable",
    tabs: "Concierge views", charts: "Charts", documents: "Bills/Invoices/Receipts",
    noServiceDocuments: "No verified PDFs are available for this service. Rescan it in Settings to recover saved receipts.",
    hotWaterMissing: n => `${n} source months still need a readable hot-water charge. Rescan Common Expenses to recover the breakdown.`,
    missingWaterBills: n => `${n} receipts still need a readable hot-water charge.`,
    noDocuments: "No saved PDFs are available.", openPdf: "Open PDF in a new tab",
    folio: "Document no.", pdfError: "Could not open the PDF. Try again or check that it is still available.",
  },
  es: {
    settings: "Configuración", address: "Dirección del domicilio", customerNumber: "Número de cliente / cuenta",
    save: "Guardar", saved: "Guardado. La integración se está recargando.", loading: "Cargando configuración…",
    saveFirst: "Guarda este número de cliente antes de reescanear.",
    settingsHelp: "Deja el número de cliente vacío para aceptar todas las cuentas. Guarda los cambios antes de iniciar un reescaneo.",
    detectedNumber: number => `Detectado en el comprobante actual: ${number}. Verifica que corresponda a este domicilio.`,
    rescan: "Reescanear este servicio", rescanHelp: "Vuelve a analizar los PDF guardados y revisa todos los mensajes de INBOX. Solo descarga los PDF que faltan. Si algún documento no se puede leer, conserva el historial válido existente.",
    rescanStates: { queued: "En espera", running: "Reescaneando…", complete: "Reescaneo completo", partial: "Reescaneo terminado con resultados incompletos. Algunos archivos o correos no se pudieron leer.", empty: "No se encontraron comprobantes coincidentes. Se conservaron los datos existentes.", failed: "Falló el reescaneo. Se conservaron los datos existentes.", cancelled: "Reescaneo interrumpido" },
    rescanSummary: (bills, files) => `${bills} fechas de comprobantes leídas; ${files} PDF guardados revisados.`,
    adminOnly: "Solo los administradores pueden ver o cambiar esta configuración.",
    settingsError: "No se pudo completar la acción. Revisa la conexión y espera a que termine cualquier reescaneo antes de guardar cambios.",
    includesHotWater: "Estos montos incluyen el costo de agua caliente, que también se muestra por separado.",
    heading: "Costos mensuales", period: "Período de los gráficos", months: n => `${n} meses`,
    total: "Total del período", average: "Promedio mensual", latest: "Último monto", missing: "Sin datos",
    coverage: (known, n) => `${known} de ${n} meses con datos`,
    description: "Los montos se agrupan por el mes de emisión de cada boleta.",
    empty: "Agrega un servicio en la configuración de Concierge para comenzar.",
    error: "No se pudo cargar Concierge. Se reintentará automáticamente.",
    chart: name => `Costos mensuales de ${name}; valores disponibles en la tabla de detalle`,
    details: "Ver montos mensuales", month: "Mes", entities: "Entidades por servicio",
    disabled: n => `Entidades deshabilitadas (${n})`, unavailable: "No disponible",
    tabs: "Vistas de Concierge", charts: "Gráficos", documents: "Boletas/Facturas/Comprobantes",
    noServiceDocuments: "No hay PDF verificados disponibles para este servicio. Reescanéalo en Configuración para recuperar los comprobantes guardados.",
    hotWaterMissing: n => `Falta recuperar el importe de agua caliente de ${n} meses con gastos comunes. Reescanea Gastos comunes para recuperar el desglose.`,
    missingWaterBills: n => `Falta recuperar el importe de agua caliente de ${n} comprobantes.`,
    noDocuments: "No hay PDFs guardados disponibles.", openPdf: "Abrir PDF en una pestaña nueva",
    folio: "Folio", pdfError: "No se pudo abrir el PDF. Intenta de nuevo o comprueba que siga disponible.",
  },
};

function serviceName({ service_type: type, name }, language) {
  const names = SERVICE_NAMES[type];
  if (!names) return name;
  const normalized = name?.trim().toLowerCase();
  if (normalized && !Object.values(names).some(label => label.toLowerCase() === normalized)) {
    return name;
  }
  return names[language] || names.en;
}

class ConciergePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._request = 0;
    this._period = 12;
    this._activeTab = "charts";
    this._documentError = false;
    this._openEntities = new Set();
    try {
      const saved = Number(localStorage.getItem(PERIOD_KEY));
      if (PERIODS.includes(saved)) this._period = saved;
    } catch {
      // Storage may be restricted by the browser.
    }
  }

  set hass(hass) {
    const previousLocale = this._locale;
    this._hass = hass;
    this._locale = (hass.locale?.language || hass.language || hass.config?.language || "en").replaceAll("_", "-");
    this._language = this._locale.toLowerCase().split("-")[0];
    this._strings = UI[this._language] || UI.en;
    if (this._data && previousLocale !== this._locale) {
      this._render();
    } else {
      this.shadowRoot.querySelectorAll("ha-menu-button").forEach(el => { el.hass = hass; });
      this._updateEntities();
    }
    if (this.isConnected && !this._data && !this._loading) this._load();
  }

  connectedCallback() {
    this._load();
    this._timer = setInterval(() => this._load(), 30000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._request++;
    this._loading = false;
  }

  async _load() {
    if (!this._hass || this._loading) return;
    this._loading = true;
    const request = ++this._request;
    try {
      const data = await this._hass.callWS({ type: "concierge_ha_integration/panel_data" });
      if (!this.isConnected || request !== this._request) return;
      const serialized = JSON.stringify(data);
      if (serialized !== this._serialized) {
        this._data = data;
        this._serialized = serialized;
        if (this._activeTab === "settings") this._updateRescanStatuses();
        else this._render();
      }
    } catch (error) {
      if (this.isConnected && request === this._request) {
        this._serialized = null;
        if (this._activeTab === "settings") return;
        this._shell();
        this._text(this._main, "p", this._strings.error);
      }
    } finally {
      if (request === this._request) this._loading = false;
    }
  }

  _text(parent, tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    parent.append(el);
    return el;
  }

  _shell() {
    this.shadowRoot.innerHTML = `<style>
      :host { display:block; height:100%; overflow:auto; color:var(--primary-text-color); background:var(--primary-background-color); font-family:var(--paper-font-body1_-_font-family, sans-serif); }
      header { display:flex; align-items:center; padding:8px 16px; background:var(--app-header-background-color); color:var(--app-header-text-color); }
      h1 { font-size:20px; }
      .folder-layout {
        --folder-paper: var(--ha-card-background,var(--card-background-color,var(--primary-background-color)));
        --folder-edge: color-mix(in srgb,var(--primary-text-color) 23%,var(--folder-paper));
        --folder-tab: color-mix(in srgb,var(--primary-text-color) 11%,var(--folder-paper));
        max-width:1300px; margin:0 auto;
      }
      main { min-width:0; padding:16px 24px 24px; }
      h2 { margin-top:28px; } .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr)); gap:20px; }
      article { padding:20px; border-radius:var(--ha-card-border-radius,12px); border:1px solid var(--divider-color); background:var(--ha-card-background,var(--card-background-color)); }
      .settings-grid { display:grid; gap:16px; }
      .settings-grid label { display:block; margin:12px 0; }
      .settings-grid input { display:block; box-sizing:border-box; width:100%; max-width:600px; padding:10px; margin-top:6px; border:1px solid var(--divider-color); border-radius:6px; background:var(--card-background-color); color:var(--primary-text-color); font:inherit; }
      .settings-grid button { margin:8px 8px 8px 0; }
      h3 { margin:0 0 12px; } .metrics { display:flex; flex-wrap:wrap; gap:8px 24px; margin:8px 0; }
      .amount { font-size:22px; font-weight:600; }
      p, small { color:var(--secondary-text-color); } .chart { display:flex; align-items:end; height:170px; gap:clamp(2px,1vw,5px); margin-top:18px; }
      .column { flex:1; min-width:0; height:100%; display:flex; flex-direction:column; justify-content:end; align-items:center; gap:6px; }
      .bar { width:100%; min-height:3px; background:var(--primary-color); border-radius:4px 4px 0 0; }
      .missing { background:var(--divider-color); } .label { font-size:10px; writing-mode:vertical-rl; }
      details { margin-top:16px; } summary { cursor:pointer; } table { width:100%; border-collapse:collapse; margin-top:12px; } td,th { text-align:left; padding:6px; border-bottom:1px solid var(--divider-color); }
      .periods { display:flex; flex-wrap:wrap; gap:8px; margin:0 0 16px; }
      .periods button { border:1px solid var(--divider-color); border-radius:16px; padding:6px 12px; background:var(--ha-card-background,var(--card-background-color)); color:inherit; cursor:pointer; font:inherit; }
      .periods button[aria-pressed="true"] { border-color:var(--primary-color); color:var(--primary-color); font-weight:600; }
      .tab-row { padding:8px 24px 0; }
      .tabs { display:flex; justify-content:flex-end; align-items:flex-end; gap:4px; border-bottom:1px solid var(--folder-edge); }
      .tabs button {
        min-height:44px; min-width:0; overflow-wrap:anywhere; margin-bottom:-1px;
        border:1px solid var(--folder-edge); border-radius:11px 18px 0 0;
        background:var(--folder-tab); font:inherit; padding:8px 14px;
        color:var(--primary-text-color); cursor:pointer; text-align:center;
      }
      .tabs button[aria-selected="true"] {
        border-bottom-color:var(--primary-background-color);
        background:var(--primary-background-color); font-weight:700;
      }
      .documents { list-style:none; padding:0; margin:0; }
      .document { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:6px 0; }
      .document + .document { border-top:1px solid var(--divider-color); }
      .document small { display:block; }
      .pdf-button { display:grid; place-items:center; width:44px; min-height:44px; flex:none; border:0; border-radius:10px; background:transparent; color:var(--primary-color); cursor:pointer; }
      .pdf-button:hover { background:var(--secondary-background-color); }
      .entities { margin:0 0 12px; padding:14px 18px; border:1px solid var(--divider-color); border-radius:var(--ha-card-border-radius,12px); }
      .entities > summary { font-weight:600; }
      .entity { display:flex; width:100%; justify-content:space-between; gap:16px; padding:12px 0; border:0; border-bottom:1px solid var(--divider-color); background:transparent; color:inherit; text-align:left; cursor:pointer; font:inherit; }
      .entity span:last-child { text-align:right; }
      @media(max-width:500px) {
        .tab-row { padding-inline:12px; } .tabs button { padding-inline:9px; }
        main { padding:12px; } article { padding:14px; }
      }
    </style><header><ha-menu-button></ha-menu-button><h1>Concierge</h1></header><div class="folder-layout"><div class="tab-row"></div><main></main></div>`;
    this._main = this.shadowRoot.querySelector("main");
    this.shadowRoot.querySelector("ha-menu-button").hass = this._hass;
  }

  _render() {
    if (!this.isConnected) return;
    this._shell();
    const ui = this._strings;
    const tabs = document.createElement("div");
    tabs.className = "tabs";
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-orientation", "horizontal");
    tabs.setAttribute("aria-label", ui.tabs);
    this.shadowRoot.querySelector(".tab-row").append(tabs);
    const tabNames = ["charts", "documents", "settings"];
    for (const name of tabNames) {
      const active = this._activeTab === name;
      const tab = this._text(tabs, "button", ui[name]);
      tab.type = "button";
      tab.id = `tab-${name}`;
      tab.tabIndex = active ? 0 : -1;
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-selected", String(active));
      tab.setAttribute("aria-controls", "concierge-tab-content");
      tab.addEventListener("click", () => this._selectTab(name));
      tab.addEventListener("keydown", event => {
        let target;
        if (event.key === "Home") target = tabNames[0];
        else if (event.key === "End") target = tabNames.at(-1);
        else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
          const offset = event.key === "ArrowRight" ? 1 : -1;
          target = tabNames[(tabNames.indexOf(name) + offset + tabNames.length) % tabNames.length];
        }
        if (target) {
          event.preventDefault();
          this._selectTab(target);
        }
      });
    }
    const content = document.createElement("section");
    content.id = "concierge-tab-content";
    content.setAttribute("role", "tabpanel");
    content.setAttribute("aria-labelledby", `tab-${this._activeTab}`);
    this._main.append(content);
    if (this._activeTab === "documents") this._renderDocuments(content);
    else if (this._activeTab === "settings") this._renderSettings(content);
    else this._renderCharts(content);
  }

  _selectTab(name) {
    if (this._activeTab !== name) {
      this._activeTab = name;
      this._render();
    }
    this.shadowRoot.getElementById(`tab-${name}`)?.focus();
    if (name === "settings" && !this._settings && this._hass.user?.is_admin) this._loadSettings();
  }

  async _loadSettings() {
    if (this._settingsLoading) return;
    this._settingsLoading = true;
    try {
      this._settings = await this._hass.callWS({ type: "concierge_ha_integration/panel_settings" });
      this._settingsDraft ||= {
        address: this._settings.address || "",
        customers: Object.fromEntries(this._settings.services.map(service => [service.id, service.customer_number || ""])),
      };
      this._settingsMessage = "";
    } catch {
      this._settingsMessage = this._strings.settingsError;
    } finally {
      this._settingsLoading = false;
      if (this.isConnected && this._activeTab === "settings") this._render();
    }
  }

  _renderSettings(content) {
    const ui = this._strings;
    this._text(content, "h2", ui.settings);
    if (!this._hass.user?.is_admin) {
      this._text(content, "p", ui.adminOnly);
      return;
    }
    const status = this._text(content, "p", this._settingsMessage || "");
    status.setAttribute("role", "status");
    this._settingsStatus = status;
    if (!this._settings) {
      if (!this._settingsMessage) this._text(content, "p", ui.loading);
      else {
        const retry = this._text(content, "button", ui.settings);
        retry.addEventListener("click", () => this._loadSettings());
      }
      return;
    }
    const grid = document.createElement("section");
    grid.className = "settings-grid";
    content.append(grid);
    const addressCard = document.createElement("article");
    grid.append(addressCard);
    const addressLabel = this._text(addressCard, "label", ui.address);
    const address = document.createElement("input");
    address.type = "text";
    address.maxLength = 500;
    address.autocomplete = "street-address";
    address.value = this._settingsDraft.address;
    address.addEventListener("input", () => { this._settingsDraft.address = address.value; });
    addressLabel.append(address);
    const saveAddress = this._text(addressCard, "button", ui.save);
    saveAddress.addEventListener("click", () => this._saveSettings({ address: this._settingsDraft.address }, saveAddress));
    this._text(grid, "p", ui.settingsHelp);
    this._rescanElements = new Map();
    for (const service of this._settings.services) {
      const card = document.createElement("article");
      grid.append(card);
      this._text(card, "h3", serviceName(service, this._language));
      const label = this._text(card, "label", ui.customerNumber);
      const number = document.createElement("input");
      number.type = "text";
      number.maxLength = 100;
      number.value = this._settingsDraft.customers[service.id] || "";
      number.addEventListener("input", () => { this._settingsDraft.customers[service.id] = number.value; this._updateRescanStatuses(); });
      label.append(number);
      if (service.detected_customer_number) this._text(card, "p", ui.detectedNumber(service.detected_customer_number));
      const save = this._text(card, "button", ui.save);
      save.addEventListener("click", () => this._saveSettings({
        subentry_id: service.id, customer_number: this._settingsDraft.customers[service.id] || "",
      }, save));
      this._text(card, "p", ui.rescanHelp);
      const rescan = this._text(card, "button", ui.rescan);
      rescan.dataset.rescanId = service.id;
      rescan.addEventListener("click", () => this._startRescan(service.id));
      const progress = this._text(card, "p", "");
      progress.setAttribute("role", "status");
      this._rescanElements.set(service.id, { button: rescan, status: progress });
    }
    this._updateRescanStatuses();
  }

  async _saveSettings(changes, button) {
    button.disabled = true;
    try {
      await this._hass.callWS({ type: "concierge_ha_integration/panel_save_settings", ...changes });
      if (changes.subentry_id) {
        const service = this._settings.services.find(item => item.id === changes.subentry_id);
        service.customer_number = changes.customer_number;
      }
      this._settingsMessage = this._strings.saved;
    } catch {
      this._settingsMessage = this._strings.settingsError;
    } finally {
      this._settingsStatus.textContent = this._settingsMessage;
      button.disabled = false;
      this._updateRescanStatuses();
    }
  }

  async _startRescan(subentryId) {
    const elements = this._rescanElements.get(subentryId);
    elements.button.disabled = true;
    try {
      await this._hass.callWS({ type: "concierge_ha_integration/panel_rescan", subentry_id: subentryId });
      this._data.rescans ||= {};
      this._data.rescans[subentryId] = { state: "queued" };
      this._updateRescanStatuses();
    } catch {
      elements.status.textContent = this._strings.settingsError;
      elements.button.disabled = false;
    }
  }

  _updateRescanStatuses() {
    for (const [id, elements] of this._rescanElements || []) {
      const job = this._data.rescans?.[id];
      const configured = this._settings?.services.find(service => service.id === id)?.customer_number || "";
      const unsaved = (this._settingsDraft?.customers[id] || "") !== configured;
      elements.button.disabled = unsaved || job?.state === "queued" || job?.state === "running";
      elements.status.textContent = job ? this._strings.rescanStates[job.state] || "" : unsaved ? this._strings.saveFirst : "";
      if (job && Number.isFinite(job.bills_found)) {
        elements.status.textContent += ` ${this._strings.rescanSummary(job.bills_found, job.archive_pdfs)}`;
      }
      if (job?.missing_hot_water) elements.status.textContent += ` ${this._strings.missingWaterBills(job.missing_hot_water)}`;
    }
  }

  _renderDocuments(content) {
    const ui = this._strings;
    const status = this._text(content, "p", this._documentError ? ui.pdfError : "");
    status.setAttribute("role", "status");
    this._pdfStatus = status;
    const services = this._data.services.filter(service => !service.parent_id);
    if (!services.length) {
      this._text(content, "p", ui.noDocuments);
      return;
    }
    const date = new Intl.DateTimeFormat(this._locale, { month: "long", year: "numeric", timeZone: "UTC" });
    const grid = document.createElement("div");
    grid.className = "grid";
    content.append(grid);
    for (const service of services) {
      const card = document.createElement("article");
      const name = serviceName(service, this._language);
      this._text(card, "h3", name);
      const list = document.createElement("ul");
      list.className = "documents";
      card.append(list);
      grid.append(card);
      if (!service.documents?.length) this._text(card, "p", ui.noServiceDocuments);
      for (const doc of service.documents || []) {
        const row = document.createElement("li");
        row.className = "document";
        const label = date.format(new Date(`${doc.month}-01T00:00:00Z`));
        const metadata = this._text(row, "div", label);
        if (doc.folio) this._text(metadata, "small", `${ui.folio} ${doc.folio}`);
        const open = document.createElement("button");
        open.type = "button";
        open.className = "pdf-button";
        open.title = ui.openPdf;
        open.setAttribute("aria-label", [ui.openPdf, name, label, doc.folio].filter(Boolean).join(" · "));
        const icon = document.createElement("ha-icon");
        icon.setAttribute("icon", "mdi:file-pdf-box");
        icon.setAttribute("aria-hidden", "true");
        open.append(icon);
        open.addEventListener("click", () => this._openDocument(doc.path));
        row.append(open);
        list.append(row);
      }
    }
  }

  async _openDocument(path) {
    this._documentError = false;
    this._pdfStatus.textContent = "";
    // Reserve the tab during the click, before waiting for HA to sign the URL.
    const tab = window.open("about:blank", "_blank");
    try {
      if (!tab) throw new Error("New tab blocked");
      tab.opener = null;
      const signed = await this._hass.callWS({ type: "auth/sign_path", path, expires: 60 });
      const url = new URL(signed.path, window.location.origin);
      if (url.origin !== window.location.origin || url.pathname !== path || !url.searchParams.has("authSig")) {
        throw new Error("Unexpected signed document URL");
      }
      tab.location.replace(url.href);
    } catch {
      tab?.close();
      this._documentError = true;
      this._pdfStatus.textContent = this._strings.pdfError;
    }
  }

  _renderCharts(content) {
    const ui = this._strings;
    const currency = new Intl.NumberFormat(this._locale, {
      style: "currency", currency: "CLP", maximumFractionDigits: 0
    });
    const monthLabel = new Intl.DateTimeFormat(this._locale, { month: "short", year: "2-digit" });
    this._text(content, "h2", ui.heading);
    this._text(content, "p", ui.description);
    const periods = document.createElement("div");
    periods.className = "periods";
    periods.setAttribute("role", "group");
    periods.setAttribute("aria-label", ui.period);
    content.append(periods);
    for (const period of PERIODS) {
      const button = this._text(periods, "button", ui.months(period));
      button.setAttribute("aria-pressed", String(period === this._period));
      button.dataset.period = period;
      button.addEventListener("click", () => {
        if (period === this._period) return;
        this._period = period;
        try { localStorage.setItem(PERIOD_KEY, String(period)); } catch { /* Optional storage. */ }
        this._render();
        this.shadowRoot.querySelector(`[data-period="${period}"]`)?.focus();
      });
    }
    const grid = document.createElement("section");
    grid.className = "grid";
    content.append(grid);
    if (!this._data.services.length) this._text(grid, "p", ui.empty);
    for (const service of this._data.services) {
      const card = document.createElement("article");
      grid.append(card);
      const name = serviceName(service, this._language);
      this._text(card, "h3", name);
      if (service.includes_hot_water) this._text(card, "small", ui.includesHotWater);
      const months = service.months.slice(-this._period);
      if (service.service_type === "hot_water" && service.parent_id) {
        const source = this._data.services.find(item => item.id === service.parent_id);
        const sourceAmounts = new Map((source?.months || []).map(month => [month.month, month.amount]));
        const missing = months.filter(month => !Number.isFinite(month.amount) && Number.isFinite(sourceAmounts.get(month.month))).length;
        if (missing) this._text(card, "p", ui.hotWaterMissing(missing));
      }
      const known = months.filter(month => Number.isFinite(month.amount));
      const total = known.reduce((sum, month) => sum + month.amount, 0);
      const metrics = document.createElement("div");
      metrics.className = "metrics";
      for (const [label, amount] of [[ui.total, total], [ui.average, total / known.length], [ui.latest, known.at(-1)?.amount]]) {
        const metric = document.createElement("div");
        this._text(metric, "small", label);
        this._text(metric, "div", known.length ? currency.format(amount) : ui.missing).className = "amount";
        metrics.append(metric);
      }
      card.append(metrics);
      this._text(card, "small", ui.coverage(known.length, this._period));
      const chart = document.createElement("div");
      chart.className = "chart";
      chart.setAttribute("role", "img");
      chart.setAttribute("aria-label", ui.chart(name));
      card.append(chart);
      const max = Math.max(1, ...known.map(month => Math.abs(month.amount)));
      const details = document.createElement("details");
      this._text(details, "summary", ui.details);
      const table = document.createElement("table");
      const heading = document.createElement("tr");
      this._text(heading, "th", ui.month);
      this._text(heading, "th", ui.total);
      table.append(heading);
      for (const month of months) {
        const label = monthLabel.format(new Date(`${month.month}-15T12:00:00`));
        const value = month.amount === null ? ui.missing : currency.format(month.amount);
        const column = document.createElement("div");
        column.className = "column";
        column.title = `${label}: ${value}`;
        const bar = document.createElement("div");
        bar.className = `bar${month.amount === null ? " missing" : ""}`;
        bar.style.height = `${month.amount === null ? 2 : Math.max(2, Math.abs(month.amount) / max * 125)}px`;
        column.append(bar);
        this._text(column, "span", label).className = "label";
        chart.append(column);
        const row = document.createElement("tr");
        this._text(row, "td", label);
        this._text(row, "td", value);
        table.append(row);
      }
      details.append(table);
      card.append(details);
    }
    this._text(content, "h2", ui.entities);
    for (const service of this._data.services) {
      const enabled = service.entities.filter(entity => !entity.disabled);
      const card = document.createElement("details");
      card.className = "entities";
      card.open = this._openEntities.has(service.id);
      this._text(card, "summary", serviceName(service, this._language));
      card.addEventListener("toggle", () => {
        if (card.open) this._openEntities.add(service.id);
        else this._openEntities.delete(service.id);
      });
      for (const entity of enabled) {
        const row = document.createElement("button");
        row.className = "entity";
        row.dataset.entityId = entity.entity_id;
        row.append(document.createElement("span"), document.createElement("span"));
        row.addEventListener("click", () => this.dispatchEvent(new CustomEvent("hass-more-info", {
          detail: { entityId: entity.entity_id }, bubbles: true, composed: true
        })));
        card.append(row);
      }
      content.append(card);
      const disabled = service.entities.filter(entity => entity.disabled);
      if (disabled.length) {
        const details = document.createElement("details");
        this._text(details, "summary", ui.disabled(disabled.length));
        const list = document.createElement("ul");
        disabled.forEach(entity => this._text(list, "li", entity.entity_id));
        details.append(list);
        card.append(details);
      }
    }
    this._updateEntities();
  }

  _updateEntities() {
    this.shadowRoot.querySelectorAll("[data-entity-id]").forEach(row => {
      const id = row.dataset.entityId;
      const state = this._hass?.states[id];
      row.children[0].textContent = state?.attributes.friendly_name || id;
      row.children[1].textContent = state ? (this._hass.formatEntityState?.(state) || state.state) : this._strings.unavailable;
    });
  }
}
if (!customElements.get("concierge-panel")) customElements.define("concierge-panel", ConciergePanel);
