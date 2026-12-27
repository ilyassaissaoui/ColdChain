import Constants from "expo-constants";
import { StyleSheet } from "react-native";

export const colors = { ok: "#17695b", alarm: "#c0392b", destroyed: "#7b0000", ink: "#12332d", soft: "#eef3f1", line: "#c5d3cf" };

export const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.soft, paddingTop: Constants.statusBarHeight || 24 },
  pad: { padding: 16, gap: 12 },
  card: { backgroundColor: "#fff", borderRadius: 12, padding: 14, borderWidth: 1, borderColor: colors.line, gap: 6 },
  title: { fontSize: 20, fontWeight: "700", color: colors.ink },
  label: { fontSize: 13, color: "#55706a" },
  big: { fontSize: 34, fontWeight: "700", color: colors.ink },
  text: { fontSize: 15, color: colors.ink },
  input: { borderWidth: 1, borderColor: colors.line, borderRadius: 8, padding: 10, fontSize: 16, backgroundColor: "#fff" },
  button: { backgroundColor: colors.ok, borderRadius: 10, padding: 14, alignItems: "center" },
  danger: { backgroundColor: colors.alarm },
  buttonText: { color: "#fff", fontSize: 16, fontWeight: "700" },
  error: { color: colors.alarm, fontSize: 14 },
  tabs: { flexDirection: "row", backgroundColor: "#fff", borderTopWidth: 1, borderColor: colors.line },
  tab: { flex: 1, paddingVertical: 14, paddingHorizontal: 4, alignItems: "center" },
});
