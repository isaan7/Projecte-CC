#include <SoftwareSerial.h>
SoftwareSerial mySerial(10, 11);

unsigned long nextMillis = 500;
const int ledVerdeTierra = 13;

const int ledErrorBlanco = 8;   // Alarma 1: Fallo sensor DHT11
const int ledErrorAzul = 7;     // Alarma Comunicación perdida
const int ledErrorAmarillo = 9; // Alarma 2: Fallo sensor distancia

unsigned long intervaloEnvio = 3000;
unsigned long TiempoMaxSinDatos = 1500 + intervaloEnvio;
unsigned long prevMillisLed = 0; 
unsigned long intervaloApagadoLed = 300;

unsigned long ultimoTiempoDatos = 0;
bool sistemaIniciado = false;
bool enlacePerdido = false;

String calcularChecksum(String msg) {
   uint8_t suma = 0;
   for (unsigned int i = 0; i < msg.length(); i++) {
      suma += (uint8_t)msg[i];
   }
   String hexStr = String(suma, HEX);
   hexStr.toUpperCase();
   if (hexStr.length() < 2) hexStr = "0" + hexStr;
   return hexStr;
}

void enviarSateliteConChecksum(String payload) {
   mySerial.println(payload + "*" + calcularChecksum(payload));
}

void enviarPythonConChecksum(String payload) {
   Serial.println(payload + "*" + calcularChecksum(payload));
}

String verificarYExtraer(String trama) {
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
      if (enlacePerdido) {
         enlacePerdido = false;
         digitalWrite(ledErrorAzul, LOW);
         enviarPythonConChecksum("90"); // Código 90: Comunicación recuperada
      }

      if (datos == "9") {
         enviarPythonConChecksum("9");
      }
      else if (datos == "Alarma1") {
         digitalWrite(ledErrorBlanco, HIGH);
         enviarPythonConChecksum("3");  // Código 3: Fallo sensor DHT11
      }
      else if (datos == "Alarma1OFF") {
         digitalWrite(ledErrorBlanco, LOW);
         enviarPythonConChecksum("30"); // Código 30: Sensor DHT11 recuperado
      }
      else if (datos == "Alarma2") {
         digitalWrite(ledErrorAmarillo, HIGH);
         enviarPythonConChecksum("5");  // Código 5: Fallo sensor distancia
      }
      else if (datos == "Alarma2OFF") {
         digitalWrite(ledErrorAmarillo, LOW);
         enviarPythonConChecksum("50"); // Código 50: Sensor distancia recuperado
      }
      else if (datos == "Alarma3") {
         enviarPythonConChecksum("6");  // Código 6: 3 medias consecutivas altas
      }
      else if (datos == "Alarma3OFF") {
         enviarPythonConChecksum("60"); // Código 60: Media de temperatura normalizada
      }
      else if (datos != "Ok" && datos.length() > 0) {
         digitalWrite(ledErrorAzul, LOW);
         digitalWrite(ledVerdeTierra, HIGH);
         prevMillisLed = millis();

         // Reenvía telemetría normal y tramas de Caja Negra (BB_TH, BB_T10, BB_RAD)
         enviarPythonConChecksum(datos);
      }
      enviarSateliteConChecksum("Ok");
   }

   // Comprobación de fallo de comunicación
   if ((sistemaIniciado == true) && (millis() - ultimoTiempoDatos > TiempoMaxSinDatos)) {
      if (!enlacePerdido) {
         enlacePerdido = true;
         digitalWrite(ledErrorAzul, HIGH);
         enviarPythonConChecksum("99"); // Código 99: Pérdida de comunicación
      }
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
         enlacePerdido = false;
         ultimoTiempoDatos = millis();
         digitalWrite(ledErrorAzul, LOW);
         digitalWrite(ledErrorBlanco, LOW);
         digitalWrite(ledErrorAmarillo, LOW);
         enviarSateliteConChecksum(data);
      }
      else if (data == "4:1") {
         digitalWrite(ledErrorAmarillo, LOW);
         enviarSateliteConChecksum(data);
      }
      else if (data == "8:1") {
         digitalWrite(ledErrorBlanco, LOW);
         enviarSateliteConChecksum(data);
      }
      else if (data == "Parar" || data == "3:2") {
         sistemaIniciado = false;
         enlacePerdido = false;
         digitalWrite(ledErrorAzul, LOW);
         enviarSateliteConChecksum(data);
      }
      else {
         enviarSateliteConChecksum(data);
      }
   }
}