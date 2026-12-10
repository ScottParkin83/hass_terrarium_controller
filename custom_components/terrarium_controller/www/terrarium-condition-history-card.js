const APEXCHARTS_URL = "/terrarium_controller_static/apexcharts.min.js";
const CARD_TYPE = "terrarium-condition-history-card";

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
      type: "line",
      height: 260,
      animations: { enabled: false },
      toolbar: { show: true },
      zoom: { enabled: true },
      foreColor: "var(--primary-text-color)",
      background: "transparent",
    },
    series,
    colors,
    stroke: {
      curve: "stepline",
      width: series.map(() => 2),
      dashArray: series.map((_item, index) =>
        index === series.length - 1 ? 6 : 0
      ),
      connectNullData: false,
    },
    markers: { size: 0 },
    legend: { position: "bottom" },
    dataLabels: { enabled: false },
    grid: { borderColor: "var(--divider-color)" },
    xaxis: {
      type: "datetime",
      min: start,
      max: end,
      labels: { datetimeUTC: false },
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

class TerrariumConditionHistoryCard extends HTMLElement {
  setConfig(config) {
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
      title: "Terrarium climate history",
      hours_to_show: hours,
      refresh_interval: refreshInterval,
      ...config,
    };
    this.config.hours_to_show = hours;
    this.config.refresh_interval = refreshInterval;
    this.config.mister_entity = misterEntity;
    this._renderShell();
  }

  set hass(hass) {
    this._hass = hass;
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
        :host { display: block; }
        ha-card { overflow: hidden; }
        .heading { padding: 16px 16px 0; font-size: 1.2em; font-weight: 500; }
        .chart { padding: 0 8px; }
        .error { padding: 12px 16px; color: var(--error-color); white-space: pre-wrap; }
        .hidden { display: none; }
      </style>
      <ha-card>
        <div class="heading"></div>
        <div class="error hidden" role="alert"></div>
        <div class="chart temperature"></div>
        <div class="chart humidity"></div>
      </ha-card>`;
    this.shadowRoot.querySelector(".heading").textContent = this.config.title;
    this._errorElement = this.shadowRoot.querySelector(".error");
    this._temperatureElement = this.shadowRoot.querySelector(".temperature");
    this._humidityElement = this.shadowRoot.querySelector(".humidity");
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
      const ApexCharts = await loadApexCharts();
      const end = Date.now();
      const start = end - this.config.hours_to_show * 60 * 60 * 1000;
      const entityIds = [
        this.config.temperature_entity,
        this.config.temperature_target_entity,
        this.config.humidity_entity,
        this.config.humidity_target_entity,
        this.config.heater_entity,
        this.config.fan_entity,
      ];
      if (this.config.mister_entity) {
        entityIds.push(this.config.mister_entity);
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

      const temperatureUnit = unitOf(this._hass, this.config.temperature_entity, "°C");
      const temperatureTargetUnit = unitOf(
        this._hass,
        this.config.temperature_target_entity,
        "°C"
      );
      const temperature = buildActualSeries(
        history,
        this.config.temperature_entity,
        [
          { entity: this.config.heater_entity, name: "heater" },
          { entity: this.config.fan_entity, name: "fan" },
        ],
        end,
        ["#8e24aa", "#e53935", "#ef6c00", "#1976d2"]
      );
      const temperatureTarget = buildSetpointSeries(
        history,
        this.config.temperature_target_entity,
        start,
        end
      ).map(([time, value]) => [
        time,
        convertTemperature(value, temperatureTargetUnit, temperatureUnit),
      ]);

      const humidityActuators = [
        { entity: this.config.fan_entity, name: "fan" },
      ];
      let humidityColors = ["#ef6c00", "#00897b"];
      if (this.config.mister_entity) {
        humidityActuators.push({
          entity: this.config.mister_entity,
          name: "mister",
        });
        humidityColors = ["#8e24aa", "#ef6c00", "#1976d2", "#00897b"];
      }
      const humidity = buildActualSeries(
        history,
        this.config.humidity_entity,
        humidityActuators,
        end,
        humidityColors
      );
      const humidityTarget = buildSetpointSeries(
        history,
        this.config.humidity_target_entity,
        start,
        end
      );
      const humidityUnit = unitOf(this._hass, this.config.humidity_entity, "%");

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
            "#424242",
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
            "#424242",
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
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, TerrariumConditionHistoryCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
  window.customCards.push({
    type: CARD_TYPE,
    name: "Terrarium Condition History",
    description: "Shows temperature and humidity history colored by heater and fan state.",
  });
}
