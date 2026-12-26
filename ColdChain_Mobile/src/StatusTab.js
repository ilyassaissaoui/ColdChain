import { useEffect, useState } from "react";
import { Linking, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { describeDuration, describeReception, isStale, severity } from "./alarm.mjs";
import { colors, styles } from "./ui";

const time = (value) => (value ? new Date(value).toLocaleString("fr-FR") : "—");

function AlarmCard({ alarm, api, onDone }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Afficher l'alerte compte comme « vue » : le serveur le consigne dans le journal d'audit.
  useEffect(() => { if (!alarm.seen_at) api.seen(alarm.id).catch(() => {}); }, [alarm.id]);

  async function acknowledge() {
    setBusy(true); setError("");
    try { await api.ack(alarm.id, note.trim()); setNote(""); onDone(); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  return <View style={[styles.card, { borderColor: colors.alarm, borderWidth: 2 }]}>
    <Text style={[styles.title, { color: colors.alarm }]}>ALARME · niveau {alarm.level}</Text>
    <Text style={styles.text}>{alarm.message}</Text>
    <Text style={styles.label}>Envoyée {time(alarm.sent)} · {alarm.pushes} envoi(s) · {alarm.rang_at ? "réception confirmée" : "réception non confirmée"}</Text>
    <TextInput style={styles.input} value={note} onChangeText={setNote} placeholder="Note (ce que vous allez faire)" multiline maxLength={1000} />
    {error ? <Text style={styles.error}>{error}</Text> : null}
    <Pressable style={[styles.button, styles.danger]} onPress={acknowledge} disabled={busy}>
      <Text style={styles.buttonText}>J'AI VU L'ALERTE : ACQUITTER</Text>
    </Pressable>
    <Text style={styles.label}>Acquitter arrête la sonnerie et les relances pour toute l'équipe. L'incident se termine tout seul au retour à la normale.</Text>
  </View>;
}

function Reception({ rows }) {
  return <View style={styles.card}>
    <Text style={styles.title}>Qui a reçu l'alerte ?</Text>
    {rows.map((row) => {
      const { tick, text, color, missing } = describeReception(row);
      return <View key={row.alert} style={{ flexDirection: "row", gap: 10, paddingVertical: 4 }}>
        <Text style={{ color, fontWeight: "700", fontSize: 17, minWidth: 26 }}>{tick}</Text>
        <View style={{ flex: 1 }}>
          <Text style={styles.text}>{row.name || row.recipient} · niveau {row.level}</Text>
          <Text style={missing ? styles.error : styles.label}>{text}{missing ? "" : ` · ${time(row.at)}`}{row.state === "sent" ? " : téléphone éteint ou sans réseau ?" : ""}</Text>
          {missing && row.phone ? <Pressable accessibilityRole="link" onPress={() => Linking.openURL("tel:" + row.phone.replace(/[^+\d]/g, ""))}>
            <Text style={[styles.text, { color: colors.ok, fontWeight: "700", paddingVertical: 6 }]}>Appeler {row.phone}</Text>
          </Pressable> : null}
        </View>
      </View>;
    })}
  </View>;
}

export default function StatusTab({ state, error, api, reload }) {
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
        <Text style={styles.text}>Incident #{state.incident.id} · depuis {describeDuration(state.incident.minutes)}{state.incident.peak == null ? "" : ` · maximum ${state.incident.peak} °C`}</Text>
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
    {state.alarms.map((alarm) => <AlarmCard key={alarm.id} alarm={alarm} api={api} onDone={reload} />)}
    {state.reception?.length > 0 && <Reception rows={state.reception} />}
  </ScrollView>;
}
