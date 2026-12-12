# Terrarium Controller

Home Assistant custom integration that automatically controls a heater, ventilation fan, and optional mister from temperature and humidity sensors. Setup and tuning use Home Assistant's graphical integration flow.

## What it does

- Maintains a configured temperature target using an on/off deadband.
- Turns the heater off at a separately configured maximum safe temperature and runs ventilation as a safety response.
- Runs the fan when humidity exceeds its configured maximum, then stops at the lower edge of its humidity deadband.
- Blocks all ordinary fan activation below the configurable **Minimum fan temperature**, including humidity-driven ventilation. The maximum-temperature safety cutoff still runs the fan; the minimum must remain below that cutoff.
- Optionally runs a mister at or below a minimum humidity, then stops when the target humidity is reached; the configured maximum humidity is a safety cutoff.
- Also runs ventilation to cool when temperature rises above the upper edge of the temperature deadband.
- Supports a configurable local-time night schedule that suppresses ordinary humidity and cooling ventilation. The maximum-temperature safety cutoff can still run the fan.
- Controls heating independently from humidity ventilation; heating can remain on while ventilation runs, except when the temperature safety cutoff or cooling threshold requires it off.
- Adds **Automatic control** and **Night mode** switches; editable number entities for temperature, humidity, and their deadbands; a **Control status** sensor; and **Heating decision**, **Ventilation decision**, and **Mister decision** sensors. Use the Night mode switch to enable or disable the configured schedule. Each decision sensor reports the requested on/off state and includes its reason and reported device state as attributes.
- Re-reads sensors and applies control about every 15 seconds.

The fan can reduce excess humidity only when the surrounding air and enclosure conditions allow it; if incoming air is wetter, ventilation may not lower humidity. This version uses the in-enclosure sensor only and does not check outside humidity. A configured mister can raise humidity. Lights are left for a future extension.

## Safety behavior

- Control starts automatically after setup. Add this integration only after verifying the selected entities and limits. Use the **Automatic control** switch to pause it at any time.
- The heater is switched off if the temperature sensor is unknown, unavailable, nonnumeric, or reports an unsupported unit.
- The heater is switched off at the configured maximum temperature; the fan is then commanded on.
- Ordinary fan requests are blocked below the minimum fan temperature, but not at the maximum-temperature safety cutoff.
- The mister is commanded off if either sensor is invalid, humidity reaches its configured maximum, or the maximum-temperature safety cutoff is reached.
- Heating and ventilation are controlled independently and may run at the same time.
- Night mode stops ordinary ventilation requests, but the fan still runs if the maximum-temperature safety cutoff is reached.
- Heater, fan, and mister service failures are reported in the integration status and Home Assistant logs.
- Use an independent thermostat or thermal cutoff for the heater. Software and network devices should not be the only protection against overheating or fire.
- Choose limits for the species, enclosure, sensor placement, and equipment. Most temperature and humidity thresholds have no preset values in the first setup form; the minimum fan temperature defaults to 18 °C. Enter values that are appropriate for your setup before enabling the integration.

## Install

### Manual installation

1. Copy the `custom_components/terrarium_controller` folder into the `custom_components` folder under your Home Assistant configuration directory. Create `custom_components` if it does not exist.
2. Restart Home Assistant.
3. Open **Settings → Devices & services → Add integration**, search for **Terrarium Controller**, and complete the form.
4. Review the created **Automatic control** and **Night mode** switches plus the status/decision sensors. Night mode is enabled by default and can be toggled independently of automatic control.

### HACS / Home Assistant Marketplace

Home Assistant 2026.11 and later includes HACS as **Settings → Marketplace**. Earlier releases use the separate HACS integration. Both require this project to be hosted in a public GitHub repository; private GitHub repositories and other Git hosting providers are not supported by HACS/Marketplace.

1. Create a public GitHub repository named `terrarium-controller`.
2. Put the contents of this project at the repository root. Keep `hacs.json` at the root and keep the integration in `custom_components/terrarium_controller/`.
3. In `custom_components/terrarium_controller/manifest.json`, replace `YOUR_GITHUB_USERNAME` in `codeowners`, `documentation`, and `issue_tracker` with your GitHub username. Update the repository name in the URLs too if you chose a different name.
4. Commit and push the files to GitHub.
5. In Home Assistant 2026.11+, open **Settings → Marketplace** and add/open the repository as a custom integration. With the separate HACS integration, use **HACS → ⋮ → Custom repositories**, paste the repository URL, and choose **Integration**.
6. Install **Terrarium Controller**. Its setup form opens in Home Assistant.

For Home Assistant 2026.11+, a direct link can be made by replacing the owner and repository in `https://my.home-assistant.io/redirect/marketplace_repository/?owner=YOUR_GITHUB_USERNAME&repository=terrarium-controller&category=integration`. The Marketplace may ask you to connect GitHub before installing a custom repository.

Releases are optional for a custom repository; without one, HACS/Marketplace uses the default branch. To have the integration listed for everyone in the Marketplace catalog, add the HACS and hassfest checks, publish a GitHub release, and submit a repository listing pull request. Catalog acceptance is separate from installing your own custom repository.

