// Cold Chain EHEIM — NodeMCU ESP8266 + DHT11 -> POST HTTP vers Django
// Bibliothèques : "DHT sensor library" + "Adafruit Unified Sensor" (le support de carte esp8266 fournit le reste).
// Câblage : DHT11 VCC -> 3V3 ; DATA -> D1 (GPIO5) ; GND -> GND.
//
// NE PAS partager ce fichier une fois le Wi-Fi renseigné.

#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <DHT.h>

// ---------- À RENSEIGNER ----------
const char* ssid      = "NOM_DU_WIFI_2_4GHZ";
const char* password  = "MOT_DE_PASSE_WIFI";
// Site en ligne :   "https://tabibi.pythonanywhere.com/api/measurements/"   avec USE_HTTPS 1
// PC local :        "http://192.168.X.X:8000/api/measurements/"   (IPv4 du PC, voir ipconfig)   avec USE_HTTPS 0 et la clé "tp-local"
const char* serverUrl = "https://tabibi.pythonanywhere.com/api/measurements/";
const char* sensorKey = "CLE_DU_CAPTEUR";   // PythonAnywhere → Files → ColdChain/.env → COLD_SENSOR_KEY

const char* deviceId  = "FRIGO-LAB-01";   // nom du boîtier affiché par le serveur
#define FIRMWARE_VERSION "1.2.1"

#define USE_HTTPS 1   // 1 pour une adresse https:// (site en ligne), 0 pour http:// (PC)

// Mesure régulière du cahier des charges : un envoi toutes les 20 minutes.
const unsigned long interval = 20UL * 60UL * 1000UL;
// Entre deux envois, le boîtier relit le capteur toutes les 10 secondes. Si l'état change (début d'un problème,
// problème différent, retour à la normale), il envoie tout de suite : l'alerte part en 20 secondes environ.
const unsigned long readEvery = 10UL * 1000UL;
const int maxReadings = 3;                         // lectures du DHT11 avant de le déclarer défaillant
// ----------------------------------

#if USE_HTTPS
  #include <WiFiClientSecure.h>
#endif

DHT sensor(D1, DHT11);
unsigned long lastRead = 0;
unsigned long lastRegular = 0;
int previousState = -1;   // état à la lecture précédente
int sentState = -1;       // dernier état reçu par le serveur ; -1 : rien n'a encore été envoyé

// Seuils : ceux du serveur, joints à chacune de ses réponses. Ces valeurs ne servent qu'avant la première.
float tempMin = 2, tempMax = 8, humMin = 30, humMax = 80;

void setup() {
  Serial.begin(115200);
  sensor.begin();
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(ssid, password);
  Serial.print("Connexion Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.print("\nConnecté, IP ESP8266 : ");
  Serial.println(WiFi.localIP());
  delay(2000);   // le DHT11 a besoin de ~1 s après la mise sous tension
}

// Lit un nombre dans la réponse JSON du serveur ; garde l'ancienne valeur s'il n'y est pas.
void readLimit(const String& body, const char* name, float& value) {
  int at = body.indexOf(String("\"") + name + "\":");
  if (at >= 0) value = body.substring(at + strlen(name) + 3).toFloat();
}

// Envoie le message une fois. 201 attendu ; 403 = mauvaise clé ; négatif = serveur injoignable.
int post(const String& payload) {
#if USE_HTTPS
  BearSSL::WiFiClientSecure client;
  client.setInsecure();   // TP : chiffre le trafic sans valider le certificat (à durcir en production)
#else
  WiFiClient client;
#endif
  HTTPClient http;
  int code = -1;
  http.setTimeout(20000);   // le site en ligne peut mettre plusieurs secondes à répondre s'il était au repos
  if (http.begin(client, serverUrl)) {
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Key", sensorKey);
    code = http.POST(payload);
    Serial.printf("HTTP %d\n", code);
    if (code > 0) {
      String body = http.getString();
      Serial.println(body);
      if (code == 201) {
        readLimit(body, "temp_min", tempMin);
        readLimit(body, "temp_max", tempMax);
        readLimit(body, "hum_min", humMin);
        readLimit(body, "hum_max", humMax);
      }
    }
    http.end();
  }
  return code;
}

// 0 : normal. Sinon un chiffre par problème : froid 1, chaud 2, sec 4, humide 8, capteur 16.
int stateOf(float temperature, float humidity, bool sensorOk) {
  if (!sensorOk) return 16;
  return (temperature < tempMin ? 1 : 0) + (temperature > tempMax ? 2 : 0)
       + (humidity < humMin ? 4 : 0) + (humidity > humMax ? 8 : 0);
}

void loop() {
  if (previousState != -1 && millis() - lastRead < readEvery) {
    delay(100);
    return;
  }
  lastRead = millis();

  float temperature = NAN, humidity = NAN;
  for (int i = 0; i < maxReadings && (isnan(temperature) || isnan(humidity)); i++) {
    if (i > 0) delay(2000);   // le DHT11 ne se relit pas plus vite
    temperature = sensor.readTemperature();
    humidity = sensor.readHumidity();
  }
  bool sensorOk = !isnan(temperature) && !isnan(humidity);
  int state = stateOf(temperature, humidity, sensorOk);
  bool confirmed = state == previousState;   // deux lectures identiques : une valeur isolée ne déclenche rien
  previousState = state;
  bool regular = sentState == -1 || millis() - lastRegular >= interval;
  bool changed = confirmed && state != sentState;
  if (!regular && !changed) return;

  if (!sensorOk) Serial.println("Lecture DHT11 impossible, signalée au serveur : vérifier le câblage (DATA sur D1/GPIO5)");

  String payload = String("{\"device_id\":\"") + deviceId + "\""
    + ",\"temperature\":" + (sensorOk ? String(temperature, 1) : String("null"))
    + ",\"humidity\":" + (sensorOk ? String(humidity, 1) : String("null"))
    + ",\"sensor_ok\":" + (sensorOk ? "true" : "false")
    + ",\"firmware\":\"" FIRMWARE_VERSION "\"}";
  Serial.println(payload);

  // Wi-Fi coupé (il se reconnecte seul) ou serveur injoignable : nouvel essai à la lecture suivante, dans 10 secondes.
  if (WiFi.status() == WL_CONNECTED && post(payload) == 201) {
    sentState = state;
    if (regular) lastRegular = millis();
  }
}
