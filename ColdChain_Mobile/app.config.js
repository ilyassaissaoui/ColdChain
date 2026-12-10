// Ajoute google-services.json (Firebase) seulement s'il est présent, pour que « expo start » fonctionne sans lui.
const fs = require("fs");

module.exports = ({ config }) => ({
  ...config,
  android: {
    ...config.android,
    ...(fs.existsSync("./google-services.json") ? { googleServicesFile: "./google-services.json" } : {}),
  },
});
