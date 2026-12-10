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
// PC local :        "http://192.168.X.X:8000/post/"   (IPv4 du PC, voir ipconfig)
// PythonAnywhere :  "https://VOTRE_NOM.pythonanywhere.com/post/"  (+ USE_HTTPS 1 ci-dessous)
const char* serverUrl = "http://192.168.1.20:8000/post/";
const char* sensorKey = "tp-local";   // doit être identique à COLD_SENSOR_KEY côté Django

#define USE_HTTPS 0   // 1 pour une URL https:// (PythonAnywhere)

// Cadence normale du cahier des charges : une mesure toutes les 20 minutes.
// Pour un essai rapide au banc, remplacer temporairement par 30UL * 1000UL.
const unsigned long interval = 20UL * 60UL * 1000UL;
const unsigned long retryDelay = 30UL * 1000UL;   // nouvel essai rapide si l'envoi échoue
// ----------------------------------

#if USE_HTTPS
  #include <WiFiClientSecure.h>
#endif

DHT sensor(D1, DHT11);
unsigned long lastAttempt = 0;
unsigned long nextDelay = 0;   // 0 : première mesure immédiate après la connexion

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
  lastAttempt = millis();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED || millis() - lastAttempt < nextDelay) {
    delay(100);
    return;
  }
  lastAttempt = millis();

  float temperature = sensor.readTemperature();
  float humidity = sensor.readHumidity();
  if (isnan(temperature) || isnan(humidity)) {
    Serial.println("Lecture DHT11 impossible : vérifier le câblage (DATA sur D1/GPIO5)");
    nextDelay = 5000;
    return;
  }

  String payload = "{\"temperature\":" + String(temperature, 1) + ",\"humidity\":" + String(humidity, 1) + "}";
  Serial.println(payload);

#if USE_HTTPS
  BearSSL::WiFiClientSecure client;
  client.setInsecure();   // TP : chiffre le trafic sans valider le certificat (à durcir en production)
#else
  WiFiClient client;
#endif
  HTTPClient http;
  int code = -1;
  if (http.begin(client, serverUrl)) {
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Sensor-Key", sensorKey);
    code = http.POST(payload);
    Serial.printf("HTTP %d\n", code);   // 201 attendu ; 403 = mauvaise clé ; négatif = serveur injoignable
    if (code > 0) Serial.println(http.getString());
    http.end();
  }
  nextDelay = (code == 201) ? interval : retryDelay;
}
