#include <SoftwareSerial.h>

SoftwareSerial mySerial(10, 11); // RX = 10, TX = 11 (igual que en tu código)[cite: 2]

unsigned long ultimoEnvioTest = 0;
const unsigned long intervaloTest = 1000;
unsigned long contadorTest = 0;
bool okRecibido = false;

void setup() {
  Serial.begin(9600);
  mySerial.begin(9600);
  Serial.println("=== TEST CONEXION: ARDUINO SATELITE ===");
}

void loop() {
  // 1. Escuchar mensajes desde Arduino Tierra
  if (mySerial.available() > 0) {
    String msg = mySerial.readStringUntil('\n');
    msg.trim();

    if (msg.length() > 0) {
      Serial.print("[SATELITE] Recibido de Tierra: ");
      Serial.println(msg);

      if (msg == "PING") {
        mySerial.println("PONG");
        Serial.println("[SATELITE] Enviado: PONG");
      } else if (msg == "Ok") {
        okRecibido = true;
      }
    }
  }

  // 2. Enviar mensaje de prueba cada 1 segundo
  if (millis() - ultimoEnvioTest >= intervaloTest) {
    ultimoEnvioTest = millis();
    contadorTest++;

    mySerial.print("TEST:");
    mySerial.println(contadorTest);

    Serial.print("[SATELITE] Enviado: TEST:");
    Serial.print(contadorTest);
    Serial.print(" | Ultimo 'Ok' de Tierra: ");
    Serial.println(okRecibido ? "SI" : "NO");
    okRecibido = false;
  }
}