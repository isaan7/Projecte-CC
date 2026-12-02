#include <SoftwareSerial.h>
#include <DHT.h>

// Configuración del puerto serie para comunicación con Tierra (Cable o LoRa SX1276)
SoftwareSerial mySerial(10, 11);

#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

// Pines Sensor Ultrasonidos y Servomotor (PWM directo sin librería Servo.h)
const int trigPin = 3;
const int echoPin = 4;
const int servoPin = 6;

// Pin del LED verde de confirmación de envío de datos al Arduino Tierra
const int ledVerdeSatelite = 5;

// Tiempos Temperatura y Humedad (7 s en modo offline / ahorro de energía)
unsigned long intervaloEnvioNormal = 3000;
unsigned long intervaloEnvio = 3000;
const unsigned long INTERVALO_OFFLINE_TH = 7000;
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
const float DISTANCIA_LOCK = 40.0;
const int ARCO_TRACK = 10;
const int PASO_TRACK = 5;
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

// Control de conexión con Tierra y Caja Negra
unsigned long ultimoOkRecibido = 0;
const unsigned long tiempoMaximoSinOk = 5000;
bool conectadoConTierra = false;
bool modoCajaNegra = false;

// Estructuras de la Caja Negra (Buffer Offline en RAM)
bool bbTieneDatos = false;
float bbTempMax = -999.0, bbTempMin = 999.0, bbTempUlt = 0.0;
float bbHumMax = -999.0, bbHumMin = 999.0, bbHumUlt = 0.0;
float bbUltimas10Temp[10];
int bbIndice10 = 0;
int bbTotal10 = 0;
// Último escaneo completo del radar de 0 a 180 (13 posiciones cada 15°)
float bbRadarBarrido[13];

// Variable para controlar si el satélite está activo
bool enviando = false;

// Cola circular para las últimas 10 temperaturas
float ultimasTemperaturas[10];
int indiceTemp = 0;
int totalTemps = 0;
bool MediaEnSatelite = false;

// Configuración de alarma por 3 medias consecutivas y estados de alarma
float tempMaximaLimite = 30.0;
int contadorMediasAltas = 0;
int fallosHardwareRadar = 0;
bool alarma1Activa = false;
bool alarma2Activa = false;
bool alarma3Activa = false;

// Bandera para simular corrupción de mensaje
bool simularErrorChecksum = false;

