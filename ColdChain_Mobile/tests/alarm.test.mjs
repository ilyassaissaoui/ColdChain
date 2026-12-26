import assert from "node:assert/strict";
import test from "node:test";
import { alertIdFrom, describeDuration, describeReception, hasActiveAlarm, isStale, severity } from "../src/alarm.mjs";

test("alertIdFrom lit l'identifiant quelle que soit la forme de la charge utile", () => {
  const data = { kind: "alarm", alert_id: 7, incident_id: 3 };
  assert.equal(alertIdFrom({ request: { content: { data } } }), 7);                        // notification reçue
  assert.equal(alertIdFrom({ notification: { request: { content: { data } } } }), 7);      // réponse (tap)
  assert.equal(alertIdFrom({ data: { dataString: JSON.stringify(data) } }), 7);            // tâche de fond
  assert.equal(alertIdFrom({ data: { dataString: JSON.stringify({ body: JSON.stringify(data) }) } }), 7); // enveloppe FCM d'Expo
  assert.equal(alertIdFrom({ data }), 7);
});

test("alertIdFrom ignore tout ce qui n'est pas une alarme", () => {
  assert.equal(alertIdFrom(null), null);
  assert.equal(alertIdFrom({ data: { kind: "chat", message_id: 1 } }), null);
  assert.equal(alertIdFrom({ data: { kind: "test" } }), null);
  assert.equal(alertIdFrom({ data: { dataString: "pas du json" } }), null);
  assert.equal(alertIdFrom({ data: { kind: "alarm", alert_id: "7; DROP" } }), null);
});

test("severity : normal, incident, produits détruits", () => {
  assert.equal(severity({ incident: null, alarms: [] }), "ok");
  assert.equal(severity({ incident: { destroyed: false }, alarms: [] }), "alarm");
  assert.equal(severity({ incident: { destroyed: true }, alarms: [{}] }), "destroyed");
  assert.equal(severity(null), "ok");
});

test("alarme active seulement s'il reste une alerte non acquittée", () => {
  assert.equal(hasActiveAlarm({ alarms: [{ id: 1 }] }), true);
  assert.equal(hasActiveAlarm({ alarms: [] }), false);
  assert.equal(hasActiveAlarm(undefined), false);
});

test("donnée ancienne au-delà de 60 min, durées lisibles", () => {
  assert.equal(isStale({ age_minutes: 20 }), false);
  assert.equal(isStale({ age_minutes: 61 }), true);
  assert.equal(isStale(null), true);
  assert.equal(describeDuration(59), "59 min");
  assert.equal(describeDuration(601), "10 h 01");
});

test("coches de réception : seules les personnes non atteintes sont signalées", () => {
  const missing = ["acked", "seen", "received", "sent", "sending", "failed", "none"].filter((state) => describeReception({ state }).missing);
  assert.deepEqual(missing, ["sent", "sending", "failed", "none"]);
  assert.equal(describeReception({ state: "sent" }).tick, "✓");
  assert.equal(describeReception({ state: "received" }).tick, "✓✓");
});
