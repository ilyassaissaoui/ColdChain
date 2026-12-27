// « Je suis réveillé » : coupe la sonnerie de CE téléphone pendant 20 minutes. Le serveur, l'incident et les autres
// opérateurs ne changent pas ; la sonnerie reprend seule si l'incident dure encore.
// Android construit : la sonnerie native s'en charge, application fermée comprise. Expo Go et iPhone : l'application elle-même.
import * as SecureStore from "expo-secure-store";
import { SILENCE_MS, mutedUntil } from "./alarm.mjs";
import { Ringer } from "./ringer";

const KEY = "coldchain-silence";   // { incident, until }
let record = null;
const loaded = SecureStore.getItemAsync(KEY).then((value) => { record ??= JSON.parse(value || "null"); }).catch(() => {});

/** Heure (ms) de reprise de la sonnerie pour cet incident, 0 si elle n'est pas coupée. */
export async function silencedUntil(incident) {
  if (Ringer) return Ringer.silencedUntil(incident);
  await loaded;
  return mutedUntil(record, incident);
}

export function silence(alarm) {
  if (Ringer) return Ringer.silence(alarm.incident, alarm.round, alarm.receipt, alarm.message);
  record = { incident: alarm.incident, until: Date.now() + SILENCE_MS };
  SecureStore.setItemAsync(KEY, JSON.stringify(record)).catch(() => {});
  return record.until;
}

/** À la déconnexion : le compte suivant ne doit pas hériter du silence. */
export function forgetSilence() {
  record = null;
  SecureStore.deleteItemAsync(KEY).catch(() => {});
}
