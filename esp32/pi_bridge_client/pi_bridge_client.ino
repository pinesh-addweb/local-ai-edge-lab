// ESP32 (S3/C3/classic) -> Raspberry Pi bridge -> local LLM
// Type a question in Serial Monitor (115200), get the Pi's LLM answer back.
// Libraries: WiFi, HTTPClient (built in), ArduinoJson (v7)
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

const char* WIFI_SSID = "YOUR_WIFI";
const char* WIFI_PASS = "YOUR_PASS";
const char* PI_URL    = "http://192.168.1.50:8080/ask";  // Pi IP (the server needs BIND=0.0.0.0 in .env)
const char* TOKEN     = "";  // the server's ACCESS_TOKEN, if it has one

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print("."); }
  Serial.printf("\nConnected: %s\nAsk something:\n", WiFi.localIP().toString().c_str());
}

void loop() {
  if (!Serial.available()) return;
  String q = Serial.readStringUntil('\n'); q.trim();
  if (q.isEmpty()) return;

  HTTPClient http;
  http.begin(PI_URL);
  http.setTimeout(120000);  // small LLMs on a Pi can take several seconds
  http.addHeader("Content-Type", "application/json");
  if (strlen(TOKEN)) http.addHeader("X-Token", TOKEN);
  JsonDocument req; req["q"] = q;
  String body; serializeJson(req, body);

  unsigned long t0 = millis();
  int code = http.POST(body);
  if (code == 200) {
    JsonDocument res; deserializeJson(res, http.getString());
    Serial.printf("[%lums] %s\n", millis() - t0, res["a"].as<const char*>());
  } else {
    Serial.printf("HTTP %d: %s\n", code, http.getString().c_str());
  }
  http.end();
}
