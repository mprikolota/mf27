# Home Assistant configuration (MF27)

YAML-first [Home Assistant](https://www.home-assistant.io/) configuration for this household. Integrations that support the UI are still configured there; this repository holds the parts kept under version control.

## Goals

The main focus of this project is to **monitor, control, and automate electricity production and consumption**, including **EV charging**. That covers:

- Whole-house import/export and power flows (dashboards, history, alerts)
- Coordinating the main hybrid inverter, balcony systems, and flexible loads
- Using spot or dynamic prices where available to shift consumption

## Energy hardware (site overview)

| Role | Equipment | Notes |
|------|-----------|--------|
| **Grid / house meter** | [Tibber Pulse](https://www.tibber.com/) | House-level electricity meter (import and export) and **current electricity price** in Home Assistant |
| **Main PV + battery** | QCells **Q.VOLT HYB-G3 3P** hybrid inverter | **2× MPPT** strings, **~7.6 kWp** PV, **~12 kWh** battery; cloud/API data ingested via REST + templates ([`templates/qcells.yaml`](templates/qcells.yaml)) |
| **Balcony plant 1** | **Anker Solix** (Balkonkraftwerk) | **4× ~500 Wp** panels (max 2000 Wp DC), **~3.2 kWh** battery; AC output **legally limited to 800 W** (German Balkonkraftwerk regulation). Battery charges **solar-only** (no AC charging). See pricing notes below. |
| **Balcony plant 2** | **Marstek Jupiter C plus** | **4× ~500 Wp** panels, **~5.12 kWh** battery; PV/battery helpers in [`templates/marstek.yaml`](templates/marstek.yaml), power bands in automations |

### Pricing & legal constraints

- **Tibber** provides the **consumption (grid import) price** only. The feed-in tariff is a **fixed 8.2 ct/kWh** — set in the utility/provider contract, not via Tibber.
- **Anker Solix (Balkonkraftwerk):** AC feed-in is capped at **800 W** by German regulation, regardless of DC panel capacity (up to 2000 Wp). Batteries charge **only from solar** — no AC (grid) charging is supported.
- Optimization goal: maximize self-consumption — excess solar first charges batteries; when batteries are full and house load is low, the 800 W AC limit caps feed-in, and any surplus DC power is curtailed.

EV charging (e.g. Niro, Soul) appears on the energy dashboard alongside these sources; **evcc_intg** in `custom_components/` may be used for charger control or telemetry—confirm in your UI if you rely on it.

## Repository layout

| Path | Purpose |
|------|---------|
| [`configuration.yaml`](configuration.yaml) | Core config: `default_config`, frontend themes, REST QCells sensor, templates, daily grid `utility_meter`, Lovelace **QCells QHome** dashboard registration |
| [`automations.yaml`](automations.yaml) | Automations (solar-aware charging, bathroom dryer, greenhouse, Anker Solix, Marstek, Tibber-driven loads) |
| [`templates/`](templates/) | Template sensors merged via `!include_dir_merge_list` (`qcells.yaml`, `marstek.yaml`) |
| [`scripts.yaml`](scripts.yaml) / [`scenes.yaml`](scenes.yaml) | Scripts and scenes (placeholders if empty) |
| [`blueprints/`](blueprints/) | Automation blueprints |
| [`lovelace/`](lovelace/) / [`ui-lovelace.yaml`](ui-lovelace.yaml) | Dashboard YAML; **QHome-style** view: [`lovelace/dashboards/qhome.yaml`](lovelace/dashboards/qhome.yaml) |
| [`www/`](www/) | Static files for the frontend (images, etc.) |
| [`custom_components/`](custom_components/) | Custom integrations (see below) |
| [`secrets.yaml.example`](secrets.yaml.example) | Example secrets; copy to `secrets.yaml` on the HA host (never commit real secrets) |
| [`.gitignore`](.gitignore) | Excludes `secrets.yaml`, `.storage/`, databases, logs, and other runtime data |

On the Home Assistant machine, this tree normally lives under the configuration directory (often `/config` or `~/.homeassistant`), depending on your install type.

## Custom components

These folders are vendored or manually installed integrations:

- **anker_solix** — Anker Solix / Solarbank (scheduling, sensors)
- **evcc_intg** — EVCC-related integration
- **hacs** — [HACS](https://hacs.xyz/) (custom integration store)
- **kia_connect** — Kia vehicle connectivity
- **meross_lan** — Meross devices over LAN
- **tuya_local** — Local Tuya device profiles

After pulling updates, restart Home Assistant (or reload the specific integration) so new Python or translation files are picked up.

## First-time setup

1. Copy or symlink this repository into your Home Assistant **configuration** directory.
2. Copy secrets template and edit:
   ```bash
   cp secrets.yaml.example secrets.yaml
   ```
   Set `qcells_cloud` to your QCells cloud API URL (or the full resource URL your REST sensor expects). Add any other keys your instance needs as you introduce them.
3. Ensure a `themes/` directory exists if you use `frontend: themes: !include_dir_merge_named themes` (create it on the HA host if it is not in Git).
4. Check the configuration, then restart:
   - **Developer tools → YAML → Check configuration**
   - **Settings → System → Restart**

## Configuration highlights (YAML ↔ hardware)

- **Tibber Pulse** — Whole-house power and price entities (e.g. production for load-shifting automations: `sensor.tibber_pulse_mf27_power_production` in [`automations.yaml`](automations.yaml)); configure the Tibber integration in the UI for full meter and pricing data.
- **QCells (main system)** — REST sensor in [`configuration.yaml`](configuration.yaml) (`!secret qcells_cloud`, `timeout: 45`); derived sensors and labels in [`templates/qcells.yaml`](templates/qcells.yaml) retain their last value while the cloud sensor is unavailable (device/state classes aligned with the Energy dashboard where applicable).
- **Anker Solix** — `anker_solix.set_solarbank_schedule` in automations; consolidated `choose` action in `solix_preset_auto` applies preset bands. AC output capped at 800 W (Balkonkraftwerk regs). Battery solar-only, no AC charging.
- **Marstek Jupiter C plus** — PV total and derived battery power in [`templates/marstek.yaml`](templates/marstek.yaml); solar bands use `sensor.marstek_garage_total_pv_power`.

Entity IDs in YAML are tied to this installation; if you rename entities in the UI, update the matching YAML.

### Winter mode (Anker Solarbank 2)

`input_boolean.winter_mode` switches the Solarbank 2 system load preset into a discharge-suppressing winter profile. The price-driven automation `automation.solix_home_preset_based_on_tibber_price_level` (config id `solix_preset_price_based`) re-evaluates the preset on price-level changes, on Home Assistant start, and immediately when the toggle changes.

| Price level | Winter off | Winter on |
|---|---:|---:|
| `very_expensive` | 300 W | 300 W |
| `expensive` | 200 W | 200 W |
| `normal` | 100 W | **0 W (no discharge)** |
| `cheap`, `very_cheap` | 0 W | 0 W |

A 0 W preset means the station does not discharge the battery to cover house load; grid power is used instead. Expensive hours still discharge (200/300 W), and the station's own `soc_min` (10 %) remains the lower bound — no extra SOC guard was added. The solar-based automation `solix_preset_auto` must stay disabled: both automations write the same preset. During a peak price period, 100 W is added to the resulting preset (see **Peak price period** below).

### Winter mode (Marstek Jupiter C plus)

The same `input_boolean.winter_mode` is used by `automation.marstek_home_preset_based_on_tibber_price_level` (config id `marstek_preset_price_based`), which writes `number.hame_energy_jpls_8h_009c1732de0f_time_period_0_power` (0–800 W) on the HAME JPLS-8H. It re-evaluates on price-level changes, on Home Assistant start, and immediately when the toggle changes.

| Price level | Winter off | Winter on |
|---|---:|---:|
| `very_expensive` | 400 W | 400 W |
| `expensive` | 300 W | 300 W |
| `normal` | 150 W | **0 W (no discharge)** |
| `cheap`, `very_cheap` | 0 W | 0 W |

Rationale: in winter there is too little PV to recharge the batteries, so normal-price hours should not drain them further; expensive hours still discharge. No separate SOC guard was added. The five solar-band Marstek automations (`01`–`05`) are deliberately off because they write the same preset number. During a peak price period, 100 W is added to the resulting preset (see **Peak price period** below).

### Marstek/HAME working mode (avoiding app overrides)

The Marstek Jupiter C plus / HAME JPLS-8H storage must stay in **Manual** working mode (`select.hame_energy_jpls_8h_009c1732de0f_working_mode` = `Manual`; the listed options are `Automatic`, `Manual`, `AI`). Per the hm2mqtt device documentation:

- **Manual** makes the device follow its time-period schedule. `marstek_preset_price_based` writes the price-based preset to period 0 (`number.hame_energy_jpls_8h_009c1732de0f_time_period_0_power`, all days 00:00–23:59).
- **Automatic** follows the CT/meter in real time and ignores the time-period preset.
- **AI** follows a plan fetched from the Marstek cloud.

For the Home Assistant preset to take effect, period 0 must also be **enabled** (`switch.hame_energy_jpls_8h_009c1732de0f_time_period_0_enabled` = `on`). Writing the power number alone does not enable the period; `marstek_preset_price_based` therefore turns this switch back on whenever it is off. Keep the device in Manual mode with period 0 enabled, and change the preset power only from Home Assistant. Changing the working mode or the time-period schedule in the Marstek app overrides the Home Assistant control.

### Load-aware preset cap (Anker + Marstek)

`automation.solix_preset_price_based` and `automation.marstek_preset_price_based` compute their price/winter/peak/best-price targets independently, then cap the **combined** Anker + Marstek preset to the true house load:

- `budget = max(0, sensor.total_house_load − 50 W)` (50 W safety margin for sensor lag/noise)
- If both targets fit within `budget`, both are written unchanged.
- Otherwise they are scaled proportionally to `budget`, floored to **50 W steps** (Anker's number step is 10 W, Marstek's 1 W; 50 W is used for both), and any leftover full 50 W step goes to the device with the larger fractional remainder (ties go to Anker).
- Best price still forces both to `0 W`; peak still adds `100 W` to each target before the cap.

`sensor.total_house_load` is the `min_max` sum of the SolaX residual house load plus Anker AC home power plus HAME combined power, so it represents true house consumption and is invariant to how much the batteries discharge (`sensor.solax_4_inverter_house_load` is the residual and goes negative when the batteries export). That is why the cap is applied to the **sum** of both presets rather than per device against the same load value. Both automations also re-evaluate every **5 minutes** (`time_pattern`) so the cap reacts to load changes between price events, and only call `number.set_value` when the computed value differs from the current preset to avoid unnecessary Anker cloud API calls.

### Best price period (Anker, Marstek, SolaX)

While `binary_sensor.mf27_best_price_period` is `on`, battery discharge is suppressed on all three systems:

- **Anker Solarbank 2** — `solix_preset_price_based` forces the system load preset to **0 W**
- **Marstek/HAME** — `marstek_preset_price_based` forces the period-0 power preset to **0 W**
- **SolaX** — `solax_min_soc_price_based` forces `number.solax_4_inverter_selfuse_discharge_min_soc` to **100 %**

All three automations also trigger on best-period `on`/`off` transitions. When the period ends, the normal price-level and winter-mode logic resumes automatically. Best price wins over peak: if both are on, the presets stay 0 W and SolaX Min SOC stays 100 %. Rationale: a best price period is the cheapest grid window, so stored energy should be preserved instead of being discharged to cover house load.

### Peak price period (day's most expensive block)

`binary_sensor.mf27_peak_price_period` marks the day's most expensive price block. It is independent of `sensor.mf27_current_price_level`, so a peak block can still be rated `normal`. While it is `on`:

| System / load | Peak action | Automation |
|---|---|---|
| Soul & Niro chargers | Both sockets forced **off**; also switched off again if turned on during peak | `automation.tibber_price_control_soul_niro_sockets` |
| Anker Solarbank 2 preset | **+100 W** added to the computed preset (`0 W` → `100 W`) unless best price forces `0 W` | `automation.solix_home_preset_based_on_tibber_price_level` |
| Marstek/HAME period-0 power | **+100 W** added to the computed preset (`0 W` → `100 W`) unless best price forces `0 W` | `automation.marstek_home_preset_based_on_tibber_price_level` |
| SolaX self-use discharge min SOC | **20 %**, or **10 %** when price level is `very_expensive`; best price `100 %` still wins | `automation.solax_min_soc_based_on_tibber_price_level` |
| Trockner UG | Plug turned **off** only after power stays below 10 W for 5 minutes while a peak is active or starts within 3 hours; turned **on** only when peak is `off` and the next peak is more than 3 hours away; untouched if peak data is unavailable | `automation.trockner_ug_tibber_price_control` |
| Wolf heating relay (WPM-1 E1 dry contact) | `switch.technic_room_shelly_heating` forced **off** during peak and **on** otherwise; syncs on Home Assistant start and only acts on an explicit `on`/`off` peak state | `automation.heat_pump_lockout_heating_on_peak_price_period` |

Rationale: during the day's most expensive block, avoid flexible consumption (EV charging, dryer, heating) and let storage supply the house load instead of holding charge, while still preserving the battery for best-price windows. All six peak-period automations trigger on peak `on`/`off` transitions, and the SolaX Min SOC automation also triggers when `sensor.mf27_peak_price_starts_in` changes. The Shelly Heating automation also syncs on Home Assistant start and waits for a definite `on`/`off` peak state if the sensor is unavailable or unknown. The Trockner UG guardrail starts its 5-minute idle check up to 3 hours before a peak (using `sensor.mf27_peak_price_start`) and also syncs on Home Assistant start, leaving the plug untouched when the peak sensor or next-peak timestamp is unavailable. When the peak ends, normal price-level, winter-mode and best-price logic resumes automatically. The separate Wolf heat pump Shelly booster also stops on peak periods and runs only during best-price windows; the earlier 3-hour `max_runtime` cap was intentionally removed because the WPM-1 thermostat handles target cutoffs and Sperrzeit natively. A recovery guard restores the correct state after brief `unavailable`/`unknown` connectivity drops (on only when best price is active and peak is not). Booster turn-on branches require `switch.technic_room_shelly_heating` to be `on`, and `automation.wolf_heat_pump_shelly_booster_safety_interlock` forces `switch.technic_room_shelly_booster` off whenever Shelly Heating is not `on` (including manual booster activation, heating loss, or Home Assistant start).

### QCells cloud resilience and SolaX local power

The QCells cloud REST API can time out for minutes at a time. The `sensor.qcells_cloud` REST sensor uses a **45 s request timeout** (below Home Assistant's 60 s `SLOW_SETUP_MAX_WAIT`, so a slow request can still complete and retry instead of aborting setup). The template sensors in `templates/qcells.yaml` keep their previous state whenever the cloud sensor has no valid value, so `sensor.qcells_cloud_acpower`, `sensor.qcells_cloud_house_load`, the inverter/BMS status sensors and the `utility_meter` totals hold steady through a cloud outage and update again when the next response arrives; `QCells Inverter status` falls back to `sensor.solax_4_inverter_run_mode`. The `qcells_rest_recovery` automation reloads the REST platform and notifies if the sensor is still unavailable after startup.

On the live **energy-management** power-flow card, local SolaX Modbus readings substitute for QCells cloud values so the card does not lag or freeze during a cloud outage:

| Card field | Entity | Reason |
|---|---|---|
| Solar | `sensor.solax_4_inverter_pv_power_total` | Local DC PV total |
| Grid load secondary info | `sensor.solax_4_inverter_grid_import` | Local grid import in W |
| Home | `sensor.total_house_load` | `min_max` sum of local `sensor.solax_4_inverter_house_load` plus Anker and HAME contributions; the SolaX reading is inverter-only, so those AC-coupled sources stay in the sum |

All other dashboards, the Energy Dashboard and the lifetime `utility_meter` totals stay on QCells so historical statistics are not split. `sensor.qcells_cloud_battery_usable` is a derived Wh estimate with `device_class: energy`; its `state_class` is `total` (valid for an energy value that rises and falls with charging), avoiding the invalid `measurement`/energy combination.

## QCells QHome-style dashboard

A dedicated Lovelace dashboard (**QCells QHome**) mirrors the QHome app layout as far as stock cards allow:

- **Plant strip** — inverter status, type, last cloud update
- **PV gauge** — DC PV sum vs **7.6 kWp** nameplate
- **Today & totals** — daily yield, **daily grid import/export** (`utility_meter`), lifetime totals
- **Energy flow** — [`power-flow-card-plus`](https://github.com/flixlix/power-flow-card-plus) (Solar / Battery / Grid / Home) wired to your template sensors
- **Battery & power detail** — SOC, charge/discharge split, BMS mode, AC/grid/house
- **24 h trends** — native `history-graph` (similar role to QHome’s analysis charts; not donut charts)

**Setup**

1. Install **Power Flow Card Plus** from [HACS](https://hacs.xyz/) (Frontend). If the card does not load, add its JavaScript under **Settings → Dashboards → ⋮ → Resources** (HACS usually does this automatically).
2. Restart Home Assistant after pulling [`configuration.yaml`](configuration.yaml) changes (registers the dashboard + `utility_meter`).
3. Open the sidebar entry **QCells QHome** (or **Settings → Dashboards**).

QHome’s **donut** “yield vs consumption” breakdown and some **daily self-use %** metrics need either the **Energy** dashboard (long-term statistics) or an extra card such as **ApexCharts** (HACS). The markdown note at the bottom of the view summarizes that.

## Known issues

### QCells cloud REST outages

QCells cloud outages are upstream (the REST endpoint intermittently takes longer than 45 s) and not a local network or SolaX fault. During an outage, QCells cloud-backed template sensors hold their last values rather than going `unavailable`, so the Energy Dashboard and history stay continuous, but live QCells cloud readings are stale until the next successful poll. The energy-management power-flow card uses local SolaX Modbus power values for its solar and grid-load fields; all other dashboards, including the QCells QHome dashboard, still show QCells cloud values. No configuration change is needed when the cloud recovers; the next successful response updates the sensors automatically.

### Meross plugs flap between available and unavailable

Availability depends heavily on the network path. **Soul** (`48:e1:e9:b2:7a:77`) was moved to local HTTP with a static `192.168.178.100` and has been markedly steadier since; **Niro** (`48:e1:e9:02:22:89`) still uses the guest network (`192.168.179.x`, DHCP) and remains the flakiest. **Waschmaschine OG** and **Lüftungsanlage** also flap at times, so entities such as `switch.smart_plug_…_outlet` and `sensor.smart_plug_…_power` can intermittently show `unavailable`.

This is a connectivity problem, **not** a configuration error. The garage plugs report the weakest Wi-Fi signal — roughly 20–31 %, against 100 % for the Technic Room plugs — which is the likely mechanism. Do not treat a missing or unavailable `switch.smart_plug_*` entity as a broken automation reference.

`Heizer Garage` (`48:e1:e9:b2:86:fb`, config entry titled "mss310 - Handtuchhalter") has been offline for days with zero state transitions — most likely unplugged or powered off, not throttled. Left as is deliberately for now.

Remaining plan: give Niro a DHCP reservation and move it to the same local-HTTP path as Soul, then evaluate Waschmaschine OG and the remaining plugs. Until then, automations that depend on a flapping plug — notably `automation.tibber_price_control_soul_niro_sockets` — will occasionally log *"Referenced entities switch.smart_plug_… are missing or not currently available"*.

### meross_lan 6.0.2 is incompatible with HA 2026.12.0b2

HA 2026.12 removed `homeassistant.helpers.entity.UNDEFINED` and `UndefinedType`; the canonical sentinel is now `homeassistant.helpers.typing.Undefined`. meross_lan 6.0.2 still references the old symbols in `custom_components/meross_lan/helpers/entity.py` (`_name_internal`), so every Meross platform fails to add its entities and they return as restored `unavailable` after a restart.

A local patch is applied in this repo: `Undefined` is imported from `homeassistant.helpers.typing` and used in `_name_internal` in place of `entity.UNDEFINED` / `entity.UndefinedType`. This is a **local** change — a Marketplace update of meross_lan will overwrite it. Re-apply after any meross_lan update until upstream ships a fix, then drop the patch.

### Hame storage is partly unavailable (hm2mqtt payload mismatch)

The `JPLS-8H` storage (`009c1732de0f`) is reported through **hm2mqtt** 1.11.1, bridged to the device by the **Hame Relay** app. Both apps run and the device is online — `sensor.hame_energy_jpls_8h_009c1732de0f_wifi_signal_strength`, `battery_soc`, `combined_power` and `pv1..4_power` all update normally.

hm2mqtt nevertheless logs `No response received from 009c1732de0f within timeout period` every minute: the device answers with a reduced payload that lacks the keys hm2mqtt expects (`ctType`, `dailyChargingCapacity`, the CT block, temperature alarms, host battery, the time-period 1–5 configuration). Two visible consequences:

- 68 of the ~117 `hame_energy_jpls_8h_009c1732de0f_*` entities sit at `unavailable` since the 2026-12-11 restart.
- Roughly 1 900 `Template variable warning: 'dict object' has no attribute …` entries since that restart, from the MQTT value templates.

Separately, hm2mqtt publishes discovery for both `JPLS-8H` and a phantom `HMA 1` device using the same serial-based unique IDs, so the JPLS-8H `time_period_*` entities are rejected at registration (`ID 009c1732de0f_time_period_4_enabled already exists`), about 63 errors per day. Every `hame_energy_hma_1_*` entity is `disabled_by: integration`.

Neither is a Home Assistant configuration error, and no sensor used by automations or dashboards is affected — `automations.yaml` uses `number.hame_energy_jpls_8h_009c1732de0f_time_period_0_power`, which works. Left as is deliberately: the fix belongs upstream in hm2mqtt (namespace the discovery unique IDs per model and tolerate the reduced payload). Do not "fix" it by removing the `HMA 1` entity rows — hm2mqtt re-publishes them on the next discovery cycle and the collision returns.

### `energy-flow` stores one entity ID as a character dict

In the `energy-flow` dashboard, `entities.grid.entity` is stored as a character-indexed object (`{"0":"s","1":"e",…}`) spelling `sensor.qcells_cloud_grid_feed`. It renders fine, but it is fragile: re-creating that card normally writes a plain string. Captured as-is in [`lovelace/dashboard_snapshots/energy_flow.yaml`](lovelace/dashboard_snapshots/energy_flow.yaml).

### Dashboard snapshots are point-in-time

The files in [`lovelace/dashboard_snapshots/`](lovelace/dashboard_snapshots/) are exports of storage-mode dashboards. Home Assistant does **not** load them, and they do not update when a dashboard is edited in the UI — they go stale. Re-export on request rather than trusting them as current.

## Maintaining this README

When you change the repo in ways others (or future you) need to know about, update this file in the same commit or PR:

| Change | Update README |
|--------|----------------|
| New `!include` or package | Document the new file or directory in the layout table |
| New secret key | Add a placeholder line to `secrets.yaml.example` and mention it under setup |
| New custom component under `custom_components/` | Add a row or bullet under **Custom components** |
| Important automation groups or hardware | Update **Goals**, **Energy hardware**, and/or **Configuration highlights** |
| New Lovelace dashboard or card dependencies | Update **QCells QHome-style dashboard** and the layout table |
| Non-standard install path or deploy steps | Add a subsection under **First-time setup** |

Keep secrets and host-specific paths out of Git; prefer examples and placeholders.

## Security

- **Never commit** `secrets.yaml`, `.storage/`, tokens, or live API URLs.
- The tracked `.gitignore` is tuned for a typical HA config repo; extend it if you add other sensitive or generated files.

## References

- [Home Assistant configuration](https://www.home-assistant.io/docs/configuration/)
- [Splitting configuration](https://www.home-assistant.io/docs/configuration/splitting_configuration/)
- [Secrets](https://www.home-assistant.io/docs/configuration/secrets/)
