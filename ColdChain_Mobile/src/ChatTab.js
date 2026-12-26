import { useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { colors, styles } from "./ui";

const when = (value) => new Date(value).toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

// Répète `load` tant que l'écran est affiché ; les erreurs réseau sont réessayées au passage suivant.
function usePolling(load, seconds) {
  useEffect(() => {
    let stopped = false;
    const run = () => load(() => stopped).catch(() => {});
    run();
    const timer = setInterval(run, seconds * 1000);
    return () => { stopped = true; clearInterval(timer); };
  }, [load, seconds]);
}

function Conversation({ api, username, incident, onBack }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);   // null = pas encore chargé ; on écrit seulement pendant l'incident
  const last = useRef(0);
  const loading = useRef(false);
  const scroller = useRef(null);

  const load = useCallback(async (stopped = () => false) => {
    if (loading.current) return;
    loading.current = true;
    try {
      const data = await api.chat(last.current, incident);
      if (stopped()) return;
      setOpen(data.open);
      if (!data.messages.length) return;
      last.current = data.messages[data.messages.length - 1].id;
      setMessages((old) => [...old, ...data.messages].slice(-200));
    } finally { loading.current = false; }
  }, [api, incident]);
  usePolling(load, 4);

  useEffect(() => {
    const back = BackHandler.addEventListener("hardwareBackPress", () => { onBack(); return true; });
    return () => back.remove();
  }, [onBack]);

  async function send() {
    const value = text.trim();
    if (!value) return;
    try { await api.send(value, incident); setText(""); setError(""); load().catch(() => {}); } catch (e) { setError(e.message); }
  }

  return <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
    <Pressable style={{ paddingHorizontal: 16, paddingVertical: 10 }} onPress={onBack} accessibilityRole="button">
      <Text style={[styles.text, { color: colors.ok, fontWeight: "700" }]}>‹ Conversations · incident #{incident}</Text>
    </Pressable>
    <ScrollView ref={scroller} contentContainerStyle={styles.pad} onContentSizeChange={() => scroller.current?.scrollToEnd({ animated: true })}>
      {open !== null && messages.length === 0 && <Text style={styles.label}>Aucun message. Écrivez à toute l'équipe.</Text>}
      {messages.map((m) => {
        const mine = m.author === username;
        return <View key={m.id} style={[styles.card, { alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "85%", backgroundColor: mine ? "#dcefe9" : "#fff" }]}>
          <Text style={styles.label}>{m.author}{m.level ? ` · niveau ${m.level}` : ""} · {when(m.at)}</Text>
          <Text style={styles.text}>{m.text}</Text>
        </View>;
      })}
    </ScrollView>
    {error ? <Text style={[styles.error, { paddingHorizontal: 16 }]}>{error}</Text> : null}
    {open === false && <Text style={[styles.label, { padding: 12 }]}>Conversation fermée : l'incident est terminé.</Text>}
    {open && <View style={{ flexDirection: "row", gap: 8, padding: 10, backgroundColor: "#fff", borderTopWidth: 1, borderColor: colors.line }}>
      <TextInput style={[styles.input, { flex: 1 }]} value={text} onChangeText={setText} placeholder="Message à l'équipe" maxLength={1000} />
      <Pressable style={[styles.button, { paddingHorizontal: 18 }]} onPress={send}><Text style={styles.buttonText}>Envoyer</Text></Pressable>
    </View>}
  </KeyboardAvoidingView>;
}

// Toutes les conversations : celle de l'incident en cours en premier, puis les précédentes en lecture seule.
export default function ChatTab({ api, username, incident, onSelect }) {
  const [list, setList] = useState(null);
  const load = useCallback(async (stopped) => { const data = await api.conversations(); if (!stopped()) setList(data); }, [api]);
  usePolling(load, 5);
  const back = useCallback(() => onSelect(null), [onSelect]);

  if (incident) return <Conversation key={incident} api={api} username={username} incident={incident} onBack={back} />;
  if (!list) return <View style={styles.pad}><Text style={styles.text}>Chargement…</Text></View>;
  return <ScrollView contentContainerStyle={styles.pad}>
    {!list.some((c) => c.open) && <Text style={styles.label}>Aucun incident en cours. Une conversation s'ouvre automatiquement à chaque incident.</Text>}
    {list.map((c) => <Pressable key={c.incident} accessibilityRole="button" onPress={() => onSelect(c.incident)}
      style={[styles.card, c.open && { borderColor: colors.alarm, borderWidth: 2 }]}>
      <Text style={[styles.text, { fontWeight: "700" }]}>Incident #{c.incident} · {c.kind}</Text>
      <Text style={styles.text} numberOfLines={2}>{c.last ? `${c.last.author} : ${c.last.text}` : "Aucun message pour l'instant."}</Text>
      <Text style={c.open ? styles.error : styles.label}>{c.open ? "En cours" : "Terminé"} · {when(c.last ? c.last.at : c.started)} · {c.count} message(s)</Text>
    </Pressable>)}
  </ScrollView>;
}
