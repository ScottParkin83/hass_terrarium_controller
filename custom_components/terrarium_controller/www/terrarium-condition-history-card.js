const APEXCHARTS_URL = "/terrarium_controller_static/apexcharts.min.js";
const CARD_TYPE = "terrarium-condition-history-card";
const CONTROLLER_DOMAIN = "terrarium_controller";

let apexChartsPromise;

function loadApexCharts() {
  if (window.ApexCharts) {
    return Promise.resolve(window.ApexCharts);
  }
  if (!apexChartsPromise) {
    apexChartsPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = APEXCHARTS_URL;
      script.async = true;
      script.onload = () => {
        if (window.ApexCharts) {
          resolve(window.ApexCharts);
        } else {
          reject(new Error("ApexCharts loaded but did not expose window.ApexCharts"));
        }
      };
      script.onerror = () => reject(new Error(`Unable to load ${APEXCHARTS_URL}`));
      document.head.appendChild(script);
    });
  }
  return apexChartsPromise;
}

function historyTimestamp(state) {
  const timestamp =
    state.lc ??
    state.lu ??
    state.last_changed ??
    state.last_updated;
  if (typeof timestamp === "number") {
    return timestamp < 1e12 ? timestamp * 1000 : timestamp;
  }
  return Date.parse(timestamp);
}

function historyValue(state) {
  return state.s ?? state.state;
}

function normalizedStates(states) {
  if (!Array.isArray(states)) {
    return [];
  }
  return states
    .map((state) => ({
      time: historyTimestamp(state),
      state: historyValue(state),
    }))
    .filter((state) => Number.isFinite(state.time))
    .sort((left, right) => left.time - right.time);
}

function addEvents(events, states, key) {
  for (const state of states) {
    let event = events.get(state.time);
    if (!event) {
      event = {};
      events.set(state.time, event);
    }
    event[key] = state.state;
  }
}

function stateKey(states) {
  if (states.some((state) => state === null)) {
    return null;
  }
  return states.map((state) => (state ? "on" : "off")).join("|");
}

function stateCombinations(count) {
  let combinations = [[]];
  for (let index = 0; index < count; index += 1) {
    combinations = combinations.flatMap((combination) => [
      [...combination, true],
      [...combination, false],
    ]);
  }
  return combinations;
}

function buildActualSeries(history, valueEntity, actuators, end, colors) {
  const events = new Map();
  addEvents(events, normalizedStates(history[valueEntity]), "value");
  actuators.forEach((actuator, index) => {
    addEvents(
      events,
      normalizedStates(history[actuator.entity]),
      `actuator_${index}`
    );
  });

  const series = stateCombinations(actuators.length).map((states, index) => ({
    key: stateKey(states),
    name: `Actual (${actuators
      .map((actuator, stateIndex) =>
        `${actuator.name} ${states[stateIndex] ? "on" : "off"}`
      )
      .join(", ")})`,
    color: colors[index],
    data: [],
  }));
  const seriesByKey = new Map(series.map((item) => [item.key, item]));
  const actuatorStates = actuators.map(() => null);
  let value = null;

  for (const [time, event] of [...events.entries()].sort(
    (left, right) => left[0] - right[0]
  )) {
    const previousValue = value;
    const previousKey = stateKey(actuatorStates);
    if (Object.hasOwn(event, "value")) {
      value = Number(event.value);
      if (!Number.isFinite(value)) {
        value = null;
      }
    }

    actuators.forEach((_actuator, index) => {
      const eventKey = `actuator_${index}`;
      if (Object.hasOwn(event, eventKey)) {
        const state = String(event[eventKey]).toLowerCase();
        actuatorStates[index] =
          state === "on" ? true : state === "off" ? false : null;
      }
    });
    const currentKey = stateKey(actuatorStates);

    if (previousKey && previousKey !== currentKey) {
      const previousSeries = seriesByKey.get(previousKey);
      if (previousValue !== null) {
        previousSeries.data.push([time, previousValue]);
      }
      previousSeries.data.push([time + 1, null]);
      const currentSeries = currentKey ? seriesByKey.get(currentKey) : null;
      for (const item of series) {
        if (item === currentSeries && value !== null) {
          item.data.push([time + 1, value]);
        } else if (item !== previousSeries) {
          item.data.push([time + 1, null]);
        }
      }
      continue;
    }

    if (currentKey && value !== null) {
      const activeSeries = seriesByKey.get(currentKey);
      activeSeries.data.push([time, value]);
      for (const item of series) {
        if (item !== activeSeries) {
          item.data.push([time, null]);
        }
      }
    } else {
      for (const item of series) {
        item.data.push([time, null]);
      }
    }
  }

  const finalKey = stateKey(actuatorStates);
  if (value !== null && finalKey) {
    const finalSeries = seriesByKey.get(finalKey);
    if (finalSeries.data[finalSeries.data.length - 1]?.[0] < end) {
      finalSeries.data.push([end, value]);
    }
  }

  return series;
}

