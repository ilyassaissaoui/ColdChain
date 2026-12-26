// Test de contrat : le client de l'application face à un VRAI serveur Django.
// Lancer le serveur en mode démonstration, puis :
//   COLDCHAIN_URL=http://127.0.0.1:8000 COLDCHAIN_USER=operateur1 COLDCHAIN_PASSWORD=... COLDCHAIN_SENSOR_KEY=tp-local npm test
import assert from "node:assert/strict";
import test from "node:test";
import { createApi } from "../src/api.mjs";

const { COLDCHAIN_URL: url, COLDCHAIN_USER: user, COLDCHAIN_PASSWORD: password, COLDCHAIN_SENSOR_KEY: key } = process.env;
const skip = !url || !user || !password ? "variables COLDCHAIN_* absentes" : false;
const PUSH = "ExponentPushToken[contracttestcontracttest]";

test("parcours complet de l'application", { skip }, async () => {
  await assert.rejects(createApi({ baseUrl: url }).login(user, "mauvais"), (e) => e.status === 400);

  const { token, level } = await createApi({ baseUrl: url }).login(user, password);
  assert.equal(typeof token, "string");
  assert.ok(level >= 1);
  const api = createApi({ baseUrl: url, token });
  await assert.rejects(createApi({ baseUrl: url, token: "faux" }).state(), (e) => e.status === 401);

  await api.registerDevice(PUSH, "android", "Téléphone de test");
  await assert.rejects(api.registerDevice("invalide", "android", ""), (e) => e.status === 400);

  // un capteur (clé requise) envoie une mesure hors seuil : l'incident s'ouvre
  const post = await fetch(url + "/post/", { method: "POST", headers: { "Content-Type": "application/json", "X-Sensor-Key": key },
    body: JSON.stringify({ temperature: 12, humidity: 50 }) });
  assert.equal(post.status, 201);

  const state = await api.state();
  assert.equal(state.latest.temperature, 12);
  assert.ok(state.incident.id);
  assert.equal(state.alarms.length, 1);
  const alarm = state.alarms[0];
  assert.equal(alarm.level, 1);
  assert.equal(alarm.acked_at, null);

  assert.ok((await api.ring(alarm.id)).rang_at);
  assert.ok((await api.seen(alarm.id)).seen_at);
  const done = await api.ack(alarm.id, "Je m'en occupe");
  assert.ok(done.acked_at);
  assert.equal(done.ack_note, "Je m'en occupe");
  assert.equal((await api.state()).alarms.length, 0);

  const sent = await api.send("Message de test du contrat");
  assert.equal(sent.author, user);
  const [current] = await api.conversations();
  assert.deepEqual([current.incident, current.open, current.last.text], [state.incident.id, true, "Message de test du contrat"]);
  assert.equal(state.reception[0].recipient, user);
  assert.ok(alarm.receipt && alarm.round);
  assert.ok((await api.chat(0, state.incident.id)).messages.length);
  const history = await api.chat(0);
  assert.ok(history.messages.some((m) => m.text === "Message de test du contrat"));
  assert.deepEqual((await api.chat(sent.id)).messages, []);

  await api.unregisterDevice(PUSH);
  await assert.rejects(api.testAlarm(), (e) => e.status === 409);   // plus aucun téléphone enregistré
});
