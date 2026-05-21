import React from "react";

const VALID_MAPS = new Set([
  "de_dust2",
  "de_mirage",
  "de_inferno",
  "de_nuke",
  "de_anubis",
  "de_ancient",
  "de_overpass",
  "de_cache",
  "de_train",
  "de_vertigo",
]);

const MAP_LABELS = {
  de_dust2: "Dust2",
  de_mirage: "Mirage",
  de_inferno: "Inferno",
  de_nuke: "Nuke",
  de_anubis: "Anubis",
  de_ancient: "Ancient",
  de_overpass: "Overpass",
  de_cache: "Cache",
  de_train: "Train",
  de_vertigo: "Vertigo",
};

function isValidMapName(mapName) {
  return typeof mapName === "string" && VALID_MAPS.has(mapName.trim().toLowerCase());
}

function formatMapName(mapName) {
  return MAP_LABELS[mapName] || mapName;
}

function buildMapData(mapStats = []) {
  return mapStats
    .filter((map) => isValidMapName(map.map))
    .map((map) => {
      const normalizedMap = map.map.trim().toLowerCase();
      return {
        ...map,
        map: normalizedMap,
        label: formatMapName(normalizedMap),
      };
    })
    .sort((a, b) => (b.matches || 0) - (a.matches || 0));
}

function reverseRecent(matches = []) {
  return [...matches].reverse().map((match, index) => ({
    index: index + 1,
    map: match.map || "N/A",
    kd: match.kd,
  }));
}

function buildAdrData(summary, advancedSummary) {
  const advancedByMatchId = new Map(
    (advancedSummary.advanced_recent_matches || []).map((match) => [match.match_id, match])
  );

  return [...(summary.recent_matches || [])].reverse().map((match, index) => ({
    index: index + 1,
    map: match.map || "N/A",
    adr: match.adr ?? advancedByMatchId.get(match.match_id)?.adr ?? null,
  }));
}

