import { useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { createApi } from "./api.mjs";
import { colors, styles } from "./ui";

export default function LoginScreen({ initialServer, onLoggedIn }) {
  const [server, setServer] = useState(initialServer || "https://");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  // `action` reçoit le client et l'adresse du serveur ; les erreurs de réseau sont expliquées ici.
  async function run(action) {
    setBusy(true); setError(""); setMessage("");
    try {
      const url = server.trim();
      if (!/^https?:\/\//.test(url)) throw new Error("L'adresse doit commencer par https:// (ou http:// sur le réseau local).");
      await action(createApi({ baseUrl: url }), url.replace(/\/+$/, ""));
    } catch (e) {
      const unreachable = /network request failed|fetch failed/i.test(e.message);
      if (unreachable && /\/\/(127\.|localhost)/i.test(server)) setError("127.0.0.1 désigne le téléphone lui-même : saisir l'adresse du PC sur le Wi-Fi, par exemple http://192.168.1.20:8000 (commande ipconfig).");
      else setError(unreachable ? "Serveur injoignable : vérifier l'adresse (http:// sur le réseau local) et le Wi-Fi." : e.message);
    } finally { setBusy(false); }
  }
  const signIn = () => run(async (api, address) => {
    const { access, refresh, username, role } = await api.login(email.trim(), password);
    await onLoggedIn({ server: address, username, role, tokens: { access, refresh } });
  });
  const forgot = () => run(async (api) => setMessage((await api.forgotPassword(email.trim())).detail));

  return <ScrollView style={styles.screen} contentContainerStyle={styles.pad} keyboardShouldPersistTaps="handled">
    <Text style={styles.title}>Cold Chain · Alarme</Text>
    <Text style={styles.label}>Adresse du serveur</Text>
    <TextInput style={styles.input} value={server} onChangeText={setServer} autoCapitalize="none" autoCorrect={false} keyboardType="url" />
    <Text style={styles.label}>E-mail (ou identifiant)</Text>
    <TextInput style={styles.input} value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false} keyboardType="email-address" autoComplete="email" placeholder="prenom.nom@exemple.com" />
    <Text style={styles.label}>Mot de passe</Text>
    <TextInput style={styles.input} value={password} onChangeText={setPassword} secureTextEntry />
    {error ? <Text style={styles.error}>{error}</Text> : null}
    <Pressable style={styles.button} onPress={signIn} disabled={busy || !email || !password}>
      {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.buttonText}>Se connecter</Text>}
    </Pressable>
    {message ? <Text style={styles.text}>{message}</Text> : null}
    <Pressable accessibilityRole="button" onPress={forgot} disabled={busy || !email.includes("@")} style={{ paddingVertical: 8 }}>
      <Text style={[styles.text, { color: colors.ok }]}>Mot de passe oublié ?</Text>
      <Text style={styles.label}>Saisir l'e-mail ci-dessus, puis appuyer ici pour recevoir un lien.</Text>
    </Pressable>
  </ScrollView>;
}
