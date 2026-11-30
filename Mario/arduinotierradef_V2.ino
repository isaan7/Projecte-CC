/* [V3] PUENTE TIERRA CON VERIFICACION Y GENERACION DE CHECKSUM (*CS)
   Satelite -> Tierra -> Python:
     - Verifica checksum de todo lo que llega del satelite.
     - Si llega corrupto, lo descarta y envia "9*CS" a Python para el log.
     - Reenvia a Python con checksum todo excepto el latido ("7").
   Python -> Tierra -> Satelite:
     - Verifica checksum de las ordenes de Python y las reenvia al satelite con checksum.
*/
#include <SoftwareSerial.h>
SoftwareSerial mySerial(10, 11); // RX, TX
const int led1 = 7; // LED verde (T/H OK)
const int led2 = 4; // LED rojo (alarma sensor T/H)
const int led3 = 2; // LED amarillo (alarma comunicacion)
const int led4 = 8; // LED azul (alarma sensores de distancia)

bool vigilando = true;
bool alarmaCom = false;
unsigned long ultimoMensaje = 0;
const unsigned long timeoutCom = 5000;
long ultimoAvisoCom = 0;
const long intervaloAvisoCom = 5000;
bool falloDistancia1 = false;
bool falloDistancia2 = false;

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

void enviarPythonConChecksum(String payload) {
  Serial.println(payload + "*" + calcularChecksum(payload));
}

void enviarSateliteConChecksum(String payload) {
  mySerial.println(payload + "*" + calcularChecksum(payload));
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
  pinMode(led1, OUTPUT);
  pinMode(led2, OUTPUT);
  pinMode(led3, OUTPUT);
  pinMode(led4, OUTPUT);
}

void loop() {
  // Comunicacion SATELITE -> PYTHON
  if (mySerial.available()) {
    String rawDatos = mySerial.readStringUntil('\n');
    rawDatos.trim();

    String datos = verificarYExtraer(rawDatos);
    if (datos == "") {
      // [V3] Mensaje corrupto: se descarta y se avisa a Python con codigo 9
      enviarPythonConChecksum("9");
      return;
    }

    ultimoMensaje = millis();
    alarmaCom = false;
    digitalWrite(led3, LOW);

    if (datos != "7") { // El latido no se reenvia a Python
      enviarPythonConChecksum(datos);

      if (datos.startsWith("1:")) {
        digitalWrite(led2, LOW);
        digitalWrite(led1, HIGH);
        delay(100);
        digitalWrite(led1, LOW);
      } else if (datos == "4") {
        digitalWrite(led2, HIGH);
      } else if (datos.startsWith("2:1:")) {
        falloDistancia1 = false;
      } else if (datos.startsWith("2:2:")) {
        falloDistancia2 = false;
      } else if (datos == "5:1") {
        falloDistancia1 = true;
      } else if (datos == "5:2") {
        falloDistancia2 = true;
      }

      if (falloDistancia1 || falloDistancia2) {
        digitalWrite(led4, HIGH);
      } else {
        digitalWrite(led4, LOW);
      }
    }
  }

  // Comunicacion PYTHON -> SATELITE
  if (Serial.available()) {
    String rawOrden = Serial.readStringUntil('\n');
    rawOrden.trim();
    String orden = verificarYExtraer(rawOrden);
    if (orden != "") {
      enviarSateliteConChecksum(orden);
    }
  }

  // ALARMA DE COMUNICACION
  if (vigilando && millis() - ultimoMensaje >= timeoutCom) {
    if (!alarmaCom) {
      alarmaCom = true;
      digitalWrite(led3, HIGH);
      ultimoAvisoCom = millis() - intervaloAvisoCom;
    }
  }
  if (alarmaCom && millis() - ultimoAvisoCom >= intervaloAvisoCom) {
    ultimoAvisoCom = millis();
    enviarPythonConChecksum("6");
  }
}