# Home Assistant configuration (MF27)

YAML-first [Home Assistant](https://www.home-assistant.io/) configuration for this household. Integrations that support the UI are still configured there; this repository holds the parts kept under version control.

## Repository layout

| Path | Purpose |
|------|---------|
| [`configuration.yaml`](configuration.yaml) | Core config: `default_config`, frontend themes, REST QCells sensor, template include |
| [`automations.yaml`](automations.yaml) | Automations (solar-aware charging, bathroom dryer, greenhouse, Anker Solix, Marstek, Tibber-driven loads) |
| [`templates/`](templates/) | Template sensors merged via `!include_dir_merge_list` (`qcells.yaml`, `marstek.yaml`) |
| [`scripts.yaml`](scripts.yaml) / [`scenes.yaml`](scenes.yaml) | Scripts and scenes (placeholders if empty) |
| [`blueprints/`](blueprints/) | Automation blueprints |
| [`lovelace/`](lovelace/) / [`ui-lovelace.yaml`](ui-lovelace.yaml) | Dashboard-related YAML |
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

## Configuration highlights

- **QCells** — Legacy REST platform sensor for cloud data; derived metrics and labels live in [`templates/qcells.yaml`](templates/qcells.yaml) (Energy-dashboard-friendly classes where applicable).
- **Marstek (garage)** — PV sum and derived battery power templates in [`templates/marstek.yaml`](templates/marstek.yaml); automations use `sensor.marstek_garage_total_pv_power`.
- **Anker Solix** — Automations call `anker_solix.set_solarbank_schedule`; banded targets use `sensor.solarbank_2_e1600_pro_home_preset` where a sensor target is required.
- **Tibber Pulse** — Production power drives smart charging and similar automations (`sensor.tibber_pulse_mf27_power_production`).

Entity IDs in YAML are tied to this installation; if you rename entities in the UI, update the matching YAML.

## Maintaining this README

When you change the repo in ways others (or future you) need to know about, update this file in the same commit or PR:

| Change | Update README |
|--------|----------------|
| New `!include` or package | Document the new file or directory in the layout table |
| New secret key | Add a placeholder line to `secrets.yaml.example` and mention it under setup |
| New custom component under `custom_components/` | Add a row or bullet under **Custom components** |
| Important automation groups or hardware | Short note under **Configuration highlights** |
| Non-standard install path or deploy steps | Add a subsection under **First-time setup** |

Keep secrets and host-specific paths out of Git; prefer examples and placeholders.

## Security

- **Never commit** `secrets.yaml`, `.storage/`, tokens, or live API URLs.
- The tracked `.gitignore` is tuned for a typical HA config repo; extend it if you add other sensitive or generated files.

## References

- [Home Assistant configuration](https://www.home-assistant.io/docs/configuration/)
- [Splitting configuration](https://www.home-assistant.io/docs/configuration/splitting_configuration/)
- [Secrets](https://www.home-assistant.io/docs/configuration/secrets/)