## Configure in the graphical form

Select:

- a temperature sensor with a Home Assistant temperature device class;
- a relative humidity sensor with a humidity device class;
- a switch entity connected to the heater;
- a fan entity or switch connected to ventilation;
- optionally, a fan or switch entity connected to a mister;
- a temperature target in °C, a temperature deadband, and a maximum safe temperature;
- a minimum temperature for fan operation (defaults to 18 °C and must be below the maximum safe temperature);
- a minimum humidity to start the mister, a target humidity to stop it, a maximum humidity safety cutoff, and a separate humidity deadband for ventilation.
- night mode start and end times (default 22:00–06:00 local time; overnight schedules are supported).

The maximum safe temperature must be above the target plus its deadband. Confirm that the selected output entities really control the intended hardware before setup. No entity IDs are built into the integration.

## Control logic

| Condition | Heater | Fan | Mister |
| --- | --- | --- | --- |
| Temperature at or below target minus deadband | On, unless safety cutoff is reached | Off | Humidity logic applies |
| Temperature at or above target plus deadband | Off | On to cool | Humidity logic applies |
| Temperature below minimum fan temperature | Temperature logic applies | Off, including humidity-driven ventilation | Humidity logic applies |
| Temperature inside the deadband | Keep current heater state | Humidity logic applies | Humidity logic applies |
| Humidity at or above its configured maximum | Temperature control applies independently | On, unless night mode is active | Off |
| Humidity falls to maximum minus humidity deadband | Temperature logic resumes | Off unless cooling is needed | Humidity logic applies |
| Temperature sensor unavailable or invalid | Off | Off | Off |
| Temperature reaches maximum safe temperature | Off | On | Off |
| Humidity at or below the minimum mister threshold | Temperature control applies | Humidity logic applies | On until target humidity |
| Humidity reaches target or maximum | Temperature control applies | Humidity logic applies | Off |
| Night schedule is active | Temperature control applies | Off, except at the maximum safety temperature | Humidity logic applies unless safety cutoff is reached |
| Automatic control paused | Off | Off | Off |

The deadbands prevent rapid relay cycling. In the temperature deadband, the heater maintains its existing state; the fan uses the same on/off hysteresis around the humidity limit. Night mode uses Home Assistant local time and supports schedules that cross midnight.

## State-colored climate history card

The custom Lovelace card presents actual and target temperature and humidity in responsive, softly filled chart panels, with live readings next to each chart title. Temperature colors distinguish heater and fan on/off combinations. Humidity colors distinguish fan on/off and, when configured, mister on/off combinations. ApexCharts 4.7.0 is bundled with the integration under its MIT license.

The component serves both frontend files and automatically registers the card resource when Lovelace uses storage mode. For YAML-managed Lovelace resources, add it yourself:

```yaml
lovelace:
  resources:
    - url: /terrarium_controller_static/terrarium-condition-history-card.js
      type: module
```

In a storage-mode dashboard, add **Terrarium Condition History** from the card picker. Select the controller and optionally set the title and history period in the visual editor. The card discovers its temperature, humidity, target, heater, fan, and optional mister entities from the selected controller; no entity IDs need to be copied manually.

For YAML-managed dashboards, the equivalent minimal card configuration is:

```yaml
type: custom:terrarium-condition-history-card
entity: sensor.example_terrarium_control_status
hours_to_show: 24
title: Terrarium climate # optional
```

The controller status entity is named **Control status** on the Terrarium Controller device. Home Assistant must record the sensor, setpoint, heater, and fan histories (and the mister history if configured) for the chart to draw them. The chart refreshes every 60 seconds by default; `hours_to_show` accepts values from 1 to 168. Existing YAML configurations with explicit entity IDs remain supported.

## Example settings

These are examples only. Replace them with the entity IDs and values in your own system; they are not suitable care recommendations.

| Form field | Example |
| --- | --- |
| Temperature sensor | `sensor.example_terrarium_temperature` |
| Humidity sensor | `sensor.example_terrarium_humidity` |
| Heater switch | `switch.example_terrarium_heater` |
| Ventilation fan | `fan.example_terrarium_ventilation` |
| Optional mister | `switch.example_terrarium_mister` |
| Target temperature | `24 °C` |
| Temperature deadband | `1 °C` |
| Maximum safe temperature | `32 °C` |
| Minimum humidity | `40 %RH` |
| Target humidity | `50 %RH` |
| Maximum humidity | `75 %RH` |
| Humidity deadband | `5 %RH` |

## Project layout

`custom_components/terrarium_controller/` contains the terrarium controller. `custom_components/occupancy_heating/` contains the per-room occupancy-aware TRV controller; see its [README](./custom_components/occupancy_heating/README.md) for setup and cycle-limiting behavior. `hacs.json` provides HACS / Marketplace repository metadata. Replace the GitHub placeholders in `manifest.json` before publishing.

## License

MIT
