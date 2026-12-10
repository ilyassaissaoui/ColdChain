import { setAudioModeAsync, useAudioPlayer } from "expo-audio";
import * as Device from "expo-device";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Platform, Pressable, Text, Vibration, View } from "react-native";
import { hasActiveAlarm, severity } from "./alarm.mjs";
import { createApi } from "./api.mjs";
import ChatTab from "./ChatTab";
import CheckTab from "./CheckTab";
import { Notifications } from "./notifications";
import { getPushToken } from "./push";
import StatusTab from "./StatusTab";
import { colors, styles } from "./ui";

const TABS = [["status", "Alarme"], ["chat", "Équipe"], ["check", "Vérifier"]];

export default function MainScreen({ session, onLogout }) {
  const api = useMemo(() => createApi({ baseUrl: session.server, token: session.token }), [session]);
  const [tab, setTab] = useState("status");
  const [state, setState] = useState(null);
  const [error, setError] = useState("");
  const [registration, setRegistration] = useState({ ok: false, error: "en cours…" });
  const [testedAt, setTestedAt] = useState("");
  const player = useAudioPlayer(require("../assets/alarme.wav"));
  const ringing = hasActiveAlarm(state);
  const testSound = async () => { player.loop = false; await player.seekTo(0); player.play(); };

  const reload = useCallback(async () => {
    try { setState(await api.state()); setError(""); }
    catch (e) { if (e.status === 401) onLogout(); else setError(e.message === "Network request failed" ? "Serveur injoignable" : e.message); }
  }, [api]);

  // Surveillance au premier plan : toutes les 5 s.
  useEffect(() => { reload(); const timer = setInterval(reload, 5000); return () => clearInterval(timer); }, [reload]);

  // Sonnerie en boucle + vibration tant qu'une alerte n'est pas acquittée (application ouverte).
  useEffect(() => { setAudioModeAsync({ playsInSilentMode: true, shouldPlayInBackground: false, interruptionMode: "doNotMix" }).catch(() => {}); }, []);
  useEffect(() => {
    if (ringing) { player.loop = true; player.play(); Vibration.vibrate([0, 800, 400, 800], true); }
    else { player.pause(); Vibration.cancel(); }
    return () => Vibration.cancel();
  }, [ringing]);

  // Enregistrement du téléphone auprès du serveur (à chaque ouverture : idempotent).
  useEffect(() => {
    let cancelled = false;
    getPushToken()
      .then((token) => api.registerDevice(token, Platform.OS, Device.deviceName || ""))
      .then(() => !cancelled && setRegistration({ ok: true }))
      .catch((e) => !cancelled && setRegistration({ ok: false, error: e.message }));
    return () => { cancelled = true; };
  }, [api]);

  // Notifications : réception (« ring »), ouverture (« seen »).
  useEffect(() => {
    if (!Notifications) return undefined;
    const handle = (content, opened) => {
      const data = content?.data || {};
      if (data.kind === "alarm") { api.ring(data.alert_id).catch(() => {}); if (opened) { api.seen(data.alert_id).catch(() => {}); setTab("status"); reload(); } }
      if (data.kind === "test") setTestedAt(new Date().toLocaleTimeString("fr-FR"));
      if (data.kind === "chat" && opened) setTab("chat");
    };
    const received = Notifications.addNotificationReceivedListener((n) => handle(n.request.content, false));
    const tapped = Notifications.addNotificationResponseReceivedListener((r) => handle(r.notification.request.content, true));
    Notifications.getLastNotificationResponseAsync().then((r) => r && handle(r.notification.request.content, true)).catch(() => {});
    return () => { received.remove(); tapped.remove(); };
  }, [api]);

  const color = colors[severity(state)];
  return <View style={styles.screen}>
    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingHorizontal: 16, paddingBottom: 8 }}>
      <Text style={[styles.title, { color }]}>Cold Chain · {session.username}</Text>
      <Pressable onPress={onLogout}><Text style={styles.label}>Déconnexion</Text></Pressable>
    </View>
    <View style={{ flex: 1 }}>
      {tab === "status" && <StatusTab state={state} error={error} api={api} reload={reload} />}
      {tab === "chat" && <ChatTab api={api} username={session.username} />}
      {tab === "check" && <CheckTab api={api} registration={registration} testedAt={testedAt} onTestSound={testSound} />}
    </View>
    <View style={styles.tabs}>
      {TABS.map(([id, label]) => <Pressable key={id} style={styles.tab} onPress={() => setTab(id)}>
        <Text style={{ fontWeight: tab === id ? "700" : "400", color: tab === id ? color : "#55706a" }}>{label}{id === "status" && ringing ? " ●" : ""}</Text>
      </Pressable>)}
    </View>
  </View>;
}
