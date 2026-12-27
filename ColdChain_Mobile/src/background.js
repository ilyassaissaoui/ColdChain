// Exécuté par la tâche de fond d'Expo quand une notification arrive alors que l'application n'est pas au premier plan.
// Meilleur effort : si le système ne lance pas la tâche (application fermée de force, économie d'énergie),
// la réception reste simplement « non confirmée » côté serveur, sans autre conséquence.
import { alertIdFrom } from "./alarm.mjs";
import { createApi } from "./api.mjs";
import { loadSession, saveSession } from "./storage";

export async function reportRing(payload) {
  const id = alertIdFrom(payload);
  if (id === null) return;
  const session = await loadSession();
  if (!session) return;
  const onTokens = (tokens) => saveSession({ ...session, tokens });
  try { await createApi({ baseUrl: session.server, tokens: session.tokens, onTokens }).ring(id); } catch { /* réessayé à l'ouverture */ }
}
