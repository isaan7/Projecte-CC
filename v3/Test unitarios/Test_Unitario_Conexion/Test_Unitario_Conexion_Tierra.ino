#include <SoftwareSerial.h>

SoftwareSerial mySerial(10, 11); // RX = 10, TX = 11 (igual que en tu código)[cite: 3]

unsigned long ultimoPing = 0;
unsigned long tiempoEnvioPing = 0;
const unsigned long intervaloPing = 2000;
bool esperandoPong = false;

unsigned long paquetesRecibidos = 0;
unsigned long pingsRespondidos = 0;

void setup() {
  Serial.begin(9600);
  mySerial.begin(9600);
  Serial.println("=== TEST CONEXION: ARDUINO TIERRA ===");
}

void loop() {
  // 1. Enviar PING periódico para comprobar ida y vuelta
  if (millis() - ultimoPing >= intervaloPing) {
    ultimoPing = millis();
    tiempoEnvioPing = millis();
    esperandoPong = true;

    mySerial.println("PING");
    Serial.println("[TIERRA] Enviado: PING");
  }

  // 2. Escuchar respuestas y paquetes del Satélite
  if (mySerial.available() > 0) {
    String datos = mySerial.readStringUntil('\n');
    datos.trim();

    if (datos.length() > 0) {
      if (datos == "PONG") {
        pingsRespondidos++;
        unsigned long rtt = millis() - tiempoEnvioPing;
        esperandoPong = false;

        Serial.print("[TIERRA] Recibido PONG (RTT: ");
        Serial.print(rtt);
        Serial.print(" ms) | Total PONGs: ");
        Serial.println(pingsRespondidos);
      } else {
        paquetesRecibidos++;
        Serial.print("[TIERRA] Recibido del Satelite: ");
        Serial.print(datos);
        Serial.print(" | Total paquetes: ");
        Serial.println(paquetesRecibidos);

        // Confirmación igual que en tu código de Tierra[cite: 3]
        mySerial.println("Ok");
      }
    }
  }

  // 3. Avisar si no llega PONG tras 1.5 segundos
  if (esperandoPong && (millis() - tiempoEnvioPing > 1500)) {
    esperandoPong = false;
    Serial.println("[TIERRA] AVISO: Timeout esperando PONG (revisar cableado TX/RX y GND)");
  }
}