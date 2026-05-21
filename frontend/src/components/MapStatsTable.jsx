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

function formatValue(value, suffix = "") {
  return value == null ? "N/A" : `${value}${suffix}`;
}

function adrStatus(value) {
  if (value == null) return "unknown";
  if (value >= 85) return "high";
  if (value >= 75) return "solid";
  if (value >= 65) return "low";
  return "problem";
}

export default function MapStatsTable({ maps = [] }) {
  const validMaps = maps.filter((map) => typeof map.map === "string" && VALID_MAPS.has(map.map.trim().toLowerCase()));

  return (
    <section className="panel table-panel">
      <div className="section-heading">
        <p className="eyebrow">Maps</p>
        <h3>Map Performance</h3>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Map</th>
              <th>Matches</th>
              <th>W-L</th>
              <th>Winrate</th>
              <th>KD</th>
              <th title="ADR = average damage per round. It shows how much damage you create, even when you don’t get kills.">
                ADR
              </th>
              <th>HS%</th>
            </tr>
          </thead>
          <tbody>
            {validMaps.length === 0 && (
              <tr>
                <td colSpan="7">No map data available.</td>
              </tr>
            )}
            {validMaps.map((map) => (
              <tr key={map.map}>
                <td>{map.map}</td>
                <td>{formatValue(map.matches)}</td>
                <td>
                  {formatValue(map.wins)}-{formatValue(map.losses)}
                </td>
                <td>{formatValue(map.winrate, "%")}</td>
                <td>{formatValue(map.avg_kd)}</td>
                <td>
                  <span
                    className={`adr-pill adr-${adrStatus(map.avg_adr)}`}
                    title="ADR = average damage per round. It shows how much damage you create, even when you don’t get kills."
                  >
                    {formatValue(map.avg_adr)}
                  </span>
                </td>
                <td>{formatValue(map.avg_hs_percent, "%")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
