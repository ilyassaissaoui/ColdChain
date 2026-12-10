import * as SecureStore from "expo-secure-store";

const KEY = "coldchain-session";

export async function loadSession() {
  try { return JSON.parse((await SecureStore.getItemAsync(KEY)) || "null"); } catch { return null; }
}
export const saveSession = (session) => SecureStore.setItemAsync(KEY, JSON.stringify(session));
export const clearSession = () => SecureStore.deleteItemAsync(KEY);
