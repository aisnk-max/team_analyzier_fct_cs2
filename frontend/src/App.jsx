import React, { useEffect, useMemo, useState } from "react";

import { fetchPlayerAnalytics } from "./api";
import AdvancedStats from "./components/AdvancedStats";
import ActionPlan from "./components/ActionPlan";
import ApiUsageWidget from "./components/ApiUsageWidget";
import Charts from "./components/Charts";
import DemoDashboard from "./components/DemoDashboard";
import InsightsPanel from "./components/InsightsPanel";
import MapInsights from "./components/MapInsights";
import MapStatsTable from "./components/MapStatsTable";
import PlayerHeader from "./components/PlayerHeader";
import PlayerSearch from "./components/PlayerSearch";
import RecentMatchesTable from "./components/RecentMatchesTable";
import StatCard from "./components/StatCard";
import TeamAnalytics from "./components/TeamAnalytics";

function formatPercent(value) {
  return value == null ? "N/A" : `${value}%`;
}

function formatNumber(value, digits = 2) {
  return value == null ? "N/A" : Number(value).toFixed(digits);
}

function streakLabel(streak) {
  if (!streak || !streak.type || streak.type === "none") {
    return "N/A";
  }

  return `${streak.count} ${streak.type}${streak.count === 1 ? "" : "s"}`;
}

function SkeletonDashboard() {
  return (
    <div className="dashboard dashboard-loading" aria-label="Loading dashboard">
      <div className="skeleton skeleton-hero" />
      <section className="stats-grid">
        {Array.from({ length: 6 }).map((_, index) => (
          <div className="skeleton skeleton-card" key={index} />
        ))}
      </section>
      <div className="skeleton skeleton-chart" />
      <div className="content-grid">
        <div className="skeleton skeleton-panel" />
        <div className="skeleton skeleton-panel" />
      </div>
    </div>
  );
}

export default function App() {
  const [nickname, setNickname] = useState("");
  const [analyzedNickname, setAnalyzedNickname] = useState("");
  const [limit, setLimit] = useState(50);
  const [activeTab, setActiveTab] = useState("personal");
  const [summary, setSummary] = useState(null);
  const [advancedSummary, setAdvancedSummary] = useState(null);
  const [insights, setInsights] = useState(null);
  const [mapInsights, setMapInsights] = useState(null);
  const [actionPlan, setActionPlan] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const hasData = summary && advancedSummary;
  const mergedSummary = useMemo(
    () => ({ ...(summary || {}), ...(advancedSummary || {}) }),
    [summary, advancedSummary]
  );

  async function runAnalysis(targetNickname, targetLimit) {
    setLoading(true);
    setError("");

    try {
      const data = await fetchPlayerAnalytics(targetNickname, targetLimit);
      setSummary(data.summary);
      setAdvancedSummary(data.advancedSummary);
      setInsights(data.insights);
      setMapInsights(data.mapInsights);
      setActionPlan(data.actionPlan);
    } catch (requestError) {
      setSummary(null);
      setAdvancedSummary(null);
      setInsights(null);
      setMapInsights(null);
      setActionPlan(null);
      setError(requestError.message || "Could not analyze this player.");
    } finally {
      setLoading(false);
    }
  }

  async function handleAnalyze(event) {
    event.preventDefault();

    const targetNickname = nickname.trim();

    if (!targetNickname) {
      setError("Enter a FACEIT nickname.");
      return;
    }

    setAnalyzedNickname(targetNickname);
    await runAnalysis(targetNickname, limit);
  }

  useEffect(() => {
    if (analyzedNickname) {
      runAnalysis(analyzedNickname, limit);
    }
  }, [limit]);

  return (
    <main className="app-shell">
      <section className="topbar">
        <div>
          <p className="eyebrow">FACEIT CS2 Analyzer</p>
          <h1>
            {activeTab === "personal"
              ? "Personal Performance Dashboard"
              : activeTab === "team"
                ? "Team Performance Dashboard"
                : "Demo Tactical Dashboard"}
          </h1>
        </div>
        {activeTab === "personal" && (
          <PlayerSearch
            nickname={nickname}
            limit={limit}
            loading={loading}
            onNicknameChange={setNickname}
            onLimitChange={setLimit}
            onSubmit={handleAnalyze}
          />
        )}
      </section>

      {activeTab !== "demo" && <ApiUsageWidget />}

      <nav className="mode-tabs" aria-label="Analytics mode">
        <button
          className={`mode-tab ${activeTab === "personal" ? "mode-tab-active" : ""}`}
          type="button"
          onClick={() => setActiveTab("personal")}
        >
          Personal Analytics
        </button>
        <button
          className={`mode-tab ${activeTab === "team" ? "mode-tab-active" : ""}`}
          type="button"
          onClick={() => setActiveTab("team")}
        >
          Team Analytics
        </button>
        <button
          className={`mode-tab ${activeTab === "demo" ? "mode-tab-active" : ""}`}
          type="button"
          onClick={() => setActiveTab("demo")}
        >
          Demo Dashboard
        </button>
      </nav>

      {activeTab === "team" && <TeamAnalytics />}

      {activeTab === "demo" && <DemoDashboard />}

      {activeTab === "personal" && (
        <>
          {error && <div className="alert">{error}</div>}

          {!hasData && !loading && !error && (
            <section className="empty-state">
              <h2>Search a FACEIT nickname</h2>
              <p>Analyze recent CS2 matches, maps, role signals, and advanced FACEIT performance stats.</p>
            </section>
          )}

          {loading && (
            <section className="loading-state panel">
              <div className="loader" />
              <p>Fetching FACEIT profile, match history, and advanced stats...</p>
              <SkeletonDashboard />
            </section>
          )}

          {hasData && !loading && (
            <div className="dashboard">
              <PlayerHeader player={mergedSummary} />

              <section className="stats-grid" aria-label="Main stats">
                <StatCard label="Winrate" value={formatPercent(summary.winrate)} accent="orange" />
                <StatCard label="Matches analyzed" value={summary.matches_analyzed ?? "N/A"} />
                <StatCard label="Avg KD" value={formatNumber(summary.avg_kd)} accent="green" />
                <StatCard label="Avg ADR" value={formatNumber(summary.avg_adr, 1)} />
                <StatCard label="Avg HS%" value={formatPercent(summary.avg_hs_percent)} />
                <StatCard label="Current Streak" value={streakLabel(summary.current_streak)} accent="orange" />
              </section>

              <Charts summary={summary} advancedSummary={advancedSummary} />

              <div className="content-grid">
                <MapStatsTable maps={summary.map_stats} />
                <AdvancedStats data={advancedSummary} />
              </div>

              <InsightsPanel insights={insights} advancedSummary={advancedSummary} />

              <ActionPlan actionPlan={actionPlan} />

              <MapInsights mapInsights={mapInsights} />

              <RecentMatchesTable
                matches={summary.recent_matches}
                advancedMatches={advancedSummary.advanced_recent_matches}
              />
            </div>
          )}
        </>
      )}
    </main>
  );
}
