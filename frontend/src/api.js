const API_BASE_URL = "http://127.0.0.1:8000";
const DEMO_API_BASE_URL = "http://127.0.0.1:8010";

async function parseErrorMessage(response) {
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

  return message;
}

async function fetchJson(path, baseUrl = API_BASE_URL) {
  const response = await fetch(`${baseUrl}${path}`);

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  return response.json();
}

async function postJson(path, body, baseUrl = API_BASE_URL) {
  const response = await fetch(`${baseUrl}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  return response.json();
}

async function deleteJson(path, baseUrl = API_BASE_URL) {
  const response = await fetch(`${baseUrl}${path}`, { method: "DELETE" });

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  return response.json();
}

async function postForm(path, formData, baseUrl = API_BASE_URL) {
  const response = await fetch(`${baseUrl}${path}`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  return response.json();
}

export async function fetchPlayerAnalytics(nickname, limit = 50) {
  const encodedNickname = encodeURIComponent(nickname.trim());
  return fetchJson(`/player/${encodedNickname}/analytics?limit=${limit}`);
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

export async function fetchDemoTeams() {
  return fetchJson("/teams", DEMO_API_BASE_URL);
}

export async function createDemoTeam(payload) {
  return postJson("/teams", payload, DEMO_API_BASE_URL);
}

export async function fetchDemoTeamDashboard(teamId) {
  return fetchJson(`/teams/${encodeURIComponent(teamId)}/dashboard`, DEMO_API_BASE_URL);
}

export async function fetchTeamDemos(teamId) {
  const demos = await fetchJson("/demos?limit=200", DEMO_API_BASE_URL);
  return demos.filter((demo) => demo.team_id === teamId);
}

export async function uploadTeamDemo(teamId, file) {
  const formData = new FormData();
  formData.append("file", file);
  return postForm(`/teams/${encodeURIComponent(teamId)}/demos/upload`, formData, DEMO_API_BASE_URL);
}

export async function deleteDemo(demoId) {
  return deleteJson(`/demos/${encodeURIComponent(demoId)}`, DEMO_API_BASE_URL);
}

export async function reparseDemo(demoId) {
  return postJson(`/demos/${encodeURIComponent(demoId)}/reparse`, {}, DEMO_API_BASE_URL);
}
