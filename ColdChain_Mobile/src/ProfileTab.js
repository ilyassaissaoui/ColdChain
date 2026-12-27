import { useEffect, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { styles } from "./ui";

const Field = ({ label, ...props }) => <View>
  <Text style={styles.label}>{label}</Text>
  <TextInput style={styles.input} autoCorrect={false} accessibilityLabel={label} {...props} />
</View>;

// Le rôle et l'identifiant restent à l'administrateur. L'adresse de connexion se change sur le site.
export default function ProfileTab({ api, ringing, onLogout }) {
  const [profile, setProfile] = useState(null);
  const [passwords, setPasswords] = useState({ current: "", next: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api.profile().then(setProfile).catch((e) => setError(e.message)); }, [api]);

  async function run(action, done) {
    setMessage(""); setError("");
    try { await action(); setMessage(done); } catch (e) { setError(e.message); }
  }
  const save = () => run(async () => setProfile(await api.saveProfile({ phone: profile.phone })), "Profil enregistré.");
  const change = () => run(async () => {
    await api.changePassword(passwords.current, passwords.next);
    setPasswords({ current: "", next: "" });
  }, "Mot de passe modifié. Vos autres appareils doivent se reconnecter.");
  const edit = (name) => ({ value: profile[name], onChangeText: (value) => setProfile({ ...profile, [name]: value }) });

  return <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
    <ScrollView contentContainerStyle={styles.pad} keyboardShouldPersistTaps="handled">
      {error ? <Text style={styles.error}>{error}</Text> : null}
      {message ? <Text style={styles.text}>{message}</Text> : null}
      {profile && <>
        <View style={styles.card}>
          <Text style={styles.title}>{profile.role_label}</Text>
          <Text style={styles.label}>{profile.username} · {profile.email || "aucune adresse e-mail"}</Text>
          <Field label="Téléphone" keyboardType="phone-pad" {...edit("phone")} />
          <Pressable style={styles.button} onPress={save}><Text style={styles.buttonText}>Enregistrer</Text></Pressable>
        </View>
        <View style={styles.card}>
          <Text style={styles.title}>Mot de passe</Text>
          <Field label="Mot de passe actuel" secureTextEntry autoCapitalize="none" value={passwords.current} onChangeText={(current) => setPasswords({ ...passwords, current })} />
          <Field label="Nouveau mot de passe" secureTextEntry autoCapitalize="none" value={passwords.next} onChangeText={(next) => setPasswords({ ...passwords, next })} />
          <Pressable style={styles.button} onPress={change} disabled={!passwords.current || !passwords.next}><Text style={styles.buttonText}>Changer le mot de passe</Text></Pressable>
        </View>
      </>}
      {ringing
        ? <Text style={styles.label}>Déconnexion impossible pendant une alerte : elle s'arrête au retour à la normale.</Text>
        : <Pressable style={[styles.button, styles.danger]} onPress={onLogout}><Text style={styles.buttonText}>Se déconnecter</Text></Pressable>}
    </ScrollView>
  </KeyboardAvoidingView>;
}