// --- CORRECCIÓN ANTI-ESPASMOS CON PWM DIRECTO Y SIN CORTAR MYSERIAL ---
void moverServoSinEspasmos(int gradosObjetivo, int tiempoMovimientoMs) {
   gradosObjetivo = constrain(gradosObjetivo, 0, 180);
   int anchoPulsoUs = map(gradosObjetivo, 0, 180, 600, 2350);

   int duracionRealMs = max(tiempoMovimientoMs, 240);
   int numPulsos = duracionRealMs / 20;

   for (int i = 0; i < numPulsos; i++) {
      noInterrupts();
      digitalWrite(servoPin, HIGH);
      delayMicroseconds(anchoPulsoUs);
      digitalWrite(servoPin, LOW);
      interrupts();

      delayMicroseconds(20000 - anchoPulsoUs);
   }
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

void reiniciarCajaNegra() {
   bbTieneDatos = false;
   bbTempMax = -999.0;
   bbTempMin = 999.0;
   bbTempUlt = 0.0;
   bbHumMax = -999.0;
   bbHumMin = 999.0;
   bbHumUlt = 0.0;
   bbIndice10 = 0;
   bbTotal10 = 0;
   for (int i = 0; i < 13; i++) {
      bbRadarBarrido[i] = -1.0;
   }
}

void registrarTHCajaNegra(float t, float h) {
   bbTieneDatos = true;
   if (t > bbTempMax) bbTempMax = t;
   if (t < bbTempMin) bbTempMin = t;
   bbTempUlt = t;

   if (h > bbHumMax) bbHumMax = h;
   if (h < bbHumMin) bbHumMin = h;
   bbHumUlt = h;

   bbUltimas10Temp[bbIndice10] = t;
   bbIndice10 = (bbIndice10 + 1) % 10;
   if (bbTotal10 < 10) bbTotal10++;
}

void registrarRadarCajaNegra(int angulo, float dist) {
   bbTieneDatos = true;
   int idx = constrain(angulo / 15, 0, 12);
   bbRadarBarrido[idx] = dist;
}

void descargarCajaNegra() {
   if (!bbTieneDatos) return;

   String resumenTH = "BB_TH:" + String(bbTempMax, 1) + ":" + String(bbTempMin, 1) + ":" + String(bbTempUlt, 1) + ":" +
                      String(bbHumMax, 1) + ":" + String(bbHumMin, 1) + ":" + String(bbHumUlt, 1);
   enviarConChecksum(resumenTH);
   delay(40);

   if (bbTotal10 > 0) {
      String lista10 = "BB_T10:";
      int inicio = (bbTotal10 < 10) ? 0 : bbIndice10;
      for (int i = 0; i < bbTotal10; i++) {
         int pos = (inicio + i) % 10;
         lista10 += String(bbUltimas10Temp[pos], 1);
         if (i < bbTotal10 - 1) lista10 += ",";
      }
      enviarConChecksum(lista10);
      delay(40);
   }

   String barridoStr = "BB_RAD:";
   for (int i = 0; i < 13; i++) {
      barridoStr += String(i * 15) + "=" + String(bbRadarBarrido[i], 1);
      if (i < 12) barridoStr += ",";
   }
   enviarConChecksum(barridoStr);
   delay(40);

   reiniciarCajaNegra();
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

// > 0.0 : Distancia válida en cm
// -1.0  : Sensor operativo, espacio despejado (> 4 m) -> NO es alarma
// -2.0  : Sensor desconectado o sin GND/VCC -> Fallo real
float leerDistancia() {
   if (digitalRead(echoPin) == HIGH) {
      return -2.0;
   }

   digitalWrite(trigPin, LOW);
   delayMicroseconds(2);
   digitalWrite(trigPin, HIGH);
   delayMicroseconds(10);
   digitalWrite(trigPin, LOW);

   unsigned long tEspera = micros();
   while (digitalRead(echoPin) == LOW) {
      if (micros() - tEspera > 2500UL) {
         return -2.0; // El sensor no respondió al disparo
      }
   }

   unsigned long tInicioEco = micros();
   while (digitalRead(echoPin) == HIGH) {
      if (micros() - tInicioEco > 25000UL) {
         return -1.0; // Sensor operativo, sin obstáculo en rango
      }
   }

   unsigned long duracion = micros() - tInicioEco;
   if (duracion < 115UL) {
      return -2.0; // Pulso parásito (< 2 cm) por cable suelto
   }

   float dist = (duracion * 0.0343) / 2.0;
   if (dist > 400.0) return -1.0;
   return dist;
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
   pinMode(servoPin, OUTPUT);
   digitalWrite(servoPin, LOW);
   
   moverServoSinEspasmos(anguloServo, 450);
   dht.begin();
   reiniciarCajaNegra();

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

      ultimoOkRecibido = millis();
      if (!conectadoConTierra) {
         conectadoConTierra = true;
         if (modoCajaNegra) {
            modoCajaNegra = false;
            intervaloEnvio = intervaloEnvioNormal;
            descargarCajaNegra();
         }
      }

      if (data.startsWith("10:")) {
         MediaEnSatelite = (data.substring(3).toInt() == 1);
         contadorMediasAltas = 0;
      }
      else if (data == "Inicio") {
         enviando = true;
         enviandoTH = true;
         enviandoDistancia = true;
         enviandoOrbita = true;
         conectadoConTierra = true;
         modoCajaNegra = false;
         intervaloEnvio = intervaloEnvioNormal;
         reiniciarCajaNegra();
         tiempoInicioOrbita = millis();
         indiceTemp = 0;
         totalTemps = 0;
         contadorMediasAltas = 0;
         fallosHardwareRadar = 0;
         alarma1Activa = false;
         alarma2Activa = false;
         alarma3Activa = false;
         objetivoEnganchado = false;
         lecturasPerdidas = 0;
      }
      else if (data == "3:3") {
         enviando = true;
         enviandoTH = true;
         enviandoDistancia = true;
         enviandoOrbita = true;
         fallosHardwareRadar = 0;
         alarma2Activa = false;
      }
      else if (data == "3:2" || data == "Parar") {
         enviando = false;
         digitalWrite(ledVerdeSatelite, LOW);
      }
      else if (data.startsWith("1:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) {
            intervaloEnvioNormal = ms;
            if (!modoCajaNegra) intervaloEnvio = ms;
         }
      }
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
            int orientacion = valorStr.toInt();
            if (orientacion >= 0 && orientacion <= 180) {
               modoRadar = MODO_FIJADO;
               objetivoEnganchado = false;
               enviarConChecksum("Lock:0");
               int diff = abs(orientacion - anguloServo);
               int espera = constrain(map(diff, 0, 180, 240, 550), 240, 550);
               anguloServo = orientacion;
               moverServoSinEspasmos(anguloServo, espera);
            }
         }
      }
      else if (data.startsWith("4:")) {
         enviandoDistancia = (data.substring(2).toInt() == 1);
         if (enviandoDistancia) {
            enviando = true;
            fallosHardwareRadar = 0;
            alarma2Activa = false;
         }
      }
      else if (data.startsWith("5:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) intervaloDistancia = ms;
      }
      else if (data.startsWith("6:")) {
         enviandoOrbita = (data.substring(2).toInt() == 1);
         if (enviandoOrbita) enviando = true;
      }
      else if (data.startsWith("7:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) intervaloOrbita = ms;
      }
      else if (data.startsWith("8:")) {
         enviandoTH = (data.substring(2).toInt() == 1);
         if (enviandoTH) enviando = true;
      }
      else if (data == "Corromper") {
         simularErrorChecksum = true;
      }
      else if (data.startsWith("MaxTemp:")) {
         tempMaximaLimite = data.substring(8).toFloat();
         contadorMediasAltas = 0;
      }
   }

   // Detección de pérdida de enlace -> activar Caja Negra y ahorro de energía (7 s)
   if (conectadoConTierra && (millis() - ultimoOkRecibido > tiempoMaximoSinOk)) {
      conectadoConTierra = false;
      if (!modoCajaNegra) {
         modoCajaNegra = true;
         intervaloEnvio = INTERVALO_OFFLINE_TH;
      }
   }

   // 2. Muestreo de Temperatura y Humedad (funciona tanto online como en Caja Negra)
   bool activoTH = (enviando && enviandoTH) || modoCajaNegra;
   if (activoTH && (millis() - ultimoEnvio >= intervaloEnvio)) {
      ultimoEnvio = millis();

      float h = dht.readHumidity();
      float t = dht.readTemperature();

      if (isnan(h) || isnan(t)) {
         alarma1Activa = true;
         if (!modoCajaNegra) enviarConChecksum("Alarma1");
      } else {
         if (alarma1Activa) {
            alarma1Activa = false;
            if (!modoCajaNegra) enviarConChecksum("Alarma1OFF");
         }

         if (modoCajaNegra) {
            registrarTHCajaNegra(t, h);
         } else {
            enviarConChecksum("1:" + String(t, 1) + ":" + String(h, 1));
         }

         if (MediaEnSatelite) {
            float mediaSatelite = actualizarYCalcularMedia(t);
            if (!modoCajaNegra) {
               enviarConChecksum("4:" + String(mediaSatelite, 2));
            }

            if (mediaSatelite > tempMaximaLimite) {
               contadorMediasAltas++;
               if (contadorMediasAltas >= 3) {
                  alarma3Activa = true;
                  if (!modoCajaNegra) enviarConChecksum("Alarma3");
               }
            } else {
               contadorMediasAltas = 0;
               if (alarma3Activa) {
                  alarma3Activa = false;
                  if (!modoCajaNegra) enviarConChecksum("Alarma3OFF");
               }
            }
         }
      }

      if (conectadoConTierra) {
         digitalWrite(ledVerdeSatelite, HIGH);
         tiempoEncendidoLed = millis();
         ledEncendido = true;
      }
   }

   // 3. Lectura de Distancia y movimiento del Radar (online o barrido de Caja Negra)
   bool activoRadar = (enviando && enviandoDistancia) || modoCajaNegra;
   if (activoRadar && (millis() - ultimoEnvioDistancia >= intervaloDistancia)) {
      ultimoEnvioDistancia = millis();

      float dist = leerDistancia();
      if (dist <= -2.0) {
         fallosHardwareRadar++;
         if (fallosHardwareRadar >= 3 && !alarma2Activa) {
            alarma2Activa = true;
            if (!modoCajaNegra) enviarConChecksum("Alarma2");
         }
      } else {
         fallosHardwareRadar = 0;
         if (alarma2Activa) {
            alarma2Activa = false;
            if (!modoCajaNegra) enviarConChecksum("Alarma2OFF");
         }

         if (modoCajaNegra) {
            registrarRadarCajaNegra(anguloServo, dist);
         } else {
            enviarConChecksum("2:" + String(dist, 1) + ":" + String(anguloServo));
         }
      }

      if (modoCajaNegra || modoRadar == MODO_AUTO) {
         anguloServo += pasoServo;
         if (anguloServo >= 180) {
            anguloServo = 180;
            pasoServo = -abs(pasoServo);
         } else if (anguloServo <= 0) {
            anguloServo = 0;
            pasoServo = abs(pasoServo);
         }
         moverServoSinEspasmos(anguloServo, 240);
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
            moverServoSinEspasmos(anguloServo, 240);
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
                  moverServoSinEspasmos(anguloServo, 240);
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
               moverServoSinEspasmos(anguloServo, 240);
            }
         }
      }
   }

   // 4. Envío periódico de posición orbital
   if ((enviando == true) && (enviandoOrbita == true) && !modoCajaNegra && (millis() - ultimoEnvioOrbita >= intervaloOrbita)) {
      ultimoEnvioOrbita = millis();
      enviarPosicionOrbital(ultimoEnvioOrbita);
   }

   // 5. Apagado no bloqueante del LED verde del satélite
   if ((ledEncendido == true) && (millis() - tiempoEncendidoLed >= intervaloParpadeoLed)) {
      digitalWrite(ledVerdeSatelite, LOW);
      ledEncendido = false;
   }
}