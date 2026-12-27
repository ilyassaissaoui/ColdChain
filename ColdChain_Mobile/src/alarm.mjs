// Logique pure (sans React) : testable avec « npm test ».

export const hasActiveAlarm = (state) => Array.isArray(state?.alarms) && state.alarms.length > 0;

// « Je suis réveillé » : silence de ce téléphone, pour un seul incident. Renvoie l'heure de reprise, 0 si la sonnerie n'est pas coupée.
export const SILENCE_MS = 20 * 60_000;
export function mutedUntil(record, incident, now = Date.now()) {
  const left = record?.incident === incident ? record.until - now : 0;
  return left > 0 && left <= SILENCE_MS ? record.until : 0;   // plus long que prévu = heure du téléphone reculée : on sonne
}

// Données jointes à une notification, quelle que soit la forme exacte livrée par le système :
// objet direct, notification complète, ou chaîne JSON (« dataString » / « body » d'Expo).
export function alertIdFrom(payload) {
  const candidates = [
    payload?.notification?.request?.content?.data,
    payload?.request?.content?.data,
    payload?.data,
    payload,
  ];
  for (let candidate of candidates) {
    for (let depth = 0; depth < 3 && candidate; depth++) {
      if (typeof candidate === "string") {
        try { candidate = JSON.parse(candidate); } catch { candidate = null; break; }
      }
      if (candidate?.kind === "alarm" && Number.isInteger(candidate.alert_id)) return candidate.alert_id;
      candidate = candidate?.dataString ?? candidate?.body ?? null;
    }
  }
  return null;
}

// Coches de réception, comme dans une messagerie. `missing` : la personne n'a pas encore été atteinte.
const RECEPTION = {
  seen: ["✓✓", "Vue", "#1b7fc4"], received: ["✓✓", "Reçue par le téléphone", "#6b7f79"],
  sent: ["✓", "Envoyée, pas encore reçue"], sending: ["…", "Envoi en cours"],
  failed: ["✗", "Échec de l'envoi"], none: ["✗", "Aucun téléphone enregistré"],
  planned: ["◷", "Sera alerté si l'incident dure encore", "#6b7f79"],
};
export function describeReception(row, time = String) {
  const [tick, text, color] = RECEPTION[row.state] || ["?", row.state];
  return { tick, text: color ? `${text} · ${time(row.at)}` : text, color: color || "#c0392b", missing: !color };
}

// "ok" | "alarm" | "destroyed" — pilote la couleur de l'écran.
export function severity(state) {
  if (state?.incident?.destroyed) return "destroyed";
  if (state?.incident || hasActiveAlarm(state)) return "alarm";
  return "ok";
}

export const isStale = (latest, limitMinutes = 60) => !latest || latest.age_minutes > limitMinutes;

export function describeDuration(minutes) {
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`;
}
