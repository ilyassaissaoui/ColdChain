import { useEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { colors, styles } from "./ui";

export default function ChatTab({ api, username }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const last = useRef(0);
  const scroller = useRef(null);

  useEffect(() => {
    let stopped = false;
    async function load() {
      try {
        const data = await api.chat(last.current);
        if (stopped || !data.messages.length) return;
        last.current = data.messages[data.messages.length - 1].id;
        setMessages((old) => [...old, ...data.messages].slice(-200));
      } catch { /* le prochain passage réessaie */ }
    }
    load();
    const timer = setInterval(load, 4000);
    return () => { stopped = true; clearInterval(timer); };
  }, [api]);

  async function send() {
    const value = text.trim();
    if (!value) return;
    try { await api.send(value); setText(""); setError(""); } catch (e) { setError(e.message); }
  }

  return <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
    <ScrollView ref={scroller} contentContainerStyle={styles.pad} onContentSizeChange={() => scroller.current?.scrollToEnd({ animated: true })}>
      {messages.length === 0 && <Text style={styles.label}>Aucun message. Écrivez à toute l'équipe.</Text>}
      {messages.map((m) => {
        const mine = m.author === username;
        return <View key={m.id} style={[styles.card, { alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "85%", backgroundColor: mine ? "#dcefe9" : "#fff" }]}>
          <Text style={styles.label}>{m.author}{m.level ? ` (opérateur ${m.level})` : ""} · {new Date(m.at).toLocaleTimeString("fr-FR")}</Text>
          <Text style={styles.text}>{m.text}</Text>
        </View>;
      })}
    </ScrollView>
    {error ? <Text style={[styles.error, { paddingHorizontal: 16 }]}>{error}</Text> : null}
    <View style={{ flexDirection: "row", gap: 8, padding: 10, backgroundColor: "#fff", borderTopWidth: 1, borderColor: colors.line }}>
      <TextInput style={[styles.input, { flex: 1 }]} value={text} onChangeText={setText} placeholder="Message à l'équipe" maxLength={1000} />
      <Pressable style={[styles.button, { paddingHorizontal: 18 }]} onPress={send}><Text style={styles.buttonText}>Envoyer</Text></Pressable>
    </View>
  </KeyboardAvoidingView>;
}
