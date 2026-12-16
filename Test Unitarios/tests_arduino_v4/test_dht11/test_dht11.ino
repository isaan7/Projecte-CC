#include <DHT.h>

#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

void setup() {
  Serial.begin(9600);
  dht.begin();
  Serial.println("=== TEST UNITARIO: SENSOR DHT11 (PIN 2) ===");
}

void loop() {
  delay(2500);
  float h = dht.readHumidity();
  float t = dht.readTemperature();

  if (isnan(h) || isnan(t)) {
    Serial.println("[FAIL] Error de lectura DHT11 (NaN). Revisa cableado/resistencia.");
  } else {
    Serial.print("[OK] Temp: ");
    Serial.print(t, 1);
    Serial.print(" °C | Humedad: ");
    Serial.print(h, 1);
    Serial.println(" %");
  }
}
