import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { createApi } from "./src/api.mjs";
import LoginScreen from "./src/LoginScreen";
import MainScreen from "./src/MainScreen";
import { getPushToken, installForegroundHandler, setupChannels } from "./src/push";
import { Ringer } from "./src/ringer";
import { clearSession, loadSession, saveSession } from "./src/storage";

installForegroundHandler();

export default function App() {
  const [session, setSession] = useState(undefined);   // undefined = lecture en cours, null = déconnecté

  useEffect(() => {
    setupChannels().catch(() => {});
    loadSession().then(setSession);
  }, []);

  async function logout() {
    // Le téléphone ne doit plus sonner pour ce compte une fois déconnecté.
    const old = session;
    setSession(null);
    Ringer?.stop();
    Ringer?.configure("");
    await clearSession();
    if (old) {
      try {
        const pushToken = await getPushToken();
        await createApi({ baseUrl: old.server, token: old.token }).unregisterDevice(pushToken);
      } catch { /* hors ligne : le serveur oubliera ce téléphone à sa prochaine erreur « DeviceNotRegistered » */ }
    }
  }

  if (session === undefined) return <View style={{ flex: 1, justifyContent: "center" }}><ActivityIndicator /></View>;
  return <>
    <StatusBar style="dark" />
    {session
      ? <MainScreen session={session} onLogout={logout} />
      : <LoginScreen initialServer="" onLoggedIn={async (s) => { await saveSession(s); setSession(s); }} />}
  </>;
}