function toNumber(value) {
  if (value == null || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function gridTicks(min, max, count = 5) {
  if (max <= min) return [min];
  return Array.from({ length: count }, (_, index) => min + ((max - min) * index) / (count - 1));
}

function NativeMapChart({ data }) {
  const width = 760;
  const height = 310;
  const padding = { top: 28, right: 20, bottom: 78, left: 42 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const maxValue = 100;
  const step = plotWidth / Math.max(data.length, 1);
  const barWidth = Math.max(22, Math.min(54, step * 0.58));

  return (
    <svg className="native-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Map winrate chart">
      {gridTicks(0, maxValue).map((tick) => {
        const y = padding.top + plotHeight - (tick / maxValue) * plotHeight;
        return (
          <g key={tick}>
            <line className="chart-grid-line" x1={padding.left} x2={width - padding.right} y1={y} y2={y} />
            <text className="chart-axis-label" x={padding.left - 10} y={y + 4} textAnchor="end">
              {Math.round(tick)}%
            </text>
          </g>
        );
      })}

      {data.map((map, index) => {
        const value = toNumber(map.winrate) ?? 0;
        const barHeight = (Math.max(0, Math.min(value, maxValue)) / maxValue) * plotHeight;
        const x = padding.left + step * index + (step - barWidth) / 2;
        const y = padding.top + plotHeight - barHeight;
        const labelX = x + barWidth / 2;
        const labelY = padding.top + plotHeight + 26;

        return (
          <g key={map.map}>
            <title>
              {`${map.label}: ${map.winrate ?? "N/A"}% winrate, ${map.matches ?? "N/A"} matches, W-L ${
                map.wins ?? "N/A"
              }-${map.losses ?? "N/A"}, Avg KD ${map.avg_kd ?? "N/A"}`}
            </title>
            <rect className="chart-bar" x={x} y={y} width={barWidth} height={barHeight} rx="7" />
            <text className="chart-value-label" x={labelX} y={Math.max(16, y - 8)} textAnchor="middle">
              {map.matches ?? ""}
            </text>
            <text
              className="chart-axis-label chart-map-label"
              x={labelX}
              y={labelY}
              textAnchor="end"
              transform={`rotate(-40 ${labelX} ${labelY})`}
            >
              {map.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function NativeLineChart({ data, dataKey, color = "green", ariaLabel }) {
  const width = 760;
  const height = 280;
  const padding = { top: 22, right: 22, bottom: 34, left: 44 };
  const values = data.map((item) => toNumber(item[dataKey])).filter((value) => value != null);
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const spread = rawMax - rawMin;
  const min = Math.max(0, rawMin - Math.max(spread * 0.18, dataKey === "kd" ? 0.25 : 6));
  const max = rawMax + Math.max(spread * 0.18, dataKey === "kd" ? 0.25 : 6);
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const xFor = (index) => padding.left + (plotWidth * index) / Math.max(data.length - 1, 1);
  const yFor = (value) => padding.top + plotHeight - ((value - min) / Math.max(max - min, 1)) * plotHeight;
  const points = data
    .map((item, index) => {
      const value = toNumber(item[dataKey]);
      return value == null ? null : `${xFor(index)},${yFor(value)}`;
    })
    .filter(Boolean)
    .join(" ");
  const tickEvery = data.length > 24 ? Math.ceil(data.length / 10) : data.length > 12 ? 2 : 1;

  return (
    <svg className="native-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={ariaLabel}>
      {gridTicks(min, max).map((tick) => {
        const y = yFor(tick);
        return (
          <g key={tick}>
            <line className="chart-grid-line" x1={padding.left} x2={width - padding.right} y1={y} y2={y} />
            <text className="chart-axis-label" x={padding.left - 10} y={y + 4} textAnchor="end">
              {dataKey === "kd" ? tick.toFixed(1) : Math.round(tick)}
            </text>
          </g>
        );
      })}

      <polyline className={`chart-line chart-line-${color}`} points={points} />

      {data.map((item, index) => {
        const value = toNumber(item[dataKey]);
        if (value == null) return null;
        const x = xFor(index);
        const y = yFor(value);
        const showTick = index % tickEvery === 0 || index === data.length - 1;

        return (
          <g key={`${item.index}-${dataKey}`}>
            <title>{`Match ${item.index}: ${dataKey.toUpperCase()} ${value}`}</title>
            <circle className={`chart-dot chart-dot-${color}`} cx={x} cy={y} r="3.5" />
            {showTick && (
              <text className="chart-axis-label" x={x} y={height - 8} textAnchor="middle">
                {item.index}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

export default function Charts({ summary, advancedSummary }) {
  const mapData = buildMapData(summary.map_stats || []);
  const kdData = reverseRecent(summary.recent_matches || []);
  const adrData = buildAdrData(summary, advancedSummary).filter((item) => item.adr != null);

  return (
    <section className="charts-grid">
      <div className="panel chart-panel">
        <div className="section-heading">
          <p className="eyebrow">Chart</p>
          <h3>Map Winrate</h3>
        </div>
        {mapData.length ? (
          <NativeMapChart data={mapData} />
        ) : (
          <div className="chart-empty">No valid map data available.</div>
        )}
      </div>

      <div className="panel chart-panel">
        <div className="section-heading">
          <p className="eyebrow">Chart</p>
          <h3>Recent KD</h3>
        </div>
        {kdData.length ? (
          <NativeLineChart data={kdData} dataKey="kd" color="green" ariaLabel="Recent KD chart" />
        ) : (
          <div className="chart-empty">No recent KD data available.</div>
        )}
      </div>

      {adrData.length > 0 && (
        <div className="panel chart-panel chart-wide">
          <div className="section-heading">
            <p className="eyebrow">Chart</p>
            <h3>ADR Trend</h3>
          </div>
          <NativeLineChart data={adrData} dataKey="adr" color="yellow" ariaLabel="ADR trend chart" />
        </div>
      )}
    </section>
  );
}
