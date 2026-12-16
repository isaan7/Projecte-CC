#include <SoftwareSerial.h>
SoftwareSerial mySerial(10, 11);

const int ledVerdeTierra = 13;

const int ledErrorBlanco = 8;   // Alarma 1: Fallo sensor DHT11
const int ledErrorAzul = 7;     // Alarma Comunicación perdida
const int ledErrorAmarillo = 9; // Alarma 2: Fallo sensor distancia

unsigned long intervaloEnvio = 3000;
unsigned long TiempoMaxSinDatos = 1000 + intervaloEnvio;
unsigned long prevMillisLed = 0; 
unsigned long intervaloApagadoLed = 300;

unsigned long ultimoTiempoDatos = 0;
bool sistemaIniciado = false;

String calcularChecksum(const String &msg) {
   uint8_t suma = 0;
   for (unsigned int i = 0; i < msg.length(); i++) {
      suma += (uint8_t)msg[i];
   }
   String hexStr = String(suma, HEX);
   hexStr.toUpperCase();
   if (hexStr.length() < 2) hexStr = "0" + hexStr;
   return hexStr;
}

void enviarSateliteConChecksum(const String &payload) {
   mySerial.println(payload + "*" + calcularChecksum(payload));
}

void enviarPythonConChecksum(const String &payload) {
   Serial.println(payload + "*" + calcularChecksum(payload));
}

String verificarYExtraer(const String &trama) {
   int posAsterisco = trama.lastIndexOf('*');
   if (posAsterisco == -1) return "";
   String payload = trama.substring(0, posAsterisco);
   String csRecibido = trama.substring(posAsterisco + 1);
   csRecibido.toUpperCase();
   if (calcularChecksum(payload) == csRecibido) {
      return payload;
   }
   return "";
}

void setup() {
   Serial.begin(9600);
   mySerial.begin(9600);
   pinMode(ledVerdeTierra, OUTPUT);
   pinMode(ledErrorBlanco, OUTPUT);
   pinMode(ledErrorAzul, OUTPUT);
   pinMode(ledErrorAmarillo, OUTPUT);
}

void loop() {
   // 1. Recepción de datos desde el Satélite
   if (mySerial.available() > 0) {
      String rawDatos = mySerial.readStringUntil('\n');
      rawDatos.trim();

      String datos = verificarYExtraer(rawDatos);
      if (datos == "") {
         enviarPythonConChecksum("88");
         return;
      }

      ultimoTiempoDatos = millis();
      digitalWrite(ledErrorAzul, LOW);

      if (datos == "9") {
         // Heartbeat recibido del satélite: se reenvía a Python
         enviarPythonConChecksum("9");
      }
      else if (datos == "Alarma1") {
         digitalWrite(ledErrorBlanco, HIGH);
         enviarPythonConChecksum("3"); // Código 3: Fallo sensor DHT11
      }
      else if (datos == "Alarma1OFF") {
         digitalWrite(ledErrorBlanco, LOW);
      }
      else if (datos == "Alarma2") {
         digitalWrite(ledErrorAmarillo, HIGH);
         enviarPythonConChecksum("5"); // Código 5: Fallo sensor distancia
      }
      else if (datos == "Alarma2OFF") {
         digitalWrite(ledErrorAmarillo, LOW);
      }
      else if (datos == "Alarma3") {
         enviarPythonConChecksum("6"); // Código 6: 3 medias consecutivas altas
      }
      else if (datos == "Alarma4") {
         enviarPythonConChecksum("12"); // Código 12: Fallo sistema refrigeración
      }
      else if (datos == "Alarma4OFF") {
         enviarPythonConChecksum("120"); // Código 120: Refrigeración recuperada
      }
      else if (datos.startsWith("BB_TH:") || datos.startsWith("BB_T10:") || datos.startsWith("BB_RAD:")) {
         // Tramas de volcado de Caja Negra -> Reenvío directo validado a Python
         digitalWrite(ledVerdeTierra, HIGH);
         prevMillisLed = millis();
         enviarPythonConChecksum(datos);
      }
      else if (datos != "Ok" && datos.length() > 0) {
         digitalWrite(ledErrorAzul, LOW);
         digitalWrite(ledVerdeTierra, HIGH);
         prevMillisLed = millis();

         // Reenvía 1:T:H, 2:Dist:Ang[:LOCK], 4:Med o 7:X:Y:Z
         enviarPythonConChecksum(datos);
      }

      // Confirmar recepción al satélite para evitar modo Caja Negra
      enviarSateliteConChecksum("Ok");
   }

   // Comprobación de fallo de comunicación
   if ((sistemaIniciado == true) && (millis() - ultimoTiempoDatos > TiempoMaxSinDatos)) {
      digitalWrite(ledErrorAzul, HIGH);
      enviarPythonConChecksum("99"); // Código 99: Pérdida de comunicación
   }

   // Apagado del LED verde tras la recepción de datos
   if (digitalRead(ledVerdeTierra) == HIGH && (millis() - prevMillisLed >= intervaloApagadoLed)) {
      digitalWrite(ledVerdeTierra, LOW);
   }

   // 2. Recepción de órdenes desde Python y envío al Satélite
   if (Serial.available() > 0) { 
      String rawData = Serial.readStringUntil('\n');
      rawData.trim();

      String data = verificarYExtraer(rawData);
      if (data == "") return;
      
      if (data.startsWith("1:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) {
            intervaloEnvio = ms;
            TiempoMaxSinDatos = intervaloEnvio + 1500;
         }
         enviarSateliteConChecksum(data);
      }
      else if (data == "Inicio" || data == "3:3") {
         sistemaIniciado = true;
         ultimoTiempoDatos = millis();
         enviarSateliteConChecksum(data);
      }
      else if (data == "Parar" || data == "3:2") {
         sistemaIniciado = false;
         digitalWrite(ledErrorAzul, LOW);
         enviarSateliteConChecksum(data);
      }
      else {
         // Reenvía 2:AUTO, 2:TRACK, 2:<grados>, 4:0/1, 5:ms, 6:0/1, 7:ms, 8:0/1, 10:0/1, 11:0/1/AUTO, MaxTemp:X, Corromper, FalloFan
         enviarSateliteConChecksum(data);
      }
   }
}