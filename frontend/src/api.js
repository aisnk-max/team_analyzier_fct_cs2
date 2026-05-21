const API_BASE_URL = "http://127.0.0.1:8000";

async function fetchJson(path) {
  const response = await fetch(`${API_BASE_URL}${path}`);

  if (!response.ok) {
    let message = `Request failed with ${response.status}`;

    try {
      const errorBody = await response.json();
      if (typeof errorBody.detail === "string") {
        message = errorBody.detail;
      } else if (errorBody.detail?.message) {
        message = errorBody.detail.message;
      }
    } catch {
      // Keep the HTTP status message when the backend does not return JSON.
    }

    throw new Error(message);
  }

  return response.json();
}

async function postJson(path, body) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    let message = `Request failed with ${response.status}`;

    try {
      const errorBody = await response.json();
      if (typeof errorBody.detail === "string") {
        message = errorBody.detail;
      } else if (errorBody.detail?.message) {
        message = errorBody.detail.message;
      }
    } catch {
      // Keep the HTTP status message when the backend does not return JSON.
    }

    throw new Error(message);
  }

  return response.json();
}

export async function fetchPlayerAnalytics(nickname, limit = 50) {
  const encodedNickname = encodeURIComponent(nickname.trim());
  const query = `limit=${limit}`;

  const [summary, advancedSummary, insights, mapInsights, actionPlan] = await Promise.all([
    fetchJson(`/player/${encodedNickname}/summary?${query}`),
    fetchJson(`/player/${encodedNickname}/advanced-summary?${query}`),
    fetchJson(`/player/${encodedNickname}/insights?${query}`),
    fetchJson(`/player/${encodedNickname}/map-insights?${query}`),
    fetchJson(`/player/${encodedNickname}/action-plan?${query}`),
  ]);

  return { summary, advancedSummary, insights, mapInsights, actionPlan };
}

export async function fetchPlayerInsights(nickname, limit = 50) {
  const encodedNickname = encodeURIComponent(nickname.trim());
  return fetchJson(`/player/${encodedNickname}/insights?limit=${limit}`);
}

export async function fetchPlayerMapInsights(nickname, limit = 50) {
  const encodedNickname = encodeURIComponent(nickname.trim());
  return fetchJson(`/player/${encodedNickname}/map-insights?limit=${limit}`);
}

export async function fetchPlayerActionPlan(nickname, limit = 50) {
  const encodedNickname = encodeURIComponent(nickname.trim());
  return fetchJson(`/player/${encodedNickname}/action-plan?limit=${limit}`);
}

export async function fetchApiUsage() {
  return fetchJson("/api-usage");
}

export async function fetchTeamAnalytics(payload, forceRefresh = false) {
  const requestPayload = {
    ...payload,
    force_refresh: forceRefresh,
  };
  const summary = await postJson("/team/summary", requestPayload);
  const [insights, veto, synergy] = await Promise.all([
    postJson("/team/insights", requestPayload),
    postJson("/team/veto-assistant", requestPayload),
    postJson("/team/synergy", requestPayload),
  ]);

  return { summary, insights, veto, synergy };
}
