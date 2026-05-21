import React, { useEffect, useState } from "react";

import { fetchApiUsage } from "../api";

function formatValue(value, suffix = "") {
  return value == null ? "N/A" : `${value}${suffix}`;
}

function formatTime(value) {
  if (!value) return "None";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function usageTone(realRequests = 0, rateLimited = 0) {
  if (rateLimited > 0 || realRequests >= 8000) return "red";
  if (realRequests >= 5000) return "orange";
  return "green";
}

function warningText(usage) {
  if (!usage) return null;
  if ((usage.rate_limited_count_last_1_hour || 0) > 0) {
    return "FACEIT rate limit was hit recently. Cooldown may serve cached data only.";
  }
  if ((usage.real_faceit_requests_last_1_hour || 0) >= 9000) {
    return "Critical usage: new FACEIT requests are blocked and cached data is preferred.";
  }
  if ((usage.real_faceit_requests_last_1_hour || 0) >= 8000) {
    return "High usage: force refresh requests are blocked to protect API limits.";
  }
  if ((usage.real_faceit_requests_last_1_hour || 0) >= 5000) {
    return "Usage is elevated. Cache is helping protect FACEIT API limits.";
  }
  return null;
}

export default function ApiUsageWidget() {
  const [usage, setUsage] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;

    async function loadUsage() {
      try {
        const data = await fetchApiUsage();
        if (!cancelled) {
          setUsage(data);
          setError("");
        }
      } catch (requestError) {
        if (!cancelled) {
          setError(requestError.message || "API usage unavailable.");
        }
      }
    }

    loadUsage();
    const interval = window.setInterval(loadUsage, 30000);

    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  const tone = usageTone(
    usage?.real_faceit_requests_last_1_hour,
    usage?.rate_limited_count_last_1_hour
  );
  const warning = warningText(usage);

  return (
    <section className={`api-usage-widget api-usage-${tone}`} aria-label="API Usage">
      <div>
        <p className="eyebrow">API Usage</p>
        <h3>FACEIT Limits</h3>
      </div>

      {error ? (
        <p className="muted-copy">{error}</p>
      ) : (
        <>
          <div className="api-usage-grid">
            <article>
              <span>Real Requests / Hour</span>
              <strong>{formatValue(usage?.real_faceit_requests_last_1_hour)}</strong>
            </article>
            <article>
              <span>Cache Hit Rate</span>
              <strong>{formatValue(usage?.cache_hit_rate_last_1_hour, "%")}</strong>
            </article>
            <article>
              <span>429 Count</span>
              <strong>{formatValue(usage?.rate_limited_count_last_1_hour)}</strong>
            </article>
            <article>
              <span>Last 429</span>
              <strong>{formatTime(usage?.last_429_at)}</strong>
            </article>
          </div>
          {warning && <p className="api-usage-warning">{warning}</p>}
        </>
      )}
    </section>
  );
}
