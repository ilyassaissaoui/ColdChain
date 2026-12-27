import { StatusBar } from "expo-status-bar";
import { useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { createApi } from "./src/api.mjs";
import LoginScreen from "./src/LoginScreen";
import MainScreen from "./src/MainScreen";
import { getPushToken, installForegroundHandler, setupChannels } from "./src/push";
import { Ringer } from "./src/ringer";
import { forgetSilence } from "./src/silence";
import { clearSession, loadSession, saveSession } from "./src/storage";

installForegroundHandler();

export default function App() {
  const [session, setSession] = useState(undefined);   // undefined = lecture en cours, null = déconnecté
  const active = useRef(null);                         // une session quittée ne doit plus rien enregistrer

  function open(next) { active.current = next; setSession(next); }

  useEffect(() => {
    setupChannels().catch(() => {});
    loadSession().then(open);
  }, []);

  const api = useMemo(() => session && createApi({
    baseUrl: session.server, tokens: session.tokens,
    onTokens: async (tokens) => { if (active.current === session) await saveSession({ ...session, tokens }); },
  }), [session]);

  async function logout() {
    // Le téléphone ne doit plus sonner pour ce compte une fois déconnecté.
    open(null);
    Ringer?.stop();
    forgetSilence();
    Ringer?.configure("");
    await clearSession();
    try { await api.unregisterDevice(await getPushToken()); }
    catch { /* hors ligne : le serveur oubliera ce téléphone à sa prochaine erreur « DeviceNotRegistered » */ }
    await api.logout().catch(() => {});
  }

  if (session === undefined) return <View style={{ flex: 1, justifyContent: "center" }}><ActivityIndicator /></View>;
  return <>
    <StatusBar style="dark" />
    {session
      ? <MainScreen session={session} api={api} onLogout={logout} />
      : <LoginScreen initialServer="" onLoggedIn={async (s) => { await saveSession(s); open(s); }} />}
  </>;
}
