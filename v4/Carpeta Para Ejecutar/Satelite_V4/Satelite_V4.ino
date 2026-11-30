#include <SoftwareSerial.h>
#include <DHT.h>
#include <Servo.h>

// Configuración del puerto serie para comunicación con Tierra (Cable o LoRa SX1276)
SoftwareSerial mySerial(10, 11);

#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

// Pines Sensor Ultrasonidos y Servomotor
const int trigPin = 3;
const int echoPin = 4;
const int servoPin = 6;
Servo radarServo;

// Pin del LED verde de confirmación de envío de datos al Arduino Tierra
const int ledVerdeSatelite = 5;

// Tiempos Temperatura y Humedad
unsigned long intervaloEnvio = 3000;
unsigned long ultimoEnvio = 0;
bool enviandoTH = true;

// Tiempos Distancia, Radar y Modos (0 = FIJADO, 1 = BARRIDO/AUTO, 2 = TRACK)
unsigned long intervaloDistancia = 1000;
unsigned long ultimoEnvioDistancia = 0;
bool enviandoDistancia = true;

const int MODO_FIJADO = 0;
const int MODO_AUTO   = 1;
const int MODO_TRACK  = 2;
int modoRadar = MODO_AUTO;

int anguloServo = 90;
int pasoServo = 15;

// Parámetros de Seguimiento de Objetivo (Target Lock)
const float DISTANCIA_LOCK = 40.0; // Umbral de detección (< 40 cm)
const int ARCO_TRACK = 10;         // Oscilación +-10° alrededor del objetivo
const int PASO_TRACK = 5;          // Paso fino durante el seguimiento
bool objetivoEnganchado = false;
int centroObjetivo = 90;
int pasoTrackActual = PASO_TRACK;
int lecturasPerdidas = 0;

// Simulación Orbital (Versión 3)
const double G = 6.67430e-11;
const double M = 5.97219e24;
const double R_EARTH = 6371000.0;
const double ALTITUDE = 400000.0;
const double TIME_COMPRESSION = 90.0;
double r_orbita;
double real_orbital_period;
unsigned long intervaloOrbita = 1000;
unsigned long ultimoEnvioOrbita = 0;
unsigned long tiempoInicioOrbita = 0;
bool enviandoOrbita = true;

// Heartbeat periódico hacia Tierra (cada 2 segundos)
const unsigned long intervaloHeartbeat = 2000;
unsigned long ultimoHeartbeat = 0;

// Tiempo de parpadeo LED
unsigned long intervaloParpadeoLed = 100;
unsigned long tiempoEncendidoLed = 0;
bool ledEncendido = false;

// Control de conexión con Tierra
unsigned long ultimoOkRecibido = 0;
const unsigned long tiempoMaximoSinOk = 5000;
bool conectadoConTierra = false;

// Variable para controlar si el satélite está activo
bool enviando = false;

// Cola circular para las últimas 10 temperaturas
float ultimasTemperaturas[10];
int indiceTemp = 0;
int totalTemps = 0;
bool MediaEnSatelite = false;

// Configuración de alarma por 3 medias consecutivas
float tempMaximaLimite = 30.0;
int contadorMediasAltas = 0;

// Bandera para simular corrupción de mensaje (prueba de checksum V3)
bool simularErrorChecksum = false;

// --- CORRECCIÓN ANTI-ESPASMOS SIN COMPONENTES EXTERNOS ---
// Detiene brevemente SoftwareSerial durante el pulso PWM para evitar colisión
// de interrupciones y ejecuta detach() al terminar para evitar vibraciones en reposo.
void moverServoSinEspasmos(int gradosObjetivo, int tiempoMovimientoMs) {
   gradosObjetivo = constrain(gradosObjetivo, 0, 180);
   mySerial.end();
   radarServo.attach(servoPin);
   radarServo.write(gradosObjetivo);
   delay(tiempoMovimientoMs);
   radarServo.detach();
   mySerial.begin(9600);
}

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

