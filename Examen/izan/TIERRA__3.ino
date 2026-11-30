#include <SoftwareSerial.h>
SoftwareSerial mySerial(10, 11);

unsigned long nextMillis = 500;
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

// Calcula el checksum de 1 byte (suma de caracteres % 256) en formato Hexadecimal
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

// Envía al Satélite (por cable o LoRa) con checksum
void enviarSateliteConChecksum(String payload) {
   mySerial.println(payload + "*" + calcularChecksum(payload));
}

// Envía a Python con checksum
void enviarPythonConChecksum(String payload) {
   Serial.println(payload + "*" + calcularChecksum(payload));
}

// Verifica checksum y devuelve el mensaje limpio o "" si está corrupto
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
         // Mensaje corrupto detectado por Checksum: se descarta y se avisa a Python para el registro de eventos
         enviarPythonConChecksum("88");
         return;
      }

      ultimoTiempoDatos = millis();
      digitalWrite(ledErrorAzul, LOW);

      if (datos == "Alarma1") {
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
      else if (datos != "Ok" && datos.length() > 0) {
         digitalWrite(ledErrorAzul, LOW);

         digitalWrite(ledVerdeTierra, HIGH);
         prevMillisLed = millis();

         enviarPythonConChecksum(datos); // Reenvía 1:T:H, 2:Dist:Ang, 4:Med o 7:X:Y:Z
      }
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
      if (data == "") return; // Ignora si llegó mal por USB
      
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
         enviarSateliteConChecksum(data);
      }
   }
}#include <SoftwareSerial.h>
SoftwareSerial mySerial(10, 11);

unsigned long nextMillis = 500;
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

// Calcula el checksum de 1 byte (suma de caracteres % 256) en formato Hexadecimal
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

// Envía al Satélite (por cable o LoRa) con checksum
void enviarSateliteConChecksum(String payload) {
   mySerial.println(payload + "*" + calcularChecksum(payload));
}

// Envía a Python con checksum
void enviarPythonConChecksum(String payload) {
   Serial.println(payload + "*" + calcularChecksum(payload));
}

// Verifica checksum y devuelve el mensaje limpio o "" si está corrupto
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
         // Mensaje corrupto detectado por Checksum: se descarta y se avisa a Python para el registro de eventos
         enviarPythonConChecksum("88");
         return;
      }

      ultimoTiempoDatos = millis();
      digitalWrite(ledErrorAzul, LOW);

      if (datos == "Alarma1") {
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
      else if (datos != "Ok" && datos.length() > 0) {
         digitalWrite(ledErrorAzul, LOW);

         digitalWrite(ledVerdeTierra, HIGH);
         prevMillisLed = millis();

         enviarPythonConChecksum(datos); // Reenvía 1:T:H, 2:Dist:Ang, 4:Med o 7:X:Y:Z
      }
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
      if (data == "") return; // Ignora si llegó mal por USB
      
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
         enviarSateliteConChecksum(data);
      }
   }
}