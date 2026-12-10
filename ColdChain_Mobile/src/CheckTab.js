import { useCallback, useEffect, useState } from "react";
import { Linking, Pressable, ScrollView, Text, View } from "react-native";
import { phoneReport } from "./push";
import { styles } from "./ui";

const Row = ({ ok, children }) => <Text style={ok === false ? styles.error : styles.text}>{ok === null ? "•" : ok ? "✔" : "✘"} {children}</Text>;

export default function CheckTab({ api, registration, testedAt, onTestSound }) {
  const [report, setReport] = useState(null);
  const [result, setResult] = useState("");
  const refresh = useCallback(() => phoneReport().then(setReport).catch(() => {}), []);
  useEffect(() => { refresh(); }, [refresh]);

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
        <Row ok={report.channelExists && report.importanceMax}>Canal « Alarme » en importance maximale</Row>
        {report.bypassDnd !== null && <Row ok={report.bypassDnd}>Peut passer outre « Ne pas déranger » (à autoriser dans les réglages du canal)</Row>}
      </>}
      <Row ok={testedAt ? true : null}>{testedAt ? `Alarme d'essai reçue à ${testedAt}` : "Alarme d'essai pas encore reçue"}</Row>
    </View>
    <Pressable style={styles.button} onPress={sendTest}><Text style={styles.buttonText}>Envoyer une alarme d'essai à mon téléphone</Text></Pressable>
    {result ? <Text style={styles.text}>{result}</Text> : null}
    <Pressable style={styles.button} onPress={() => Linking.openSettings().then(refresh)}><Text style={styles.buttonText}>Ouvrir les réglages du téléphone</Text></Pressable>
    <View style={styles.card}>
      <Text style={styles.title}>À régler sur le téléphone</Text>
      <Text style={styles.text}>1. Réglages de l'application → Notifications → « Alarme Cold Chain » : activer « Ignorer Ne pas déranger ».</Text>
      <Text style={styles.text}>2. Réglages de l'application → Batterie : « Sans restriction » (sinon certains téléphones endorment l'application).</Text>
      <Text style={styles.text}>3. Volume de l'alarme (et non de la sonnerie) à un niveau audible. Un téléphone éteint, en mode avion ou sans réseau ne peut rien recevoir.</Text>
      <Text style={styles.label}>Si personne n'acquitte, le serveur relance toutes les 2 minutes, puis prévient l'opérateur 2 après 1 h et l'opérateur 3 après 2 h.</Text>
    </View>
  </ScrollView>;
}
