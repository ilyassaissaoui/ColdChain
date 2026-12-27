import * as SecureStore from "expo-secure-store";

const KEY = "coldchain-session";   // { server, username, role, tokens: { access, refresh } }

// Une session d'avant les jetons JWT est ignorée : il faut se reconnecter une fois.
export async function loadSession() {
  try {
    const session = JSON.parse((await SecureStore.getItemAsync(KEY)) || "null");
    return session?.tokens?.refresh ? session : null;
  } catch { return null; }
}
export const saveSession = (session) => SecureStore.setItemAsync(KEY, JSON.stringify(session));
export const clearSession = () => SecureStore.deleteItemAsync(KEY);
