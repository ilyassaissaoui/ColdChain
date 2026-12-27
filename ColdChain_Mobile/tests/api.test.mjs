import assert from "node:assert/strict";
import test from "node:test";
import { createApi } from "../src/api.mjs";

// Faux serveur : accepte le jeton « bon-N » le plus récent.
function server({ refresh = () => 200 } = {}) {
  const calls = [];
  let good = 1;
  const reply = (status, data) => ({ ok: status < 400, status, json: async () => data });
  const fetchImpl = async (url, { headers }) => {
    calls.push(url.replace("http://s", ""));
    if (url.endsWith("/refresh/")) {
      await new Promise((resolve) => setTimeout(resolve, 5));
      const status = refresh();
      return status === 200 ? reply(200, { access: `bon-${++good}`, refresh: `r-${good}` }) : reply(status, { detail: "refusé" });
    }
    return headers.Authorization === `Bearer bon-${good}` ? reply(200, { url }) : reply(401, { detail: "expiré" });
  };
  return { calls, fetchImpl };
}
const client = (fake, extra) => createApi({ baseUrl: "http://s/", tokens: { access: "vieux", refresh: "r-1" }, fetchImpl: fake.fetchImpl, ...extra });

test("plusieurs refus au même moment : un seul renouvellement, jetons enregistrés", async () => {
  const fake = server(), saved = [];
  const api = client(fake, { onTokens: (tokens) => saved.push(tokens) });
  await Promise.all([api.state(), api.conversations(), api.profile()]);
  assert.equal(fake.calls.filter((url) => url.endsWith("/refresh/")).length, 1);
  assert.deepEqual(saved, [{ access: "bon-2", refresh: "r-2" }]);
});

test("renouvellement refusé : erreur 401, l'application demande de se reconnecter", async () => {
  await assert.rejects(client(server({ refresh: () => 401 })).state(), (e) => e.status === 401);
});

test("réseau coupé pendant le renouvellement : la session n'est pas perdue", async () => {
  const fake = server({ refresh: () => { throw new Error("Network request failed"); } });
  const api = client(fake);
  await assert.rejects(api.state(), (e) => e.status === undefined && /Network/.test(e.message));
  await assert.rejects(api.state(), (e) => e.status === undefined);   // et il réessaie au passage suivant
  assert.equal(fake.calls.filter((url) => url.endsWith("/refresh/")).length, 2);
});

test("erreurs de formulaire lisibles", async () => {
  const fetchImpl = async () => ({ ok: false, status: 400, json: async () => ({ phone: ["Numéro invalide."], current_password: ["Mot de passe actuel incorrect."] }) });
  await assert.rejects(createApi({ baseUrl: "http://s", fetchImpl }).login("a", "b"), { message: "Téléphone : Numéro invalide. Mot de passe actuel incorrect." });
});