function buildSetpointSeries(history, entity, start, end) {
  const states = normalizedStates(history[entity])
    .map((state) => ({ time: state.time, value: Number(state.state) }))
    .filter((state) => Number.isFinite(state.value));
  const initialState = states.filter((state) => state.time < start).at(-1);
  const points = initialState ? [[start, initialState.value]] : [];
  let value = initialState?.value ?? null;

  for (const state of states) {
    if (state.time < start || state.time > end) {
      continue;
    }
    value = state.value;
    points.push([state.time, value]);
  }
  if (value !== null && points[points.length - 1][0] < end) {
    points.push([end, value]);
  }
  return points;
}

function unitOf(hass, entity, fallback) {
  return hass.states[entity]?.attributes?.unit_of_measurement || fallback;
}

function currentStateText(hass, entity, fallbackUnit, decimals) {
  const current = entity ? hass.states[entity] : undefined;
  if (!current) {
    return "Unavailable";
  }
  if (current.state === "unknown" || current.state === "unavailable") {
    return current.state;
  }
  const value = Number(current.state);
  if (!Number.isFinite(value)) {
    return current.state;
  }
  return `Now ${value.toFixed(decimals)} ${unitOf(hass, entity, fallbackUnit)}`;
}

function convertTemperature(value, fromUnit, toUnit) {
  if (fromUnit === toUnit) {
    return value;
  }
  if (fromUnit === "°C" && toUnit === "°F") {
    return (value * 9) / 5 + 32;
  }
  if (fromUnit === "°F" && toUnit === "°C") {
    return ((value - 32) * 5) / 9;
  }
  return value;
}

function chartOptions({
  series,
  colors,
  unit,
  start,
  end,
  decimals,
}) {
  return {
    chart: {
      type: "area",
      height: 310,
      animations: { enabled: false },
      toolbar: { show: false },
      zoom: { enabled: false },
      foreColor: "var(--primary-text-color)",
      background: "transparent",
    },
    series,
    colors,
    stroke: {
      curve: series.map((_item, index) =>
        index === series.length - 1 ? "stepline" : "smooth"
      ),
      width: series.map((_item, index) =>
        index === series.length - 1 ? 2 : 2.5
      ),
      dashArray: series.map((_item, index) =>
        index === series.length - 1 ? 6 : 0
      ),
      connectNullData: false,
    },
    fill: {
      type: "solid",
      opacity: series.map((_item, index) =>
        index === series.length - 1 ? 0 : 0.15
      ),
    },
    markers: { size: 0, hover: { size: 4 } },
    legend: {
      position: "bottom",
      fontSize: "10px",
      itemMargin: { horizontal: 8, vertical: 4 },
      markers: { width: 7, height: 7, radius: 7 },
    },
    dataLabels: { enabled: false },
    grid: {
      borderColor: "var(--divider-color)",
      strokeDashArray: 3,
      padding: { left: 8, right: 12 },
    },
    xaxis: {
      type: "datetime",
      min: start,
      max: end,
      labels: {
        datetimeUTC: false,
        datetimeFormatter: { hour: "HH:mm", day: "HH:mm" },
      },
      axisBorder: { show: false },
      axisTicks: { show: false },
    },
    yaxis: {
      title: { text: unit },
      decimalsInFloat: decimals,
    },
    tooltip: {
      shared: true,
      x: { format: "MMM dd, HH:mm" },
      y: { formatter: (value) => (value == null ? "" : `${value.toFixed(decimals)} ${unit}`) },
    },
    noData: { text: "No recorded history for these entities" },
  };
}

