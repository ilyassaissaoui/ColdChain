import { setAudioModeAsync, useAudioPlayer } from "expo-audio";
import * as Device from "expo-device";
import { useCallback, useEffect, useRef, useState } from "react";
import { Platform, Pressable, Text, Vibration, View } from "react-native";
import { hasActiveAlarm, severity } from "./alarm.mjs";
import ChatTab from "./ChatTab";
import CheckTab from "./CheckTab";
import { Notifications } from "./notifications";
import ProfileTab from "./ProfileTab";
import { getPushToken } from "./push";
import { Ringer } from "./ringer";
import { silence, silencedUntil } from "./silence";
import StatusTab from "./StatusTab";
import { colors, styles } from "./ui";

const TABS = [["status", "Alarme"], ["chat", "Conversations"], ["check", "Vérifier"], ["profile", "Profil"]];

export default function MainScreen({ session, api, onLogout }) {
  const [tab, setTab] = useState("status");
  const [conversation, setConversation] = useState(null);   // incident dont la conversation est ouverte
  const [state, setState] = useState(null);
  const [error, setError] = useState("");
  const [registration, setRegistration] = useState({ ok: false, error: "en cours…" });
  const [testedAt, setTestedAt] = useState("");
  const player = useAudioPlayer(require("../assets/alarme.wav"));
  const [muted, setMuted] = useState(0);                    // heure de reprise de la sonnerie, 0 = pas coupée
  const alerted = hasActiveAlarm(state);
  const ringing = alerted && !muted;
  const alarm = state?.alarms?.[0];
  const incident = useRef(null);                            // reste connu si le serveur ne répond plus : la reprise en dépend
  const rang = useRef(false);
  const testSound = async () => { player.loop = false; await player.seekTo(0); player.play(); };

  const reload = useCallback(async () => {
    try { const next = await api.state(); incident.current = next.alarms[0]?.incident ?? null; setState(next); setError(""); }
    catch (e) { if (e.status === 401) onLogout(); else setError(/network request failed|fetch failed/i.test(e.message) ? "Serveur injoignable" : e.message); }
    setMuted(incident.current === null ? 0 : await silencedUntil(incident.current));
  }, [api]);

  // Surveillance au premier plan : toutes les 5 s.
  useEffect(() => { reload(); const timer = setInterval(reload, 5000); return () => clearInterval(timer); }, [reload]);

  // Sonnerie en boucle + vibration jusqu'au retour à la normale (application ouverte).
  useEffect(() => { setAudioModeAsync({ playsInSilentMode: true, shouldPlayInBackground: false, interruptionMode: "doNotMix" }).catch(() => {}); }, []);
  // Avec la sonnerie native, l'écran ne fait que la déclencher : elle ignore un rappel déjà sonné, et gère elle-même le silence.
  useEffect(() => { Ringer?.configure(session.server); }, [session]);
  useEffect(() => {
    if (!Ringer) return;
    if (alerted) Ringer.start(alarm.incident, alarm.round, alarm.receipt, alarm.message);
    else if (rang.current) Ringer.stop();
    rang.current = alerted;
  }, [alerted, alarm?.incident, alarm?.round]);
  useEffect(() => {
    if (Ringer) return undefined;
    if (ringing) { player.loop = true; player.play(); Vibration.vibrate([0, 800, 400, 800], true); }
    else { player.pause(); Vibration.cancel(); }
    return () => Vibration.cancel();
  }, [ringing]);

  // Enregistrement du téléphone auprès du serveur (à chaque ouverture : idempotent).
  useEffect(() => {
    let cancelled = false;
    getPushToken()
      .then((token) => api.registerDevice(token, Platform.OS, Device.deviceName || "", !!Ringer))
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
      if (data.kind === "chat" && opened) { setConversation(data.incident_id || null); setTab("chat"); }
    };
    const received = Notifications.addNotificationReceivedListener((n) => handle(n.request.content, false));
    const tapped = Notifications.addNotificationResponseReceivedListener((r) => handle(r.notification.request.content, true));
    Notifications.getLastNotificationResponseAsync().then((r) => r && handle(r.notification.request.content, true)).catch(() => {});
    return () => { received.remove(); tapped.remove(); };
  }, [api]);

  const color = colors[severity(state)];
  return <View style={styles.screen}>
    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingHorizontal: 16, paddingBottom: 8 }}>
      <Text style={[styles.title, { color }]}>Cold Chain</Text>
      <Text style={styles.label}>{session.role}</Text>
    </View>
    <View style={{ flex: 1 }}>
      {tab === "status" && <StatusTab state={state} error={error} api={api} muted={muted} onSilence={(target) => setMuted(silence(target))} />}
      {tab === "chat" && <ChatTab api={api} username={session.username} incident={conversation} onSelect={setConversation} />}
      {tab === "check" && <CheckTab api={api} registration={registration} testedAt={testedAt} onTestSound={testSound} />}
      {tab === "profile" && <ProfileTab api={api} ringing={alerted} onLogout={onLogout} />}
    </View>
    <View style={styles.tabs}>
      {TABS.map(([id, label]) => <Pressable key={id} style={styles.tab} onPress={() => { setTab(id); if (id === "chat") setConversation(null); }}>
        <Text numberOfLines={1} adjustsFontSizeToFit style={{ fontSize: 13, fontWeight: tab === id ? "700" : "400", color: tab === id ? color : "#55706a" }}>{label}{id === "status" && alerted ? " ●" : ""}</Text>
      </Pressable>)}
    </View>
  </View>;
}
