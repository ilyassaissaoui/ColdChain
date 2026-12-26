// Client de l'API Cold Chain. `fetchImpl` est injectable pour les tests.
export function createApi({ baseUrl, token = null, fetchImpl = globalThis.fetch }) {
  const root = baseUrl.trim().replace(/\/+$/, "");

  async function request(method, path, body) {
    const response = await fetchImpl(root + path, {
      method,
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...(token ? { Authorization: "Token " + token } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = null;
    try { data = await response.json(); } catch { /* corps vide */ }
    if (!response.ok) {
      const error = new Error(data?.detail || "Erreur " + response.status);
      error.status = response.status;
      throw error;
    }
    return data;
  }

  return {
    login: (username, password) => request("POST", "/api/auth/token/", { username, password }),
    registerDevice: (pushToken, platform, label, rings = false) => request("POST", "/api/devices/", { token: pushToken, platform, label, rings }),
    unregisterDevice: (pushToken) => request("DELETE", "/api/devices/", { token: pushToken }),
    testAlarm: () => request("POST", "/api/devices/test/"),
    state: () => request("GET", "/api/state/"),
    ring: (id) => request("POST", `/api/alarms/${id}/ring/`),
    seen: (id) => request("POST", `/api/alarms/${id}/seen/`),
    ack: (id, note) => request("POST", `/api/alarms/${id}/ack/`, { note }),
    conversations: () => request("GET", "/api/conversations/"),
    chat: (after, incident) => request("GET", `/api/chat/?after=${after || 0}${incident ? `&incident=${incident}` : ""}`),
    send: (text, incident) => request("POST", "/api/chat/", { text, ...(incident ? { incident } : {}) }),
  };
}
