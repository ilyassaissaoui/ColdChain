import { useEffect } from "react";
import { Linking, Pressable, ScrollView, Text, View } from "react-native";
import { SILENCE_MS, describeDuration, describeReception, isStale, severity } from "./alarm.mjs";
import { colors, styles } from "./ui";

const time = (value) => (value ? new Date(value).toLocaleString("fr-FR") : "—");

function AlarmCard({ alarm, api, muted, onSilence }) {
  // Afficher l'alerte compte comme « vue » : le serveur le consigne dans le journal d'audit.
  useEffect(() => { if (!alarm.seen_at) api.seen(alarm.id).catch(() => {}); }, [alarm.id]);

  return <View style={[styles.card, { borderColor: colors.alarm, borderWidth: 2 }]}>
    <Text style={[styles.title, { color: colors.alarm }]}>ALARME</Text>
    <Text style={styles.text}>{alarm.message}</Text>
    <Text style={styles.label}>Envoyée {time(alarm.sent)} · {alarm.pushes} envoi(s) · {alarm.rang_at ? "réception confirmée" : "réception non confirmée"}</Text>
    <Text style={[styles.text, { fontWeight: "700" }]}>La sonnerie s'arrête toute seule au retour à la normale.</Text>
    {muted
      ? <Text style={[styles.text, { color: colors.ok, fontWeight: "700" }]}>Coupée sur ce téléphone jusqu'à {new Date(muted).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}. Elle reprendra si l'incident dure encore.</Text>
      : <>
        <Pressable accessibilityRole="button" style={styles.button} onPress={() => onSilence(alarm)}>
          <Text style={styles.buttonText}>Je suis réveillé : couper {SILENCE_MS / 60_000} min</Text>
        </Pressable>
        <Text style={styles.label}>Sur ce téléphone seulement : l'incident continue et les autres opérateurs restent alertés.</Text>
      </>}
    <Text style={styles.label}>Prévenez l'équipe dans l'onglet Conversations. Après une heure, l'opérateur suivant est alerté aussi.</Text>
  </View>;
}

function Reception({ rows }) {
  return <View style={styles.card}>
    <Text style={styles.title}>Qui a reçu l'alerte ?</Text>
    {rows.map((row) => {
      const { tick, text, color, missing } = describeReception(row, time);
      return <View key={row.recipient} style={{ flexDirection: "row", gap: 10, paddingVertical: 4 }}>
        <Text style={{ color, fontWeight: "700", fontSize: 17, minWidth: 26 }}>{tick}</Text>
        <View style={{ flex: 1 }}>
          <Text style={styles.text}>{row.role || row.recipient}</Text>
          <Text style={missing ? styles.error : styles.label}>{text}{row.state === "sent" ? " : téléphone éteint ou sans réseau ?" : ""}</Text>
          {missing && row.phone ? <Pressable accessibilityRole="link" onPress={() => Linking.openURL("tel:" + row.phone.replace(/[^+\d]/g, ""))}>
            <Text style={[styles.text, { color: colors.ok, fontWeight: "700", paddingVertical: 6 }]}>Appeler {row.phone}</Text>
          </Pressable> : null}
        </View>
      </View>;
    })}
  </View>;
}

export default function StatusTab({ state, error, api, muted, onSilence }) {
  if (!state) return <View style={styles.pad}><Text style={styles.text}>{error || "Chargement…"}</Text></View>;
  const level = severity(state);
  const latest = state.latest;
  const stale = isStale(latest);
  return <ScrollView contentContainerStyle={styles.pad}>
    {error ? <Text style={styles.error}>{error}</Text> : null}
    <View style={[styles.card, { borderColor: colors[level], borderWidth: 2 }]}>
      <Text style={[styles.title, { color: colors[level] }]}>
        {level === "ok" ? "Tout est normal" : level === "destroyed" ? "RÉACTIFS COMPROMIS" : "Incident en cours"}
      </Text>
      {state.incident ? <>
        <Text style={styles.text}>Incident #{state.incident.id} · depuis {describeDuration(state.incident.minutes)}{state.incident.peak == null ? "" : ` · extrême ${state.incident.peak} °C`}</Text>
        <Text style={styles.label}>{state.incident.cause}</Text>
        {state.incident.destroyed && <Text style={styles.error}>Plus de 10 h hors plage : les réactifs sont considérés comme inutilisables.</Text>}
      </> : null}
    </View>
    <View style={styles.card}>
      <Text style={styles.label}>Dernière mesure</Text>
      <Text style={styles.big}>{latest ? `${latest.temperature} °C · ${latest.humidity} %` : "Aucune mesure"}</Text>
      <Text style={stale ? styles.error : styles.label}>
        {latest ? `${time(latest.date)} · il y a ${latest.age_minutes} min${stale ? " : donnée ancienne" : ""}` : "En attente du capteur"}
      </Text>
    </View>
    {state.alarms.map((alarm) => <AlarmCard key={alarm.id} alarm={alarm} api={api} muted={muted} onSilence={onSilence} />)}
    {state.reception?.length > 0 && <Reception rows={state.reception} />}
  </ScrollView>;
}
