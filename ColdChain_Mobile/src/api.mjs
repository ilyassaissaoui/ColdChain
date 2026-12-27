// Client de l'API Cold Chain. `fetchImpl` est injectable pour les tests.
// `tokens` = { access, refresh }. Le jeton d'accès, court, est renouvelé tout seul ; `onTokens` enregistre les nouveaux.
const LABELS = { email: "E-mail", phone: "Téléphone", password: "Mot de passe" };

// Message lisible à partir d'une réponse d'erreur : { detail } ou { champ: ["message"] }.
function explain(data, status) {
  if (data?.detail) return data.detail;
  const lines = Object.entries(data || {}).map(([field, text]) => (LABELS[field] ? LABELS[field] + " : " : "") + [].concat(text).join(" "));
  return lines.join(" ") || "Erreur " + status;
}

export function createApi({ baseUrl, tokens = null, onTokens = () => {}, fetchImpl = globalThis.fetch }) {
  const root = baseUrl.trim().replace(/\/+$/, "");
  let current = tokens;
  let renewing = null;

  async function send(method, path, body, access) {
    const response = await fetchImpl(root + path, {
      method,
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...(access ? { Authorization: "Bearer " + access } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = null;
    try { data = await response.json(); } catch { /* corps vide */ }
    if (!response.ok) {
      const error = new Error(explain(data, response.status));
      error.status = response.status;
      throw error;
    }
    return data;
  }

  async function keep(next) {
    current = { access: next.access, refresh: next.refresh };
    await onTokens(current);
  }

  // Un seul renouvellement à la fois, même si plusieurs écrans reçoivent un refus au même moment.
  // Une panne de réseau ici n'est pas un refus : l'erreur n'a pas de statut 401 et la session est gardée.
  function renew() {
    renewing ??= send("POST", "/api/auth/refresh/", { refresh: current.refresh }).then(keep).finally(() => { renewing = null; });
    return renewing;
  }

  async function request(method, path, body) {
    const used = current?.access;
    try { return await send(method, path, body, used); }
    catch (error) {
      if (error.status !== 401 || !current?.refresh) throw error;
      if (current.access === used) await renew();
      return send(method, path, body, current.access);
    }
  }

  return {
    login: (email, password) => send("POST", "/api/auth/token/", { email, password }),
    forgotPassword: (email) => send("POST", "/api/auth/forgot/", { email }),
    logout: () => send("POST", "/api/auth/logout/", { refresh: current.refresh }),
    profile: () => request("GET", "/api/profile/"),
    saveProfile: (changes) => request("PATCH", "/api/profile/", changes),
    changePassword: async (currentPassword, password) => keep(await request("POST", "/api/profile/password/", { current_password: currentPassword, password })),
    registerDevice: (pushToken, platform, label, rings = false) => request("POST", "/api/devices/", { token: pushToken, platform, label, rings }),
    unregisterDevice: (pushToken) => request("DELETE", "/api/devices/", { token: pushToken }),
    testAlarm: () => request("POST", "/api/devices/test/"),
    state: () => request("GET", "/api/state/"),
    ring: (id) => request("POST", `/api/alarms/${id}/ring/`),
    seen: (id) => request("POST", `/api/alarms/${id}/seen/`),
    conversations: () => request("GET", "/api/conversations/"),
    chat: (after, incident) => request("GET", `/api/chat/?after=${after || 0}${incident ? `&incident=${incident}` : ""}`),
    send: (text, incident) => request("POST", "/api/chat/", { text, ...(incident ? { incident } : {}) }),
  };
}
