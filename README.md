[![Geek-MD - Concierge HA Integration](https://img.shields.io/static/v1?label=Geek-MD&message=Concierge%20HA%20Integration&color=blue&logo=github)](https://github.com/Geek-MD/Concierge_HA_Integration)
[![Stars](https://img.shields.io/github/stars/Geek-MD/Concierge_HA_Integration?style=social)](https://github.com/Geek-MD/Concierge_HA_Integration)
[![Forks](https://img.shields.io/github/forks/Geek-MD/Concierge_HA_Integration?style=social)](https://github.com/Geek-MD/Concierge_HA_Integration)

[![GitHub Release](https://img.shields.io/github/release/Geek-MD/Concierge_HA_Integration?include_prereleases&sort=semver&color=blue)](https://github.com/Geek-MD/Concierge_HA_Integration/releases)
[![License](https://img.shields.io/badge/License-MIT-blue)](https://github.com/Geek-MD/Concierge_HA_Integration/blob/main/LICENSE)
[![HACS Custom Repository](https://img.shields.io/badge/HACS-Custom%20Repository-blue)](https://hacs.xyz/)

[![Ruff + Mypy + Hassfest](https://github.com/Geek-MD/Concierge_HA_Integration/actions/workflows/ci.yaml/badge.svg)](https://github.com/Geek-MD/Concierge/actions/workflows/ci.yaml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://www.mypy-lang.org/static/mypy_badge.svg)](https://mypy-lang.org/)

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and open Concierge HA Integration in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Geek-MD&repository=Concierge_HA_Integration&category=integration)
<!-- ha-marketplace:exclude-end -->

<img width="200" height="200" alt="image" src="https://github.com/Geek-MD/Concierge_HA_Integration/blob/main/custom_components/concierge_ha_integration/brand/icon.png?raw=true" />

# Concierge HA Integration

**Concierge HA Integration** is a custom integration for [Home Assistant](https://www.home-assistant.io) that allows you to manage utility bills (electricity, water, gas, etc.) received by email. The integration automatically detects services, extracts information from emails, and creates devices and sensors for each service with billing data.

Version **2.2.0** adds customer/account number filters to separate bills from different addresses, and shows hot water included in common-expenses receipts with its own chart and entity group.

> **🇨🇱 Geographic scope — Chile only**
> 
> Concierge HA Integration and Concierge are designed and tested exclusively for Chilean utility service accounts (Aguas Andinas, Enel, etc.). Billing email formats, field labels, and patterns are tuned for Chilean providers.

---

## Panel Concierge (v2.2.0)

La integración agrega **Concierge** a la barra lateral de Home Assistant, sin
instalar tarjetas adicionales ni editar YAML:

- **Gráficos** es la pestaña inicial y muestra los costos y entidades. Las
  pestañas grises de carpeta están juntas, alineadas a la derecha debajo del
  título y sobre el contenido.
- **Boletas/Facturas/Comprobantes** agrupa por servicio los PDFs que Concierge
  conserva en Home Assistant. El ícono PDF abre el documento en otra pestaña
  del navegador. Se conservan hasta **12 PDFs por servicio**, independientemente
  del período de los gráficos. La actualización busca los documentos disponibles
  en INBOX para completar el archivo.
- Los botones **3 meses, 6 meses, 12 meses y 24 meses** cambian el período de todos
  los gráficos, incluido el mes actual. El período inicial es de 12 meses y la
  elección se guarda en el navegador.
- Cada gráfico muestra el total del período y el promedio mensual en pesos
  chilenos. El promedio incluye los meses registrados con monto cero y omite los
  meses sin datos.
- Los nombres genéricos de los servicios siguen el idioma de Home Assistant
  (español, inglés, alemán, francés y portugués, con inglés como alternativa).
  Los nombres personalizados se conservan.
- Puedes registrar el **número de cliente / cuenta** al agregar o reconfigurar un
  servicio. Con el filtro activo se ignoran boletas de otros números o sin número
  identificable. Los PDFs quedan separados por cuenta y el historial se reconstruye
  al cambiar el filtro.
- Si gastos comunes incluye **agua caliente**, el panel la muestra con gráfico y
  entidades propios. El gráfico de gastos comunes descuenta ese cargo para evitar
  duplicarlo; la entidad del total del comprobante mantiene el valor completo.
  Al actualizar se reconstruye el historial de gastos comunes desde los correos
  disponibles para separar ambos costos.
- Cada servicio agrupa sus entidades en un acordeón que empieza colapsado.
  Pulsa una entidad para abrir su diálogo de Home Assistant.
- El helper **`input_boolean.concierge_show_panel`** controla la visibilidad:
  `on` muestra el panel y `off` lo oculta inmediatamente. Inicialmente está
  activado y restaura su estado tras reiniciar. Puedes manejarlo desde
  **Herramientas para desarrolladores → Acciones**, otro dashboard o una
  automatización, incluso cuando el panel está oculto.

Para un servicio nuevo o al actualizar desde la v2.0.2, Concierge revisa el
historial disponible en INBOX para cubrir hasta **24 meses**. Esta carga puede
tardar más si hay muchos mensajes o PDFs que
requieren OCR. Después, los ciclos habituales siguen leyendo la última boleta.
Desde la v2.1.1 la lectura inicial se realiza en segundo plano, por lo que el
panel puede mostrar el historial guardado mientras se completa la búsqueda.
Cada reinicio o recarga solicita una nueva lectura en segundo plano. Concierge
registra las conexiones IMAP exitosas en los registros e informa la validación
del correo durante la configuración.
El historial queda guardado en el almacenamiento de Home Assistant, independiente
de la retención de Recorder y de los PDFs.

Los gráficos usan la **fecha de emisión de la boleta**, no la fecha del correo.
Las copias con la misma fecha de emisión se consideran una misma boleta; una
corrección reemplaza su monto. Las boletas de fechas distintas en un mismo mes se
suman. Los meses sin boletas disponibles o sin fecha/monto reconocible aparecen
como **sin datos**, no como cero. Los importes de gastos comunes y agua caliente
usan sus respectivos totales para evitar duplicar cargos. Los cambios manuales
mediante `set_value` también actualizan el historial; una lectura posterior de la
boleta puede volver a reemplazarlos.

El panel actualiza los estados de las entidades en tiempo real y consulta los
montos cada 30 segundos. Ocultarlo no detiene la lectura de boletas ni el historial.

## ✨ Features

- 📧 **IMAP Email Configuration**: Connect your email account where you receive utility bills
- ✅ **Credential Validation**: Automatically verifies that IMAP credentials are correct
- 🔒 **Secure Storage**: Credentials are stored securely in Home Assistant
- 🌐 **Multi-language Support**: Complete interface in Spanish and English
- 🎯 **UI Configuration**: No YAML file editing required
- 🏠 **Friendly Names**: Set custom names for your integrations
- 📍 **Area Assignment**: Associate integrations with specific areas in your home
- 🔍 **Automatic Service Detection**: Detects utility services from your inbox automatically
- 🔎 **IMAP Discovery**: After setup, the integration automatically scans the inbox every hour for new services and surfaces them in **Configuration → Integrations** as devices available to be added — no manual "Add Device" click needed for discovered services (requires HA 2025.4 or newer)
- 📡 **Per-Service Entity Architecture** (v0.7.0+): Each configured service device
  exposes entities based on service type:

  **Gas (7 entities):**

  | Entity | Type | Category | Value / Purpose |
  |---|---|---|---|
  | `binary_sensor.concierge_{id}_status` | Binary sensor | Diagnostic | `on` = problem (no data or data older than 1 month), `off` = OK |
  | `sensor.concierge_{id}_last_update` | Sensor | Diagnostic | Issue date printed on the latest bill — displayed as relative time ("hace 2 días") |
  | `sensor.concierge_{id}_consumption` | Sensor | — | m³ consumed |
  | `sensor.concierge_{id}_cost_per_unit` | Sensor | — | $/m³ |
  | `sensor.concierge_{id}_total_amount` | Sensor | — | Total bill amount (`$`) |
  | `button.concierge_{id}_force_refresh` | Button | Configuration | Triggers an immediate email + PDF re-scan for this device; recomputes derived sensors as its final step |
  | `button.concierge_{id}_recalculate` | Button | Configuration | Recomputes formula-derived sensors from already-stored values (no email scan) |

  **Electricity (11 entities):**

  | Entity | Type | Category | Value / Purpose |
  |---|---|---|---|
  | `binary_sensor.concierge_{id}_status` | Binary sensor | Diagnostic | `on` = problem (no data or data older than 1 month), `off` = OK |
  | `sensor.concierge_{id}_last_update` | Sensor | Diagnostic | Issue date printed on the latest bill — displayed as relative time ("hace 2 días") |
  | `sensor.concierge_{id}_consumption` | Sensor | — | kWh consumed |
  | `sensor.concierge_{id}_cost_per_unit` | Sensor | — | $/kWh |
  | `sensor.concierge_{id}_total_amount` | Sensor | — | Total bill amount (`$`) |
  | `sensor.concierge_{id}_service_administration` | Sensor | — | Administration fee (`$`) |
  | `sensor.concierge_{id}_electricity_transport` | Sensor | — | Electricity transport charge (`$`) |
  | `sensor.concierge_{id}_stabilization_fund` | Sensor | — | Stabilisation fund charge (`$`) |
  | `sensor.concierge_{id}_electricity_consumption` | Sensor | — | Cost of consumed electricity (`$`) |
  | `button.concierge_{id}_force_refresh` | Button | Configuration | Triggers an immediate email + PDF re-scan for this device; recomputes derived sensors as its final step |
  | `button.concierge_{id}_recalculate` | Button | Configuration | Recomputes formula-derived sensors from already-stored values (no email scan) |

  **Water (15 entities — formula-derived sensors marked with ✦):**

  | Entity | Type | Category | Value / Purpose |
  |---|---|---|---|
  | `binary_sensor.concierge_{id}_status` | Binary sensor | Diagnostic | `on` = problem (no data or data older than 1 month), `off` = OK |
  | `sensor.concierge_{id}_last_update` | Sensor | Diagnostic | Issue date printed on the latest bill — displayed as relative time ("hace 2 días") |
  | `sensor.concierge_{id}_consumption` | Sensor | — | m³ consumed |
  | `sensor.concierge_{id}_total_amount` ✦ | Sensor | — | Total bill amount (`$`) — `subtotal + other_charges` |
  | `sensor.concierge_{id}_fixed_charge` | Sensor | — | Fixed service charge (`$`) |
  | `sensor.concierge_{id}_cost_per_unit` ✦ | Sensor | — | Effective cost per m³ (`$/m³`) — `water_consumption / consumption` |
  | `sensor.concierge_{id}_cubic_meter_collection` ✦ | Sensor | — | Effective collection cost per m³ (`$/m³`) — `wastewater_recolection / consumption` |
  | `sensor.concierge_{id}_cubic_meter_treatment` ✦ | Sensor | — | Effective treatment cost per m³ (`$/m³`) — `wastewater_treatment / consumption` |
  | `sensor.concierge_{id}_water_consumption` | Sensor | — | Potable water charge (`$`) |
  | `sensor.concierge_{id}_wastewater_recolection` | Sensor | — | Wastewater collection charge (`$`) |
  | `sensor.concierge_{id}_wastewater_treatment` | Sensor | — | Wastewater treatment charge (`$`) |
  | `sensor.concierge_{id}_subtotal` ✦ | Sensor | — | Subtotal before surcharges (`$`) — `water_consumption + wastewater_recolection + wastewater_treatment + fixed_charge` |
  | `sensor.concierge_{id}_other_charges` | Sensor | — | Net surcharges (interest − rounding discount) (`$`) |
  | `button.concierge_{id}_force_refresh` | Button | Configuration | Triggers an immediate email + PDF re-scan for this device; recomputes derived sensors as its final step |
  | `button.concierge_{id}_recalculate` | Button | Configuration | Recomputes formula-derived sensors from already-stored values (no email scan) |

  > ✦ Formula-derived — automatically recalculated when any constituent value is updated via `set_value` or a new bill is processed.

  **Common Expenses (14 entities — includes Hot Water sub-account):**

  | Entity | Type | Category | Value / Purpose |
  |---|---|---|---|
  | `binary_sensor.concierge_{id}_status` | Binary sensor | Diagnostic | `on` = problem (no data or data older than 1 month), `off` = OK |
  | `sensor.concierge_{id}_last_update` | Sensor | Diagnostic | Issue date printed on the latest bill — displayed as relative time ("hace 2 días") |
  | `sensor.concierge_{id}_bill` | Sensor | — | GC apartment portion (`$`) — alícuota % of building expense |
  | `sensor.concierge_{id}_funds_provision` | Sensor | — | Funds provision amount (`$`) — Bill × Funds % / 100 |
  | `sensor.concierge_{id}_subtotal` | Sensor | — | Subtotal Departamento (`$`) — Bill + Funds Provision |
  | `sensor.concierge_{id}_fixed_charge` | Sensor | — | Cargo Fijo (`$`) |
  | `sensor.concierge_{id}_total` | Sensor | — | Total del mes (`$`) — Subtotal + Hot Water + Cargo Fijo |
  | `sensor.concierge_{id}_hot_water_consumption` | Sensor | — | Hot Water consumption (`m³`) — from addon OCR or PDF Tier 1 |
  | `sensor.concierge_{id}_hot_water_cost_per_unit` | Sensor | — | Hot Water cost per m³ (`$/m³`) — from addon OCR or PDF Tier 1 |
  | `sensor.concierge_{id}_hot_water_amount` | Sensor | — | Hot Water charge (`$`) — from addon OCR, PDF Tier 1, or derived |
  | `sensor.concierge_{id}_hot_water_prev_reading` | Sensor | — | Hot Water previous meter reading (`m³`) — from addon OCR or PDF Tier 1 |
  | `sensor.concierge_{id}_hot_water_curr_reading` | Sensor | — | Hot Water current meter reading (`m³`) — from addon OCR or PDF Tier 1 |
  | `button.concierge_{id}_force_refresh` | Button | Configuration | Triggers an immediate email + PDF re-scan for this device; recomputes derived sensors as its final step |
  | `button.concierge_{id}_recalculate` | Button | Configuration | Recomputes formula-derived sensors from already-stored values (no email scan) |

  > **Hot Water** is a sub-account billed within the Common Expenses PDF,
  > there is no separate email for it.  Its five sensors are
  > populated automatically from the PDF text layer (Tier 1).

- 🪵 **Structured Email-Processing Logs** (v1.2.2): Every time the integration scans the
  mailbox it emits detailed log entries so you can verify whether each email was detected
  and why — see [Logging & Diagnostics](#-logging--diagnostics) for details.
- 📘 **Home Assistant Logbook task entries** (v1.3.10): Key integration tasks
  (startup, discovery scans, automatic polling, force refresh, recalculate and
  `set_value`) are now written to the **Registro/Logbook** timeline under the
  dedicated domain `concierge_ha_tasks`.
- 🔌 **Concierge addon integration** (v1.4.4): When the
  [Concierge OCR API addon](https://github.com/Geek-MD/Concierge_addon) is installed and
  running, **Gastos Comunes** and **Agua Caliente** PDF analysis automatically delegates
  to the addon's OCR REST API (PaddleOCR) instead of the built-in pdfminer extractor,
  improving accuracy on image-backed or non-standard PDFs. Starting in **v1.6.1**,
  the integration first requests the addon's built-in
  `coe_administraciones` structured template output for those PDFs. Starting in
  **v1.7.2**, an incomplete structured response is supplemented field by field
  from raw OCR and, if necessary, the internal extractor. Starting in
  **v1.7.3**, complete currency cells such as `$ 122.060`, nested values, and
  compatible template-field aliases are handled directly. If the addon is not
  installed, or if it is installed but not running,
  a **persistent notification** appears in Home Assistant immediately. If
  Supervisor reports that the addon is **starting** (or it is already
  **started** but its `/status` or `/health` endpoint is still not ready), the
  integration waits up to **5 minutes** before raising a startup-problem
  notification. All addon notices disappear automatically once the addon
  becomes healthy. Repeated recursive checks do not recreate the same addon
  notice unless the underlying addon state changes.

- 🧩 **Addon status sensor** (v1.5.1): A dedicated diagnostic sensor
  `sensor.concierge_services_addon_status` reports the Concierge OCR addon lifecycle on the integration update cycle
  (every 30 minutes by default; first check occurs ~5 minutes after HA startup). All state transitions are logged and persisted in the HA history.

  | State | Meaning |
  |---|---|
  | `unknown` | Supervisor data not yet available (transient, post-boot) |
  | `unsupported` | HA is not running under Supervisor |
  | `not_installed` | The addon is absent from Supervisor |
  | `installed` | The addon is installed but currently stopped |
  | `starting` | The addon is starting up |
  | `running` | The addon is started and healthy |

  When the addon is `running` and exposes `GET /status` (addon v0.3.1+), the sensor also
  exposes an **`addon_version`** extra state attribute with the addon's reported version string.
  If the add-on includes `scheduled_outputs` in `/status`, they are exposed as an additional
  `scheduled_outputs` attribute. For older addon versions the `/health` fallback is used and
  these attributes are not set.

- 📋 **Status Binary Sensor Attributes**: The `binary_sensor.concierge_{id}_status`
  entity always exposes the following attributes (missing values default to `0`):
  - Service identity: `service_id`, `service_name`, `service_type`, `friendly_name`, `icon`
  - Billing: `folio`, `billing_period_start`, `billing_period_end`, `customer_number`,
    `address`, `due_date`
  - When a PDF has been downloaded: `pdf_path`
  - **Electricity** extras: `tariff_code`, `connected_power`, `connected_power_unit`,
    `area`, `substation`, `pdf_url`
  - **Gas** extras: `pdf_url`
  - **Common Expenses** extras: `gross_common_expenses`, `gross_common_expenses_percentage`,
    `funds_provision_percentage`, `hot_water_amount`, `subtotal_consumo`,
    `previous_measure` (Agua Caliente prev meter reading), `actual_measure` (Agua Caliente curr meter reading)
- 📄 **Heuristic PDF Download**: Automatically downloads the billing PDF for each matched email:
  - If the email has a PDF attachment it is saved directly
  - Otherwise the HTML body is scanned for billing links (*"ver boleta"*, *"descargue su boleta"*, etc.) and the first valid PDF URL is downloaded
  - Files are saved as `{service_id}_{YYYY-MM}_{folio}.pdf` under `config/concierge_ha_integration/pdfs/`
  - The archive keeps the **12 most recent PDFs per service**, ordered by billing month
  - The reconstructed bill download URL is also exposed as the `pdf_url` sensor attribute (electricity and gas sensors)
- 🔧 **Device Architecture**: Each service appears as a separate device
- 📊 **Status Sensor**: Monitor email connection status in real-time

### 🚧 Coming Soon

- 📱 **Service Configuration UI**: Edit detected services after initial discovery
- 📈 **Historical Data**: Track billing history over time

---

## 🔧 Services (Actions)

### `concierge_ha_integration.force_refresh`

Forces an immediate email reading and PDF analysis for a single service device,
bypassing the regular 30-minute polling interval.

| Field | Required | Selector | Description |
|---|---|---|---|
| `device_id` | ✅ | `device` (integration filter) | The Concierge service device to refresh. Only devices from this integration are shown in the picker. |

> **UI filter** — the device picker automatically filters to show **only** devices that belong to
> `concierge_ha_integration`.  Devices from other integrations or domains are never listed.

#### Usage examples

**Developer Tools → Actions:**
```yaml
action: concierge_ha_integration.force_refresh
data:
  device_id: "abc123def456abc123def456"   # HA device registry ID
```

**Automation / Script:**
```yaml
action: concierge_ha_integration.force_refresh
target: {}
data:
  device_id: "{{ device_id('sensor.concierge_enel_total_amount') }}"
```

#### Per-device button entity

Each service device also exposes a `button.concierge_{service_id}_force_refresh` entity
(category: **Configuration**).  Pressing the button from the device detail page
(**Settings → Devices & Services → *device name***) triggers the same targeted refresh
without any scripting or service call.  Its final step automatically calls the
*Recalculate* logic — see below.

---

### `concierge_ha_integration.recalculate`

Recomputes all formula-derived sensors for a Concierge service device using the
values **already stored** in the coordinator — without opening an IMAP connection
or downloading any PDF.

Useful after a manual `set_value` correction: instead of waiting for the next
polling cycle or pressing *Force Refresh*, pressing *Recalculate* immediately
propagates the corrected input value into all formula sensors (e.g. updating
`cargo_fijo` instantly recalculates the complete monthly total from
`subtotal_departamento + hot_water_amount + cargo_fijo`).

| Field | Required | Selector | Description |
|---|---|---|---|
| `device_id` | ✅ | `device` (integration filter) | The Concierge service device to recalculate. Only devices from this integration are shown. |

> **UI filter** — the device picker automatically filters to show **only** devices that
> belong to `concierge_ha_integration`.

#### Usage examples

**Developer Tools → Actions:**
```yaml
action: concierge_ha_integration.recalculate
data:
  device_id: "abc123def456abc123def456"   # HA device registry ID
```

**Automation / Script:**
```yaml
action: concierge_ha_integration.recalculate
data:
  device_id: "{{ device_id('sensor.concierge_common_expenses_total') }}"
```

#### Per-device button entity

Each service device exposes a `button.concierge_{service_id}_recalculate` entity
(category: **Configuration**).  Pressing it from the device detail page triggers
the recomputation immediately without any scripting or service call.

---

### `concierge_ha_integration.set_value`

Forces a specific value for a named attribute of a Concierge service entity and
applies it as a **manual override** in memory. The correction is applied
immediately. The overridden sensor will show
`extraction_confidence = 100`.

Formula-derived sensors (e.g. `sensor.concierge_gastos_comunes_total`, which
represents `subtotal_departamento + hot_water_amount + cargo_fijo`) are
**automatically recalculated** when any of their inputs change.

| Field | Required | Selector | Description |
|---|---|---|---|
| *(target)* | ✅ | `entity` (integration filter) | **Exactly one** entity belonging to the target Concierge service. Only entities from this integration are shown. |
| `attribute` | ❌ | `text` | Internal attribute key to override (e.g. `fixed_charge`, `gastos_comunes_amount`). When omitted the key is inferred automatically from the entity's unique_id. |
| `value` | ✅ | `text` | The correct value (e.g. `9638`). |

> **UI filter** — the entity picker automatically filters to show **only** entities that belong to
> `concierge_ha_integration`.  Entities from other integrations are never listed.

> **Single entity** — only one entity may be targeted per call.  Selecting multiple entities
> raises an error.

#### Usage examples

**Developer Tools → Actions:**
```yaml
action: concierge_ha_integration.set_value
target:
  entity_id: sensor.concierge_gastos_comunes_fixed_charge
data:
  attribute: fixed_charge   # optional — inferred from entity when omitted
  value: "9638"
```

**Automation / Script:**
```yaml
action: concierge_ha_integration.set_value
target:
  entity_id: sensor.concierge_gastos_comunes_fixed_charge
data:
  value: "9638"
```

---

## 📋 Prerequisites

### Concierge OCR API addon (recommended)

For the best extraction quality on **Gastos Comunes** and **Agua Caliente** PDFs,
install the [Concierge OCR API addon](https://github.com/Geek-MD/Concierge_addon).

Generate a private API token with `openssl rand -hex 32`, paste it into the
add-on's `api_token` option, then enter the same value under **Settings → Devices
& Services → Concierge HA Integration → Configure → Concierge addon API token**.
Never publish this token or place it in a URL.

The addon runs a local PaddleOCR REST API on port `8099` that the integration
automatically detects and uses.  Installation steps:

1. Add the addon repository in Home Assistant:
   **Settings → Add-ons → Add-on Store → ⋮ → Repositories →** add
   `https://github.com/Geek-MD/Concierge_addon`
2. Install **Concierge OCR API** and start it.
3. The integration will automatically switch to addon-based OCR on the next
   polling cycle (or after pressing **Force Refresh** on the device).

> If the addon is not installed or not running, the integration falls back to
> the internal pdfminer extractor and creates a persistent HA notification
> suggesting installation.  The notification is dismissed automatically once
> the addon is detected.  A **3-minute startup grace period** is observed on
> every HA start, so that a freshly installed addon has time to initialise
> before being considered absent.

**OCR fallback logs (v2.0.2).** When add-on OCR leaves sensor data incomplete,
the integration logs the switch to its internal extractor at info level. It
issues a warning listing missing fields only if required values are still
unavailable after extraction. For Gastos Comunes, those values are the bill
amount, subtotal, fixed charge, and total. A standalone Agua Caliente service
checks consumption, cost per m³, and amount. This change works with the existing
add-on.

### Hot Water extraction

Five sensors under each **Gastos Comunes** device report Agua Caliente (hot water)
data extracted from the same "Nota de Cobro" PDF:
`hot_water_consumption`, `hot_water_cost_per_unit`, `hot_water_amount`,
`hot_water_prev_reading`, `hot_water_curr_reading`.

#### How the extraction pipeline works

For every Gastos Comunes bill that arrives, the integration:

1. **Check addon availability** — on Home Assistant Supervisor installs, the integration checks the `concierge_ocr` addon state from Supervisor metadata first and then probes `GET /status` (addon v0.3.1+) using the addon hostname when available (falling back to `GET /health` for older addons and to `http://localhost:8099` outside Supervisor).
   - **Force Refresh always retries OCR** for Gastos Comunes and Agua Caliente, even if this health probe fails or has a stale negative result; a failed OCR request then continues through the internal fallback.
   - If `/status` reports `scheduled_outputs`, the integration uses that list to decide whether to request the structured `coe_administraciones` output or go directly to raw OCR.
   - **Addon available →** steps 2–3 use PaddleOCR via the addon REST API.
   - **Addon not available →** steps 2–3 use the internal pdfminer extractor.
2. **Extract PDF content** — text is obtained from the PDF (addon OCR or pdfminer).
3. **Extract billing + hot-water fields** — values are parsed from the extracted
   text. An incomplete structured addon result is supplemented from raw OCR and
   then the internal extractor.
4. **Finalize and derive fields** — bill and funds are validated against the
   building total, alícuota and funds percentage; subtotal and the complete
   monthly total are then recalculated.
5. **Sensors updated** — `hot_water_consumption`, `hot_water_cost_per_unit`,
   `hot_water_amount`, `hot_water_prev_reading`, and `hot_water_curr_reading`
   are written to Home Assistant. Force Refresh preserves any previous valid
   sensor value that a partial extraction omitted.

---

## 🛠 Installation

### Before you install

No OCR.space API key is required.

For the best Gastos Comunes / Hot Water OCR accuracy, also install the
[Concierge OCR API addon](https://github.com/Geek-MD/Concierge_addon)
(see [Prerequisites](#-prerequisites) above). It is optional — the integration
works without it using the built-in pdfminer extractor.

### Option 1: Marketplace (Home Assistant 2026.11 or newer)

1. Install and configure the required Concierge OCR API add-on first.
2. Go to **Settings → Marketplace**.
3. Search for **Concierge HA Integration**, select **Install**, and confirm the version.
4. Complete setup when Home Assistant opens the integration page.

### Option 2: HACS (Home Assistant 2026.10 or older)

1. Open HACS in Home Assistant
2. Go to **Integrations → Custom Repositories**
3. Add this repository:
   ```
   https://github.com/Geek-MD/Concierge_HA_Integration
   ```
   Select type: **Integration**
4. Install and restart Home Assistant
5. Go to **Settings → Devices & Services → Add Integration** and select **Concierge HA Integration**

---

### Option 3: Manual installation

1. Download this repository
2. Copy the `custom_components/concierge_ha_integration/` folder to your Home Assistant `config/custom_components/` directory
3. Restart Home Assistant
4. Add the integration through the UI and search for **Concierge HA Integration**

---

## ⚙️ Configuration

All configuration is done through the user interface:

### Step 1: IMAP Credentials

1. Go to **Settings** → **Devices & Services**
2. Click the **+ Add Integration** button
3. Search for **Concierge HA Integration**
4. Enter your email account details:
   - **IMAP Server**: Your IMAP email server
   - **IMAP Port**: The IMAP port (default: `993`)
   - **Email**: Your email address
   - **Password**: Your password or app password

### Step 2: Finalize Setup

After validating credentials, configure:
- **Friendly Name**: A descriptive name for this integration (e.g., "Home Bills", "Casa Principal")

### Step 3: Add Service Devices

Once the integration is set up, service devices can be added in two ways:

#### 🔎 Automatic Discovery (recommended — requires HA 2025.4+)
Right after setup the integration scans your inbox for service providers.
Discovered services appear on the **Concierge HA Integration** integration card as
**"Discovered: {service_name}"** — click the card to confirm and the device is added
automatically. During confirmation, set the provider's **Billing interval (months)**
(for example, `2` for a provider that bills every two months). The scan repeats every
hour so newly-arrived bills are noticed.

#### ➕ Manual Addition
Use the **ADD DEVICE** button on the integration card:
- The integration scans your inbox and shows available service providers
- Select a service to add it as a device
- Set its **Billing interval (months)** from 1 to 24 (the default is `1`)
- Repeat for each service you want to track
- Each service can be reconfigured later via its device page to change its name or
  billing interval and customer/account number without removing and adding the device again

#### Hot water included in common expenses

If a common-expenses receipt includes hot-water data, the panel automatically
shows **Hot Water** as a separate service, with its own monthly cost chart and
its consumption, unit price, amount and meter-reading entities. The existing
sensors retain their IDs and remain linked to the source device in Home Assistant.
No extra service needs to be configured.

The common-expenses chart deducts the identified hot-water charge so the two
charts do not count the same amount twice. The total-receipt entity keeps the
full payable amount, and the shared PDF stays under Common Expenses. On upgrade,
the common-expenses chart history is rebuilt from available inbox messages to
separate the two costs. Both histories follow the source service's customer filter.

#### Filter bills by customer number

When the same provider emails bills for multiple addresses, enter the **Customer /
account number** for your current address when adding or reconfiguring its service
device. You can find it on your bill. Leave the field empty to accept every account.
The integration compares the number extracted from the email and PDF, ignoring
spaces, dots and hyphens while preserving leading zeros and check digits. With a
filter configured, bills with another number or no readable number are skipped,
and scanning continues to find a matching bill. The integration does not select an
account automatically, since it cannot determine which address is your current one.

Changing the filter rebuilds that service's 24-month chart from available inbox
messages and uses a separate PDF archive for the selected account. Previously
saved PDFs remain on disk but are excluded from that account's panel. Services
without a configured customer number retain their existing behavior.

> **Note**: Only one Concierge HA Integration instance is allowed per Home Assistant installation
> (`single_config_entry`). To monitor a different email account, reconfigure the existing
> entry using the **CONFIGURE** button.

### Configuration Examples

#### Gmail
- **IMAP Server**: `imap.gmail.com`
- **IMAP Port**: `993`
- **Email**: `youremail@gmail.com`
- **Password**: Use an [app password](https://support.google.com/accounts/answer/185833)

#### Outlook/Hotmail
- **IMAP Server**: `outlook.office365.com`
- **IMAP Port**: `993`
- **Email**: `youremail@outlook.com`
- **Password**: Your account password

#### Yahoo Mail
- **IMAP Server**: `imap.mail.yahoo.com`
- **IMAP Port**: `993`
- **Email**: `youremail@yahoo.com`
- **Password**: Use an [app password](https://help.yahoo.com/kb/generate-manage-third-party-passwords-sln15241.html)

---

## 📊 What Gets Created

After configuration, the integration creates:

### Hub Device

The integration creates a hub device (named after the configured friendly name, manufacturer: "Concierge Services", model: "Hub") that represents the main IMAP connection and coordinator. Two sensors are attached to this device:

- **Connection Status Sensor**
  - **Entity ID**: `sensor.concierge_services_status`
  - **State**: `OK` or `Problem`
  - **Attributes**: `email`, `imap_server`, `imap_port`

- **Addon Status Sensor** (Diagnostic)
  - **Entity ID**: `sensor.concierge_services_addon_status`
  - **State**: one of `unknown`, `unsupported`, `not_installed`, `installed`, `starting`, `running`
  - **Attributes**: `addon_version` (version string reported by `GET /status`, present only when addon v0.3.1+ is running), `scheduled_outputs` (list of output/template IDs reported by `GET /status`, when available)
  - **Purpose**: reports the Concierge OCR addon lifecycle state

### Service Devices (Auto-detected or manually added)
One device per configured service (e.g., "Aguas Andinas", "Enel", "Metrogas"), each
with five entities:

#### Diagnostic: Status Binary Sensor
- **Entity ID**: `binary_sensor.concierge_{service_id}_status`
- **State**: `on` (Problem — no bill data found or the last update is older than the service's configured billing interval) / `off` (OK — data retrieved within that interval)
- **Attributes**: configured `billing_interval_months`, billing metadata (folio, period, address, due date, pdf_path), and
  service-type-specific fields (pdf_url, electricity breakdowns, water components, etc.)

#### Diagnostic: Last Update Sensor
- **Entity ID**: `sensor.concierge_{service_id}_last_update`
- **State**: Full ISO 8601 datetime derived from the issue date printed on the
  latest bill. The email `Date` header is never used for this state.

#### Consumption Sensor
- **Entity ID**: `sensor.concierge_{service_id}_consumption`
- **Unit**: `m³` (gas/water) or `kWh` (electricity)

#### Cost Per Unit Sensor
- **Entity ID**: `sensor.concierge_{service_id}_cost_per_unit`
- **Unit**: `$/m³` (gas) or `$/kWh` (electricity); `None` for water/unknown

#### Total Amount Sensor
- **Entity ID**: `sensor.concierge_{service_id}_total_amount`
- **Unit**: `$`

---

## 🚀 Development Status

- ✅ IMAP account configuration through UI
- ✅ Two-step configuration (credentials + friendly name)
- ✅ Real-time credential validation
- ✅ Secure credential storage
- ✅ Interface in Spanish and English
- ✅ HACS compatibility
- ✅ Status sensor: `sensor.concierge_services_status` (`OK` / `Problem`)
- ✅ Automatic service detection from inbox
- ✅ Support for detecting multiple service types (electricity, gas, water)
- ✅ Service-specific device creation via ADD DEVICE button
- ✅ MQTT-style architecture: email as hub, services as subentry devices
- ✅ Options flow: CONFIGURE button to update IMAP credentials without reinstalling
- ✅ Subentry reconfigure: update the service name and its 1–24 month billing interval from the device page
- ✅ Automatic migration (v0.5.1): upgrading from older versions no longer requires reinstalling
- ✅ Automatic discovery (v0.5.2): inbox is scanned periodically; new services surface in the integration card for one-click confirmation (requires HA 2025.4+)
- ✅ Heuristic PDF download: attachment → billing link in HTML → plain-text URL
- ✅ Deterministic PDF filename: `{service_id}_{YYYY-MM}_{folio}.pdf`
- ✅ PDF archive retention: keeps up to 12 PDFs per service
- ✅ Billing attribute extraction from email body and PDF (folio, billing period, amounts, consumption, customer number, address, due date, etc.)
- ✅ PDF content analysis: extracts structured billing data from downloaded PDFs (Enel, Metrogas)
- ✅ `pdf_url` attribute on electricity and gas status binary sensors — exposes the bill download URL; correctly populated even when the PDF is already cached (v0.7.10)
- ✅ Metrogas/fidelizador.com bill URL reliably extracted from the plain-text email body via the `[image: Ver boleta]` marker and raw QP-line reconstruction (v0.7.13)
- ✅ acepta.com Custodium multi-hop PDF download: follows the full chain (fidelizador tracking URL → outer wrapper → Custodium JS page → PdfView "no plugin" page → PDF); handles percent-encoded hrefs, extra rendering parameters, and root-relative paths (v0.7.15)
- ✅ Per-service entity architecture (v0.7.0): each service device exposes `binary_sensor.concierge_{id}_status` (Diagnostic) + `sensor.concierge_{id}_last_update` (Diagnostic) + `sensor.concierge_{id}_consumption` + `sensor.concierge_{id}_cost_per_unit` + `sensor.concierge_{id}_total_amount`
- ✅ `sensor.concierge_{id}_last_update` holds the full ISO 8601 bill datetime (v0.7.1)
- ✅ `set_value` manual-override service (v0.9.0): forces a correct value for any named attribute of a Concierge entity; entity picker is filtered to Concierge HA Integration only; `extraction_confidence` is set to 100 on overridden sensors (v0.9.3: entity selection moved to HA `target` so `attribute` and `value` render as proper form inputs in the UI; v0.9.4: restricted to exactly one entity per call; formula-derived sensors auto-recalculate when an input changes)
- ✅ `force_refresh` service (v0.8.4): forces immediate email scan + PDF analysis for a single device; device picker is filtered to Concierge HA Integration only
- ✅ Per-device *Force Refresh* button entity (v0.8.4): `button.concierge_{id}_force_refresh` appears in the device Configuration panel; pressing it triggers the same targeted refresh as the service
- ✅ Agua Caliente sensors on the Gastos Comunes device (v0.9.5): five dedicated sensor entities (`consumption`, `cost_per_unit`, `amount`, `prev_reading`, `curr_reading`) are automatically created for every Gastos Comunes service and populated from the same "Nota de Cobro" PDF text layer — no separate "Agua Caliente" service device is required or supported, since the hot-water data lives exclusively inside the Gastos Comunes email/PDF
- ✅ **Gastos Comunes PDF extraction generalised for any building (v1.1.0)**: alícuota, fondos, and building-total patterns were previously hard-coded to the reference building's values; they now match any building's Nota de Cobro regardless of alícuota magnitude, fondos percentage, or total size; the three-amounts fallback is scoped to the breakdown section to prevent false matches
- ✅ **Forwarded-email detection fixed (v1.2.1)**: a new fifth strategy (`service-type-pattern-fallback`) iterates the canonical `SERVICE_PATTERNS` list so that Spanish-language keywords ("gastos comunes", "aguas andinas", "metrogas", …) are recognised regardless of the sender address, fixing cases where bills forwarded through Gmail or other generic webmail providers were silently missed
- ✅ **Structured email-processing logs (v1.2.2)**: every mailbox scan now emits `INFO`-level entries for each matched email (from, subject, date, **detection strategy**), extracted attributes (email body and PDF), and PDF emission-date overrides; `DEBUG`-level entries cover every email evaluated and every non-match — see [Logging & Diagnostics](#-logging--diagnostics)
- ✅ **Registro/Logbook task timeline (v1.3.10)**: the integration now publishes task entries to Home Assistant Logbook under `concierge_ha_tasks` for startup, discovery, automatic IMAP polling, force refresh, recalculate and manual `set_value` operations
- ✅ **Concierge addon integration (v1.4.1)**: when the [Concierge OCR API addon](https://github.com/Geek-MD/Concierge_addon) is installed and running, Gastos Comunes and Agua Caliente PDF analysis delegates to the addon's PaddleOCR REST API instead of the internal pdfminer extractor; detection is now Supervisor-aware and the persistent HA notification is dismissed correctly on Supervisor-based installs
- ✅ **Addon startup grace period (v1.4.2)**: a 3-minute grace period is now observed after HA starts before the "addon not installed" persistent notification is created, preventing false positives when the addon is installed but has not finished starting yet
- ✅ **Reliable Gastos Comunes refresh and reconciliation (v1.7.2)**: incomplete
  structured responses are supplemented with raw OCR/internal extraction,
  bill/funds/subtotal/total values are arithmetically reconciled, false
  three-amount matches in the totals block are rejected, and Force Refresh
  preserves previously valid values omitted by a partial extraction
- ✅ **Structured Gastos Comunes compatibility (v1.7.3)**: currency cells are
  parsed without silently becoming zero, while nested fields and compatible
  template-key aliases continue populating the corresponding sensors

### 🔮 Future Enhancements
- Enhanced attribute display in sensor states
- Historical billing data tracking
- Consumption trends and analytics
- Payment reminders and automations

---

## 🔍 Logging & Diagnostics

Starting with **v1.2.2**, the integration emits structured log entries every time it
scans the mailbox for a service.  These entries let you confirm:

- which emails were evaluated,
- which one matched and **why** (detection strategy),
- what data was extracted from the email body and from the PDF.

### Enabling the logs

Add the following to your `configuration.yaml` and restart Home Assistant:

```yaml
logger:
  default: warning
  logs:
    custom_components.concierge_ha_integration: debug
```

Use `info` instead of `debug` if you only want the match/extraction lines without
the per-email evaluation noise.

### Logbook task entries (Registro)

Starting with **v1.3.10**, Concierge also writes task-level entries to Home
Assistant **Logbook / Registro** using the dedicated domain
`concierge_ha_tasks`. This lets you follow what the integration did over time
without enabling verbose logger output.

### Log levels

| Level | When emitted | Example message |
|-------|-------------|-----------------|
| `DEBUG` | Every email fetched from the mailbox | `Concierge Services [Gas]: evaluating email — from='...', subject='...'` |
| `DEBUG` | Email did **not** match the service | `Concierge Services [Gas]: email did not match — from='...', subject='...'` |
| `INFO` | Email **matched** — shows which strategy triggered it | `Concierge Services [Gas]: email matched via strategy 'sender-domain' — from='facturas@metrogas.cl', subject='Boleta Marzo 2026', date='...'` |
| `INFO` | Attributes extracted from the email body | `Concierge Services [Gas]: attributes extracted from email body — total_amount=45230, consumption=18.3` |
| `INFO` | PDF attachment found and being processed | `Concierge Services [Common Expenses]: PDF found at '/config/.../gc_2026-04.pdf' — extracting additional attributes` |
| `INFO` | Addon OCR API used for PDF analysis | `Concierge Services [Common Expenses]: using Concierge addon OCR API for PDF '/config/.../gc_2026-04.pdf'` |
| `INFO` | Attributes extracted from the PDF | `Concierge Services [Common Expenses]: attributes extracted from PDF — subtotal=95000, cargo_fijo=9638, ...` |
| `INFO` | `last_updated` sourced from the bill's issue date | `Concierge Services [Common Expenses]: last_updated sourced from bill emission date '15-04-2026'` |
| `WARNING` | A matched bill has no recognisable issue date | `Concierge Services [Gas]: matched bill has no recognisable emission date; status remains a problem` |
| `DEBUG` | Matching email found but no PDF attachment | `Concierge Services [Gas]: no PDF attachment found in matching email` |
| `WARNING` | No matching email found after scanning the last 100 messages | `No matching email found for service 'Gas' (id: gas) in the last N emails` |

### Detection strategies (in order)

The integration tries five strategies to decide whether an email belongs to a
configured service.  The strategy name appears in the `INFO` match log line:

| Strategy | How it works |
|---|---|
| `sender-domain` | The sender's domain matches the domain recorded in the sample e-mail, and the domain is not a generic webmail provider (Gmail, Hotmail, …) |
| `service-name-keywords` | Every significant word (> 3 chars) from the service name appears in the combined email text |
| `service-id-pattern` | The service ID slug matches a whole-word pattern in the email text |
| `sample-subject-keywords` | At least one unique keyword from the sample subject is found in the email (handles forwarded bills) |
| `service-type-pattern-fallback` | A canonical Spanish-language pattern for this service type (e.g. *"gastos comunes"*, *"aguas andinas"*) matches the email text — last resort for forwarded emails via generic webmail providers |

---

## 📓 Notes

- The integration currently detects services automatically from your inbox
- Services are identified using targeted pattern matching on billing emails
- Works with both emails that carry a PDF attachment and emails that only contain a download link in the HTML body
- Bill PDFs are downloaded automatically to `config/concierge_ha_integration/pdfs/`, keeping up to 12 per service. A manual refresh keeps the existing archive.
- All credentials are stored securely in Home Assistant
- It is recommended to use app passwords instead of your main password
- Only one instance is allowed per Home Assistant installation — use the **CONFIGURE** button to change the monitored email account

---

## 📜 License

MIT License. See [LICENSE](https://github.com/Geek-MD/Concierge_HA_Integration/blob/main/LICENSE) for details.

---

<div align="center">
  
💻 **Proudly developed with GitHub Copilot and ChatGPT Codex** 🚀

</div>
