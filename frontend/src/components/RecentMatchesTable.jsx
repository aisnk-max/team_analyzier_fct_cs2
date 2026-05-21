import React, { useState } from "react";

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

function shortDate(value) {
  if (!value) return "N/A";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export default function RecentMatchesTable({ matches = [], advancedMatches = [] }) {
  const [expanded, setExpanded] = useState(false);
  const advancedByMatchId = new Map(advancedMatches.map((match) => [match.match_id, match]));
  const visibleMatches = expanded ? matches : matches.slice(0, 20);

  return (
    <section className="panel table-panel">
      <div className="section-heading">
        <p className="eyebrow">Recent</p>
        <h3>Recent Matches</h3>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Map</th>
              <th>Result</th>
              <th>K-D-A</th>
              <th>KD</th>
              <th>HS%</th>
              <th title="ADR = average damage per round. It shows how much damage you create, even when you don’t get kills.">
                ADR
              </th>
              <th>Entry</th>
            </tr>
          </thead>
          <tbody>
            {matches.length === 0 && (
              <tr>
                <td colSpan="8">No recent matches available.</td>
              </tr>
            )}
            {visibleMatches.map((match) => {
              const advanced = advancedByMatchId.get(match.match_id) || {};
              const adr = match.adr ?? advanced.adr ?? null;
              return (
                <tr key={match.match_id}>
                  <td>{shortDate(match.date)}</td>
                  <td>{match.map || "N/A"}</td>
                  <td>
                    <span className={`result-pill result-${match.result}`}>{match.result || "unknown"}</span>
                  </td>
                  <td>
                    {formatValue(match.kills)}-{formatValue(match.deaths)}-{formatValue(match.assists)}
                  </td>
                  <td>{formatValue(match.kd)}</td>
                  <td>{formatValue(match.hs_percent, "%")}</td>
                  <td>
                    <span
                      className={`adr-pill adr-${adrStatus(adr)}`}
                      title="ADR = average damage per round. It shows how much damage you create, even when you don’t get kills."
                    >
                      {formatValue(adr)}
                    </span>
                  </td>
                  <td>{formatValue(advanced.entry_success_rate, "%")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {matches.length > 20 && (
        <button className="table-toggle" type="button" onClick={() => setExpanded((value) => !value)}>
          {expanded ? "Show less" : `Show all matches (${matches.length})`}
        </button>
      )}
    </section>
  );
}
