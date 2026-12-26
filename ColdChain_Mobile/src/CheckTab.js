import { useCallback, useEffect, useState } from "react";
import { Linking, Pressable, ScrollView, Text, View } from "react-native";
import { phoneReport } from "./push";
import { Ringer } from "./ringer";
import { styles } from "./ui";

const Row = ({ ok, children }) => <Text style={ok === false ? styles.error : styles.text}>{ok === null ? "•" : ok ? "✔" : "✘"} {children}</Text>;

export default function CheckTab({ api, registration, testedAt, onTestSound }) {
  const [report, setReport] = useState(null);
  const [result, setResult] = useState("");
  const [native, setNative] = useState(null);
  const refresh = useCallback(() => { setNative(Ringer?.status() ?? null); return phoneReport().then(setReport).catch(() => {}); }, []);
  // Relu en continu : les réglages se changent dans un autre écran d'Android.
  useEffect(() => { refresh(); const timer = setInterval(refresh, 3000); return () => clearInterval(timer); }, [refresh]);
  const tested = native?.tested ? new Date(native.tested).toLocaleString("fr-FR") : testedAt;

  async function sendTest() {
    setResult("Envoi…");
    try {
      const data = await api.testAlarm();
      setResult(data.results.every((r) => r.status === "accepté")
        ? "Alarme d'essai envoyée. Elle doit sonner dans quelques secondes, écran verrouillé."
        : "Le service de notification a refusé : " + data.results.map((r) => r.error).join(", "));
    } catch (e) { setResult(e.message); }
  }

  if (report?.expoGo) return <ScrollView contentContainerStyle={styles.pad}>
    <View style={styles.card}>
      <Text style={styles.title}>Mode Expo Go</Text>
      <Text style={styles.text}>Dans Expo Go, la sonnerie retentit en boucle tant que l'application est ouverte et qu'une alerte n'est pas acquittée. Les notifications écran verrouillé demandent l'application construite (voir GUIDE).</Text>
      <Text style={styles.label}>Gardez l'écran allumé et le volume levé (sur iPhone, le commutateur silencieux n'empêche pas la sonnerie de l'application).</Text>
    </View>
    <Pressable style={styles.button} onPress={onTestSound}><Text style={styles.buttonText}>Tester la sonnerie</Text></Pressable>
  </ScrollView>;

  return <ScrollView contentContainerStyle={styles.pad}>
    <View style={styles.card}>
      <Text style={styles.title}>Cette alarme va-t-elle me réveiller ?</Text>
      <Text style={styles.label}>Aucune application ne peut le garantir : tout dépend des réglages de VOTRE téléphone. Faites l'essai ci-dessous avant d'en avoir besoin.</Text>
      <Row ok={registration.ok}>{registration.ok ? "Téléphone enregistré sur le serveur" : "Téléphone non enregistré : " + registration.error}</Row>
      {report && <>
        <Row ok={report.permission}>Notifications autorisées</Row>
        {!native && <Row ok={report.channelExists && report.importanceMax}>Canal « Alarme » en importance maximale</Row>}
        {!native && report.bypassDnd !== null && <Row ok={report.bypassDnd}>Peut passer outre « Ne pas déranger » (à autoriser dans les réglages du canal)</Row>}
      </>}
      {native && <>
        <Row ok={native.fullScreen}>L'alarme allume l'écran verrouillé</Row>
        <Row ok={native.battery}>Pas de mise en veille par l'économie de batterie</Row>
      </>}
      <Row ok={tested ? true : null}>{tested ? `Dernière alarme d'essai : ${tested}` : "Alarme d'essai pas encore reçue"}</Row>
    </View>
    {native && !native.fullScreen && <Pressable style={styles.button} onPress={() => Ringer.openFullScreenSettings()}><Text style={styles.buttonText}>Autoriser l'alarme sur l'écran verrouillé</Text></Pressable>}
    {native && !native.battery && <Pressable style={styles.button} onPress={() => Ringer.openBatterySettings()}><Text style={styles.buttonText}>Autoriser le réveil malgré l'économie de batterie</Text></Pressable>}
    {native && <Pressable style={styles.button} onPress={() => Ringer.test()}><Text style={styles.buttonText}>Écouter la sonnerie maintenant</Text></Pressable>}
    <Pressable style={styles.button} onPress={sendTest}><Text style={styles.buttonText}>Envoyer une alarme d'essai à mon téléphone</Text></Pressable>
    {result ? <Text style={styles.text}>{result}</Text> : null}
    <Pressable style={styles.button} onPress={() => Linking.openSettings().then(refresh)}><Text style={styles.buttonText}>Ouvrir les réglages du téléphone</Text></Pressable>
    <View style={styles.card}>
      <Text style={styles.title}>À régler sur le téléphone</Text>
      <Text style={styles.text}>1. Batterie : « Sans restriction ». Sur Xiaomi, Huawei, Oppo ou Vivo, activer aussi le « Démarrage automatique ».</Text>
      <Text style={styles.text}>2. « Ne pas déranger » : laisser les alarmes autorisées (réglage normal d'Android).</Text>
      <Text style={styles.text}>3. Ne pas utiliser « Forcer l'arrêt » : Android bloque alors toute alerte jusqu'à la prochaine ouverture.</Text>
      <Text style={styles.text}>4. Téléphone complètement éteint ou sans réseau : il ne peut pas sonner. L'alerte arrive à son retour si elle est toujours en cours, et l'équipe voit qu'elle n'a pas été reçue.</Text>
      <Text style={styles.label}>Si personne n'acquitte, le serveur relance toutes les 20 minutes, puis prévient aussi le supérieur après 4 rappels et l'administrateur après 8.</Text>
    </View>
  </ScrollView>;
}