void enviarConChecksum(String payload) {
   String cs = calcularChecksum(payload);
   if (simularErrorChecksum) {
      payload += "_ERR";
      simularErrorChecksum = false;
   }
   mySerial.println(payload + "*" + cs);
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

float actualizarYCalcularMedia(float nuevaTemp) {
   ultimasTemperaturas[indiceTemp] = nuevaTemp;
   indiceTemp = (indiceTemp + 1) % 10;
   if (totalTemps < 10) {
      totalTemps++;
   }
   float suma = 0;
   for (int j = 0; j < totalTemps; j++) {
      suma += ultimasTemperaturas[j];
   }
   return suma / totalTemps;
}

float leerDistancia() {
   digitalWrite(trigPin, LOW);
   delayMicroseconds(2);
   digitalWrite(trigPin, HIGH);
   delayMicroseconds(10);
   digitalWrite(trigPin, LOW);
   
   long duracion = pulseIn(echoPin, HIGH, 30000);
   if (duracion == 0) {
      return -1.0;
   }
   return duracion * 0.0343 / 2.0;
}

void enviarPosicionOrbital(unsigned long currentMillis) {
   double time_s = ((currentMillis - tiempoInicioOrbita) / 1000.0) * TIME_COMPRESSION;
   double angle = 2.0 * PI * (time_s / real_orbital_period);
   double x = r_orbita * cos(angle);
   double y = r_orbita * sin(angle);
   double z = 0.0;

   String msg = "7:" + String(x, 1) + ":" + String(y, 1) + ":" + String(z, 1);
   enviarConChecksum(msg);
}

void setup() {
   mySerial.begin(9600);
   Serial.begin(9600);
   pinMode(ledVerdeSatelite, OUTPUT);
   pinMode(trigPin, OUTPUT);
   pinMode(echoPin, INPUT);
   
   moverServoSinEspasmos(anguloServo, 250);
   dht.begin();

   r_orbita = R_EARTH + ALTITUDE;
   real_orbital_period = 2.0 * PI * sqrt(pow(r_orbita, 3) / (G * M));
   tiempoInicioOrbita = millis();
} 

void loop() {
   // 0. Envío continuo de Heartbeat (Código 9) cada 2 segundos
   if (millis() - ultimoHeartbeat >= intervaloHeartbeat) {
      ultimoHeartbeat = millis();
      enviarConChecksum("9");
   }

   // 1. Escuchar órdenes de la Tierra con verificación de Checksum
   if (mySerial.available() > 0) {
      String rawData = mySerial.readStringUntil('\n');
      rawData.trim();

      String data = verificarYExtraer(rawData);
      if (data == "") {
         Serial.print("Mensaje corrupto descartado -> ");
         Serial.println(rawData);
         return;
      }

      Serial.print("Recibido válido de Tierra -> ");
      Serial.println(data);

      // CÓDIGO 10: Cálculo de media (10:1 en Satélite | 10:0 en Tierra)
      if (data.startsWith("10:")) {
         MediaEnSatelite = (data.substring(3).toInt() == 1);
         contadorMediasAltas = 0;
      }
      // BOTONES INICIO / PARAR GENERAL / REANUDAR
      else if (data == "Inicio") {
         enviando = true;
         enviandoTH = true;
         enviandoDistancia = true;
         enviandoOrbita = true;
         conectadoConTierra = true;
         ultimoOkRecibido = millis();
         tiempoInicioOrbita = millis();
         indiceTemp = 0;
         totalTemps = 0;
         contadorMediasAltas = 0;
         objetivoEnganchado = false;
         lecturasPerdidas = 0;
      }
      else if (data == "3:3") {
         enviando = true;
         enviandoTH = true;
         enviandoDistancia = true;
         conectadoConTierra = true;
         ultimoOkRecibido = millis();
      }
      else if (data == "3:2" || data == "Parar") {
         enviando = false;
         conectadoConTierra = false;
         digitalWrite(ledVerdeSatelite, LOW);
      }
      // CÓDIGO 1: Cambiar periodo de envío de T y H
      else if (data.startsWith("1:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) intervaloEnvio = ms;
      }
      // CÓDIGO 2: Orientación del servo (AUTO, TRACK o ángulo fijo con prioridad)
      else if (data.startsWith("2:")) {
         String valorStr = data.substring(2);
         valorStr.trim();
         if (valorStr == "AUTO") {
            modoRadar = MODO_AUTO;
            objetivoEnganchado = false;
            enviarConChecksum("Lock:0");
         } else if (valorStr == "TRACK") {
            modoRadar = MODO_TRACK;
            objetivoEnganchado = false;
            lecturasPerdidas = 0;
            enviarConChecksum("Lock:0");
         } else {
            // Prioridad directa: fijar ángulo por clic o comando anula AUTO y TRACK
            int orientacion = valorStr.toInt();
            if (orientacion >= 0 && orientacion <= 180) {
               modoRadar = MODO_FIJADO;
               objetivoEnganchado = false;
               enviarConChecksum("Lock:0");
               int diff = abs(orientacion - anguloServo);
               int espera = constrain(map(diff, 0, 180, 60, 300), 60, 300);
               anguloServo = orientacion;
               moverServoSinEspasmos(anguloServo, espera);
            }
         }
      }
      // CÓDIGO 4: Parar/Reanudar envío de distancia (Radar)
      else if (data.startsWith("4:")) {
         enviandoDistancia = (data.substring(2).toInt() == 1);
      }
      // CÓDIGO 5: Cambiar periodo de envío de distancia
      else if (data.startsWith("5:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) intervaloDistancia = ms;
      }
      // CÓDIGO 6: Parar/Reanudar envío de posición orbital (V3)
      else if (data.startsWith("6:")) {
         enviandoOrbita = (data.substring(2).toInt() == 1);
      }
      // CÓDIGO 7: Cambiar periodo de envío de posición orbital (V3)
      else if (data.startsWith("7:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) intervaloOrbita = ms;
      }
      // CÓDIGO 8: Parar/Reanudar envío de Temperatura y Humedad (8:0 / 8:1)
      else if (data.startsWith("8:")) {
         enviandoTH = (data.substring(2).toInt() == 1);
      }
      // Simular corrupción de checksum en el próximo envío
      else if (data == "Corromper") {
         simularErrorChecksum = true;
      }
      // Límite máximo de temperatura para alarma de medias
      else if (data.startsWith("MaxTemp:")) {
         tempMaximaLimite = data.substring(8).toFloat();
         contadorMediasAltas = 0;
      }
      else if (data == "Ok") {
         ultimoOkRecibido = millis();
         conectadoConTierra = true;
      }
   }

   if ((enviando == true) && (millis() - ultimoOkRecibido > tiempoMaximoSinOk)) {
      conectadoConTierra = false;
   }

   // 2. Envío periódico de datos de Temperatura y Humedad
   if ((enviando == true) && (enviandoTH == true) && (millis() - ultimoEnvio >= intervaloEnvio)) {
      ultimoEnvio = millis();

      float h = dht.readHumidity();
      float t = dht.readTemperature();

      if (isnan(h) || isnan(t)) {
         enviarConChecksum("Alarma1");
      } else {
         enviarConChecksum("Alarma1OFF");
         enviarConChecksum("1:" + String(t, 1) + ":" + String(h, 1));

         if (MediaEnSatelite) {
            float mediaSatelite = actualizarYCalcularMedia(t);
            enviarConChecksum("4:" + String(mediaSatelite, 2));

            if (mediaSatelite > tempMaximaLimite) {
               contadorMediasAltas++;
               if (contadorMediasAltas >= 3) {
                  enviarConChecksum("Alarma3");
               }
            } else {
               contadorMediasAltas = 0;
            }
         }
      }

      if (conectadoConTierra == true) {
         digitalWrite(ledVerdeSatelite, HIGH);
         tiempoEncendidoLed = millis();
         ledEncendido = true;
      }
   }

   // 3. Envío periódico de datos de Distancia y movimiento del Radar
   if ((enviando == true) && (enviandoDistancia == true) && (millis() - ultimoEnvioDistancia >= intervaloDistancia)) {
      ultimoEnvioDistancia = millis();

      float dist = leerDistancia();
      if (dist < 0) {
         enviarConChecksum("Alarma2");
      } else {
         enviarConChecksum("Alarma2OFF");
         enviarConChecksum("2:" + String(dist, 1) + ":" + String(anguloServo));
      }

      // Movimiento del servo según modo (en MODO_FIJADO permanece inmóvil)
      if (modoRadar == MODO_AUTO) {
         anguloServo += pasoServo;
         if (anguloServo >= 180) {
            anguloServo = 180;
            pasoServo = -abs(pasoServo);
         } else if (anguloServo <= 0) {
            anguloServo = 0;
            pasoServo = abs(pasoServo);
         }
         moverServoSinEspasmos(anguloServo, 90);
      }
      else if (modoRadar == MODO_TRACK) {
         if (dist > 0 && dist < DISTANCIA_LOCK) {
            if (!objetivoEnganchado) {
               objetivoEnganchado = true;
               centroObjetivo = anguloServo;
               pasoTrackActual = PASO_TRACK;
               enviarConChecksum("Lock:1:" + String(centroObjetivo));
            } else {
               centroObjetivo = (centroObjetivo + anguloServo) / 2;
            }
            lecturasPerdidas = 0;

            int minArco = max(0, centroObjetivo - ARCO_TRACK);
            int maxArco = min(180, centroObjetivo + ARCO_TRACK);

            anguloServo += pasoTrackActual;
            if (anguloServo >= maxArco) {
               anguloServo = maxArco;
               pasoTrackActual = -PASO_TRACK;
            } else if (anguloServo <= minArco) {
               anguloServo = minArco;
               pasoTrackActual = PASO_TRACK;
            }
            moverServoSinEspasmos(anguloServo, 65);
         } else {
            if (objetivoEnganchado) {
               lecturasPerdidas++;
               if (lecturasPerdidas >= 3) {
                  objetivoEnganchado = false;
                  lecturasPerdidas = 0;
                  enviarConChecksum("Lock:0");
               } else {
                  int minArco = max(0, centroObjetivo - ARCO_TRACK);
                  int maxArco = min(180, centroObjetivo + ARCO_TRACK);
                  anguloServo += pasoTrackActual;
                  if (anguloServo >= maxArco) {
                     anguloServo = maxArco;
                     pasoTrackActual = -PASO_TRACK;
                  } else if (anguloServo <= minArco) {
                     anguloServo = minArco;
                     pasoTrackActual = PASO_TRACK;
                  }
                  moverServoSinEspasmos(anguloServo, 65);
               }
            }

            if (!objetivoEnganchado) {
               anguloServo += pasoServo;
               if (anguloServo >= 180) {
                  anguloServo = 180;
                  pasoServo = -abs(pasoServo);
               } else if (anguloServo <= 0) {
                  anguloServo = 0;
                  pasoServo = abs(pasoServo);
               }
               moverServoSinEspasmos(anguloServo, 90);
            }
         }
      }
   }

   // 4. Envío periódico de posición orbital (Versión 3)
   if ((enviando == true) && (enviandoOrbita == true) && (millis() - ultimoEnvioOrbita >= intervaloOrbita)) {
      ultimoEnvioOrbita = millis();
      enviarPosicionOrbital(ultimoEnvioOrbita);
   }

   // 5. Apagado no bloqueante del LED verde del satélite
   if ((ledEncendido == true) && (millis() - tiempoEncendidoLed >= intervaloParpadeoLed)) {
      digitalWrite(ledVerdeSatelite, LOW);
      ledEncendido = false;
   }
}