function terrariumControllerEntities(hass) {
  if (!hass?.states) {
    return [];
  }
  const requiredAttributes = [
    "temperature_sensor_entity",
    "temperature_target_entity",
    "humidity_sensor_entity",
    "humidity_target_entity",
    "heater_entity",
    "fan_entity",
  ];
  return Object.entries(hass.states)
    .filter(([entityId, state]) => {
      const attributes = state.attributes || {};
      return (
        entityId.startsWith("sensor.") &&
        attributes.controller_domain === CONTROLLER_DOMAIN &&
        requiredAttributes.every(
          (attribute) => typeof attributes[attribute] === "string"
        )
      );
    })
    .map(([entityId, state]) => ({
      entityId,
      name:
        state.attributes.controller_name ||
        state.attributes.friendly_name ||
        entityId,
    }))
    .sort((left, right) => left.name.localeCompare(right.name));
}

class TerrariumConditionHistoryCard extends HTMLElement {
  static getStubConfig(hass) {
    return {
      entity:
        terrariumControllerEntities(hass)[0]?.entityId ||
        "sensor.terrarium_control_status",
      hours_to_show: 24,
    };
  }

  static getConfigElement() {
    return document.createElement("terrarium-condition-history-card-editor");
  }

  setConfig(config) {
    const controllerEntity = config.entity?.trim() || "";
    if (!controllerEntity) {
      const required = [
        "temperature_entity",
        "temperature_target_entity",
        "humidity_entity",
        "humidity_target_entity",
        "heater_entity",
        "fan_entity",
      ];
      for (const key of required) {
        if (typeof config[key] !== "string" || !config[key]) {
          throw new Error(`Missing required card setting: ${key}`);
        }
      }
    }
    if (config.mister_entity !== undefined && typeof config.mister_entity !== "string") {
      throw new Error("mister_entity must be an entity ID when provided");
    }
    const misterEntity = config.mister_entity?.trim() || "";

    const hours = Number(config.hours_to_show ?? 24);
    if (!Number.isFinite(hours) || hours < 1 || hours > 168) {
      throw new Error("hours_to_show must be between 1 and 168");
    }
    const refreshInterval = Number(config.refresh_interval ?? 60);
    if (
      !Number.isFinite(refreshInterval) ||
      refreshInterval < 15 ||
      refreshInterval > 3600
    ) {
      throw new Error("refresh_interval must be between 15 and 3600 seconds");
    }

    this.config = {
      title: "",
      hours_to_show: hours,
      refresh_interval: refreshInterval,
      ...config,
    };
    this.config.entity = controllerEntity;
    this.config.hours_to_show = hours;
    this.config.refresh_interval = refreshInterval;
    this.config.mister_entity = misterEntity;
    this._renderShell();
  }

  set hass(hass) {
    this._hass = hass;
    this._updateCurrentValues();
    this._start();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this._renderShell();
    this._start();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._timer = undefined;
    for (const chart of Object.values(this._charts || {})) {
      chart?.destroy();
    }
    this._charts = {};
  }

  getCardSize() {
    return 8;
  }

