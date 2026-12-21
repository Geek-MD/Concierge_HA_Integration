/* Run with node --test tests/test_concierge_panel.cjs. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../custom_components/concierge_ha_integration/frontend/concierge-panel.js"), "utf-8");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.style = {};
    this.attributes = {};
    this.listeners = {};
    this.open = false;
  }

  append(...children) { this.children.push(...children); }
  setAttribute(key, value) { this.attributes[key] = value; }
  addEventListener(event, listener) { this.listeners[event] = listener; }
  focus() { this.focused = true; }

  find(predicate) {
    return this.children.flatMap(child => [
      ...(predicate(child) ? [child] : []), ...child.find(predicate),
    ]);
  }

  querySelectorAll(selector) {
    if (selector === "[data-entity-id]") return this.find(node => node.dataset.entityId);
    if (selector.startsWith(".")) return this.find(node => node.className === selector.slice(1));
    return this.find(node => node.tag === selector);
  }

  getElementById(id) { return this.find(node => node.id === id)[0]; }

  querySelector(selector) {
    const period = /^\[data-period="(\d+)"\]$/.exec(selector)?.[1];
    return period
      ? this.find(node => Number(period) === node.dataset.period)[0]
      : this.querySelectorAll(selector)[0];
  }

  set innerHTML(_) {
    const tabs = new Element("div");
    tabs.className = "tab-row";
    this.children = [new Element("header"), new Element("ha-menu-button"), tabs, new Element("main")];
  }
}

function fixture() {
  let Panel;
  const storage = new Map();
  const opened = { opener: {}, location: { replace(url) { opened.url = url; } } };
  const requests = [];
  const origin = "https://home-assistant.example";
  const pdfPath = "/api/concierge_ha_integration/documents/water_2026-11_42.pdf";
  const context = {
    HTMLElement: class {
      attachShadow() { this.shadowRoot = new Element("shadow-root"); }
    },
    customElements: { get: () => null, define: (_, klass) => { Panel = klass; } },
    document: { createElement: tag => new Element(tag) },
    localStorage: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value) },
    URL,
    window: { open: () => opened, location: { origin } },
  };
  vm.runInNewContext(source, context);
  const months = Array.from({ length: 24 }, (_, index) => ({
    month: `${2025 + Math.floor(index / 12)}-${String(index % 12 + 1).padStart(2, "0")}`,
    amount: ({ 0: 1000, 18: 200, 21: 90, 22: 0 })[index] ?? null,
  }));
  const panel = new Panel();
  panel._data = { services: [
    { id: "water", name: "Water", service_type: "water", months, entities: [{ entity_id: "sensor.water" }],
      documents: [{ path: pdfPath, month: "2026-11", folio: "42" }] },
    { id: "gas", name: "Gas Cocina", service_type: "gas", months, entities: [] },
  ] };
  panel.isConnected = true;
  panel.hass = {
    locale: { language: "es-CL" }, states: {},
    callWS(message) {
      requests.push(message);
      return Promise.resolve({ path: pdfPath + "?authSig=test" });
    },
  };
  return { panel, Panel, opened, requests, origin, pdfPath };
}

test("all charts follow the period buttons and average only months with data", () => {
  const { panel, Panel } = fixture();
  const byClass = value => panel.shadowRoot.find(node => node.className === value);
  assert.deepEqual(byClass("chart").map(chart => chart.children.length), [12, 12]);
  assert.deepEqual(byClass("periods")[0].querySelectorAll("button").map(node => node.textContent),
    ["3 meses", "6 meses", "12 meses", "24 meses"]);
  panel.shadowRoot.querySelector('[data-period="3"]').listeners.click();
  assert.deepEqual(byClass("chart").map(chart => chart.children.length), [3, 3]);
  const money = new Intl.NumberFormat("es-CL", { style: "currency", currency: "CLP", maximumFractionDigits: 0 });
  assert.deepEqual(byClass("amount").slice(0, 2).map(node => node.textContent), [money.format(90), money.format(45)]);
  panel.shadowRoot.querySelector('[data-period="24"]').listeners.click();
  assert.deepEqual(byClass("chart").map(chart => chart.children.length), [24, 24]);
  assert.equal(byClass("amount")[0].textContent, money.format(1290));
  assert.equal(new Panel()._period, 24);
});

test("charts open first and the documents tab opens an authenticated PDF", async () => {
  const { panel, opened, requests, origin, pdfPath } = fixture();
  const root = panel.shadowRoot;
  const charts = () => root.find(node => node.className === "chart");
  const tabs = () => root.querySelector(".tab-row").querySelectorAll("button");
  assert.deepEqual(tabs().map(tab => tab.textContent), ["Gráficos", "Boletas/Facturas/Comprobantes"]);
  assert.equal(root.querySelector(".tabs").attributes["aria-orientation"], "horizontal");
  assert.equal(tabs()[0].attributes["aria-selected"], "true");
  assert.equal(charts().length, 2);
  tabs()[0].listeners.keydown({ key: "ArrowRight", preventDefault() {} });
  assert.equal(tabs()[1].attributes["aria-selected"], "true");
  assert.equal(charts().length, 0);
  assert.deepEqual(root.querySelectorAll("h3").map(node => node.textContent), ["Agua"]);
  const button = root.find(node => node.className === "pdf-button")[0];
  assert.equal(button.children[0].attributes.icon, "mdi:file-pdf-box");
  await button.listeners.click();
  assert.equal(requests[0].type, "auth/sign_path");
  assert.equal(requests[0].path, pdfPath);
  assert.equal(opened.opener, null);
  assert.equal(opened.url, origin + pdfPath + "?authSig=test");
  tabs()[0].listeners.click();
  assert.equal(charts().length, 2);
});

test("generic names follow HA's locale and service accordions start closed", () => {
  const { panel } = fixture();
  const sections = () => panel.shadowRoot.find(node => node.className === "entities");
  const titles = () => panel.shadowRoot.querySelectorAll("h3").map(node => node.textContent);
  assert.deepEqual(titles(), ["Agua", "Gas Cocina"]);
  assert.deepEqual(sections().map(node => node.open), [false, false]);
  sections()[0].open = true;
  sections()[0].listeners.toggle();
  panel.hass = { locale: { language: "fr" }, states: {} };
  assert.deepEqual(titles(), ["Eau", "Gas Cocina"]);
  assert.deepEqual(sections().map(node => node.open), [true, false]);
});

test("embedded hot water has its own chart and entity group", () => {
  const { panel } = fixture();
  const months = amount => [{ month: "2026-12", amount }];
  panel._data = { services: [
    { id: "gc", name: "Common Expenses", service_type: "common_expenses", months: months(120000),
      excludes_hot_water: true, entities: [{ entity_id: "sensor.gc_total" }], documents: [] },
    { id: "gc:hot_water", parent_id: "gc", name: "Hot Water", service_type: "hot_water", months: months(30000),
      entities: [{ entity_id: "sensor.renamed_hot_water" }], documents: [] },
  ] };
  panel._render();
  const root = panel.shadowRoot;
  assert.deepEqual(root.querySelectorAll("h3").map(node => node.textContent), ["Gastos comunes", "Agua caliente"]);
  const groups = root.find(node => node.className === "entities");
  assert.deepEqual(groups.map(group => group.querySelector("summary").textContent), ["Gastos comunes", "Agua caliente"]);
  assert.deepEqual(groups.map(group => group.querySelectorAll("[data-entity-id]").map(node => node.dataset.entityId)),
    [["sensor.gc_total"], ["sensor.renamed_hot_water"]]);
  assert.equal(root.find(node => node.className === "chart").length, 2);
  assert.equal(root.querySelectorAll("small").some(node => node.textContent.includes("se descuenta")), true);
});
