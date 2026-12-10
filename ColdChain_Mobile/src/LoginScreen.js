import { useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { createApi } from "./api.mjs";
import { styles } from "./ui";

export default function LoginScreen({ initialServer, onLoggedIn }) {
  const [server, setServer] = useState(initialServer || "https://");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit() {
    setBusy(true); setError("");
    try {
      const url = server.trim();
      if (!/^https?:\/\//.test(url)) throw new Error("L'adresse doit commencer par https:// (ou http:// sur le réseau local).");
      const result = await createApi({ baseUrl: url }).login(username.trim(), password);
      await onLoggedIn({ server: url.replace(/\/+$/, ""), token: result.token, username: result.username, level: result.level });
    } catch (e) {
      setError(e.message === "Network request failed" ? "Serveur injoignable : vérifier l'adresse et la connexion." : e.message);
    } finally { setBusy(false); }
  }

  return <ScrollView style={styles.screen} contentContainerStyle={styles.pad} keyboardShouldPersistTaps="handled">
    <Text style={styles.title}>Cold Chain · Alarme</Text>
    <Text style={styles.label}>Adresse du serveur</Text>
    <TextInput style={styles.input} value={server} onChangeText={setServer} autoCapitalize="none" autoCorrect={false} keyboardType="url" />
    <Text style={styles.label}>Compte opérateur</Text>
    <TextInput style={styles.input} value={username} onChangeText={setUsername} autoCapitalize="none" autoCorrect={false} placeholder="operateur1" />
    <Text style={styles.label}>Mot de passe</Text>
    <TextInput style={styles.input} value={password} onChangeText={setPassword} secureTextEntry />
    {error ? <Text style={styles.error}>{error}</Text> : null}
    <Pressable style={styles.button} onPress={submit} disabled={busy || !username || !password}>
      {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.buttonText}>Se connecter</Text>}
    </Pressable>
  </ScrollView>;
}