  _renderShell() {
    if (!this.config || this.shadowRoot) {
      return;
    }
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          color: var(--primary-text-color);
          font-family: var(--primary-font-family, Roboto, "Noto Sans", sans-serif);
        }
        ha-card { overflow: hidden; border-radius: 18px; }
        .heading { padding: 18px 20px 4px; font-size: 1.2em; font-weight: 500; }
        .charts {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr));
          gap: 16px;
          padding: 12px 16px 16px;
        }
        .chart-panel {
          min-width: 0;
          overflow: hidden;
          border-radius: 18px;
          background: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
        }
        .chart-title {
          margin: 0;
          font-size: 0.9em;
          font-weight: 600;
          letter-spacing: 0.045em;
          text-transform: uppercase;
        }
        .chart-heading {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          padding: 16px 18px 0;
        }
        .current-value {
          padding: 6px 10px;
          border: 1px solid var(--divider-color);
          border-radius: 999px;
          background: var(--card-background-color);
          font-size: 0.9em;
          font-weight: 600;
          white-space: nowrap;
        }
        .chart { padding: 0 4px 4px; }
        .error { padding: 12px 16px; color: var(--error-color); white-space: pre-wrap; }
        .hidden { display: none; }
      </style>
      <ha-card>
        <div class="heading"></div>
        <div class="error hidden" role="alert"></div>
        <div class="charts">
          <section class="chart-panel">
            <div class="chart-heading">
              <h2 class="chart-title">Temperature</h2>
              <span class="current-value temperature-current" aria-label="Current temperature"></span>
            </div>
            <div class="chart temperature"></div>
          </section>
          <section class="chart-panel">
            <div class="chart-heading">
              <h2 class="chart-title">Humidity</h2>
              <span class="current-value humidity-current" aria-label="Current humidity"></span>
            </div>
            <div class="chart humidity"></div>
          </section>
        </div>
      </ha-card>`;
    this.shadowRoot.querySelector(".heading").textContent =
      this.config.title || "Terrarium climate history";
    this._errorElement = this.shadowRoot.querySelector(".error");
    this._temperatureElement = this.shadowRoot.querySelector(".temperature");
    this._humidityElement = this.shadowRoot.querySelector(".humidity");
    this._temperatureCurrentElement =
      this.shadowRoot.querySelector(".temperature-current");
    this._humidityCurrentElement =
      this.shadowRoot.querySelector(".humidity-current");
    this._updateCurrentValues();
  }

  _start() {
    if (!this._hass || !this.isConnected || this._timer) {
      return;
    }
    this._refresh();
    this._timer = setInterval(
      () => this._refresh(),
      this.config.refresh_interval * 1000
    );
  }

  async _refresh() {
    if (!this._hass || this._loading || !this.isConnected) {
      return;
    }
    this._loading = true;
    this._showError("");
    try {
      const settings = this._resolvedSettings();
      this._updateCurrentValues(settings);
      this.shadowRoot.querySelector(".heading").textContent =
        this.config.title ||
        `${settings.controller_name || "Terrarium"} climate history`;
      const ApexCharts = await loadApexCharts();
      const end = Date.now();
      const start = end - this.config.hours_to_show * 60 * 60 * 1000;
      const entityIds = [
        settings.temperature_entity,
        settings.temperature_target_entity,
        settings.humidity_entity,
        settings.humidity_target_entity,
        settings.heater_entity,
        settings.fan_entity,
      ];
      if (settings.mister_entity) {
        entityIds.push(settings.mister_entity);
      }
      const history = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(start).toISOString(),
        end_time: new Date(end).toISOString(),
        entity_ids: entityIds,
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      });

      const temperatureUnit = unitOf(this._hass, settings.temperature_entity, "°C");
      const temperatureTargetUnit = unitOf(
        this._hass,
        settings.temperature_target_entity,
        "°C"
      );
      const temperature = buildActualSeries(
        history,
        settings.temperature_entity,
        [
          { entity: settings.heater_entity, name: "heater" },
          { entity: settings.fan_entity, name: "fan" },
        ],
        end,
        ["#8e24aa", "#e53935", "#ef6c00", "#1976d2"]
      );
      const temperatureTarget = buildSetpointSeries(
        history,
        settings.temperature_target_entity,
        start,
        end
      ).map(([time, value]) => [
        time,
        convertTemperature(value, temperatureTargetUnit, temperatureUnit),
      ]);

      const humidityActuators = [
        { entity: settings.fan_entity, name: "fan" },
      ];
      let humidityColors = ["#ef6c00", "#00897b"];
      if (settings.mister_entity) {
        humidityActuators.push({
          entity: settings.mister_entity,
          name: "mister",
        });
        humidityColors = ["#8e24aa", "#ef6c00", "#1976d2", "#00897b"];
      }
      const humidity = buildActualSeries(
        history,
        settings.humidity_entity,
        humidityActuators,
        end,
        humidityColors
      );
      const humidityTarget = buildSetpointSeries(
        history,
        settings.humidity_target_entity,
        start,
        end
      );
      const humidityUnit = unitOf(this._hass, settings.humidity_entity, "%");

      const temperatureSeries = [
        ...temperature,
        { name: "Target temperature", data: temperatureTarget },
      ];
      await this._updateChart(
        this._temperatureElement,
        "temperature",
        ApexCharts,
        chartOptions({
          series: temperatureSeries,
          colors: [
            ...temperature.map((item) => item.color),
            "#43a047",
          ],
          unit: temperatureUnit,
          start,
          end,
          decimals: 1,
        })
      );
      const humiditySeries = [
        ...humidity,
        { name: "Target humidity", data: humidityTarget },
      ];
      await this._updateChart(
        this._humidityElement,
        "humidity",
        ApexCharts,
        chartOptions({
          series: humiditySeries,
          colors: [
            ...humidity.map((item) => item.color),
            "#43a047",
          ],
          unit: humidityUnit,
          start,
          end,
          decimals: 0,
        })
      );
    } catch (error) {
      console.error("Terrarium history card failed to update", error);
      this._showError(`Unable to load chart history: ${error.message || error}`);
    } finally {
      this._loading = false;
    }
  }

  async _updateChart(element, key, ApexCharts, options) {
    if (!this._charts) {
      this._charts = {};
    }
    if (this._charts[key]) {
      await this._charts[key].updateOptions(options, false, false, false);
      return;
    }
    this._charts[key] = new ApexCharts(element, options);
    await this._charts[key].render();
  }

  _showError(message) {
    if (!this._errorElement) {
      return;
    }
    this._errorElement.textContent = message;
    this._errorElement.classList.toggle("hidden", !message);
  }

  _updateCurrentValues(settings) {
    if (!this._hass || !this._temperatureCurrentElement || !this._humidityCurrentElement) {
      return;
    }
    let temperatureEntity;
    let humidityEntity;
    if (settings) {
      temperatureEntity = settings.temperature_entity;
      humidityEntity = settings.humidity_entity;
    } else if (this.config.entity) {
      const attributes =
        this._hass.states[this.config.entity]?.attributes || {};
      temperatureEntity = attributes.temperature_sensor_entity;
      humidityEntity = attributes.humidity_sensor_entity;
    } else {
      temperatureEntity = this.config.temperature_entity;
      humidityEntity = this.config.humidity_entity;
    }
    this._temperatureCurrentElement.textContent = currentStateText(
      this._hass,
      temperatureEntity,
      "°C",
      1
    );
    this._humidityCurrentElement.textContent = currentStateText(
      this._hass,
      humidityEntity,
      "%",
      0
    );
  }

  _resolvedSettings() {
    if (!this.config.entity) {
      return this.config;
    }
    const controller = this._hass.states[this.config.entity];
    if (!controller) {
      throw new Error(`Terrarium controller entity ${this.config.entity} was not found`);
    }
    const attributes = controller.attributes || {};
    const settings = {
      controller_name: attributes.controller_name,
      temperature_entity: attributes.temperature_sensor_entity,
      temperature_target_entity: attributes.temperature_target_entity,
      humidity_entity: attributes.humidity_sensor_entity,
      humidity_target_entity: attributes.humidity_target_entity,
      heater_entity: attributes.heater_entity,
      fan_entity: attributes.fan_entity,
      mister_entity: attributes.mister_entity || "",
    };
    const missing = [
      "temperature_entity",
      "temperature_target_entity",
      "humidity_entity",
      "humidity_target_entity",
      "heater_entity",
      "fan_entity",
    ].filter((key) => typeof settings[key] !== "string" || !settings[key]);
    if (missing.length) {
      throw new Error(
        `Controller ${this.config.entity} is missing chart entities: ${missing.join(", ")}`
      );
    }
    return settings;
  }
}

class TerrariumConditionHistoryCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._config) {
      return;
    }
    const controllers = terrariumControllerEntities(this._hass);
    const signature = JSON.stringify([controllers, this._config]);
    if (signature === this._signature) {
      return;
    }
    this._signature = signature;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
    }
    this.shadowRoot.innerHTML = `
      <style>
        .form { display: flex; flex-direction: column; gap: 12px; }
        label { display: flex; flex-direction: column; gap: 4px; }
        select, input {
          box-sizing: border-box;
          width: 100%;
          padding: 8px;
          color: var(--primary-text-color);
          background: var(--card-background-color);
          border: 1px solid var(--divider-color);
          border-radius: 6px;
          font: inherit;
        }
        .hint { color: var(--secondary-text-color); font-size: 0.9em; }
      </style>
      <div class="form">
        <label>
          <span>Terrarium controller</span>
          <select class="entity"></select>
        </label>
        <label>
          <span>Hours of history (1-168)</span>
          <input class="hours" type="number" min="1" max="168" step="1">
        </label>
        <label>
          <span>Card title (optional)</span>
          <input class="title" type="text">
        </label>
        <div class="hint"></div>
      </div>`;

    const entitySelect = this.shadowRoot.querySelector(".entity");
    const currentEntity = this._config.entity || "";
    if (!controllers.length) {
      const option = document.createElement("option");
      option.value = currentEntity;
      option.textContent = "No Terrarium Controller entities found";
      entitySelect.appendChild(option);
    } else {
      for (const controller of controllers) {
        const option = document.createElement("option");
        option.value = controller.entityId;
        option.textContent = `${controller.name} (${controller.entityId})`;
        entitySelect.appendChild(option);
      }
    }
    entitySelect.value = currentEntity;
    entitySelect.addEventListener("change", () =>
      this._changed({ entity: entitySelect.value })
    );

    const hoursInput = this.shadowRoot.querySelector(".hours");
    hoursInput.value = this._config.hours_to_show ?? 24;
    hoursInput.addEventListener("change", () => {
      const hours = Number(hoursInput.value);
      if (Number.isFinite(hours) && hours >= 1 && hours <= 168) {
        this._changed({ hours_to_show: hours });
      }
    });

    const titleInput = this.shadowRoot.querySelector(".title");
    titleInput.value = this._config.title || "";
    titleInput.addEventListener("change", () => {
      const title = titleInput.value.trim();
      this._changed({ title });
    });

    this.shadowRoot.querySelector(".hint").textContent = controllers.length
      ? "Actual and target entities are discovered from the selected controller."
      : "Set up Terrarium Controller first, then select its controller entity.";
  }

  _changed(update) {
    this._config = { ...this._config, ...update };
    this._signature = undefined;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: this._config },
        bubbles: true,
        composed: true,
      })
    );
  }
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, TerrariumConditionHistoryCard);
}
if (!customElements.get(`${CARD_TYPE}-editor`)) {
  customElements.define(
    `${CARD_TYPE}-editor`,
    TerrariumConditionHistoryCardEditor
  );
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
  window.customCards.push({
    type: CARD_TYPE,
    name: "Terrarium Condition History",
    description: "Shows temperature and humidity history colored by heater and fan state.",
    preview: true,
  });
}
