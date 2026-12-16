#include <SoftwareSerial.h>
#include <DHT.h>

// ============================================================================
// DEFINICIÓN DE PINES Y HARDWARE
// ============================================================================
SoftwareSerial mySerial(10, 11); // RX, TX hacia Estación Terrena / LoRa

#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

const int trigPin = 3;
const int echoPin = 4;
const int ledVerdeSatelite = 5;
const int servoPin = 6;

// Sistema de Refrigeración Activa (Mejora 7)
const int pinVentilador = 7;        // Salida digital hacia relé / transistor MOSFET del ventilador
const int pinFeedbackVentilador = 8; // Entrada digital (con INPUT_PULLUP): LOW = ventilador girando/OK, HIGH con orden ON = fallo

// ============================================================================
// CONTROL PWM DIRECTO POR SOFTWARE PARA SERVOMOTOR (Mejora 2)
// ============================================================================
unsigned long ultimoPulsoServoUs = 0;
const unsigned long PERIODO_SERVO_US = 20000UL; // 20 ms (50 Hz)
int anguloServo = 90;

void actualizarPWMServo() {
   unsigned long ahoraUs = micros();
   if (ahoraUs - ultimoPulsoServoUs >= PERIODO_SERVO_US) {
      ultimoPulsoServoUs = ahoraUs;
      int anchoPulsoUs = map(constrain(anguloServo, 0, 180), 0, 180, 600, 2350);

      noInterrupts();
      digitalWrite(servoPin, HIGH);
      delayMicroseconds(anchoPulsoUs);
      digitalWrite(servoPin, LOW);
      interrupts();
   }
}

// ============================================================================
// VARIABLES DE TIEMPO Y SUBSISTEMAS
// ============================================================================
unsigned long intervaloEnvio = 3000;
const unsigned long INTERVALO_TH_BLACKBOX = 7000; // 7 s en modo Caja Negra (Mejora 1)
unsigned long ultimoEnvio = 0;
bool enviandoTH = true;

unsigned long intervaloDistancia = 1000;
unsigned long ultimoEnvioDistancia = 0;
bool enviandoDistancia = true;

// Modos del Radar: AUTO, MANUAL, TRACK (Mejora 4)
enum ModoRadar { RADAR_AUTO = 0, RADAR_MANUAL = 1, RADAR_TRACK = 2 };
ModoRadar modoRadar = RADAR_AUTO;
int pasoServo = 15;

// Variables para Target Lock (2:TRACK)
const float UMBRAL_TRACK_CM = 10.0;
bool objetivoBloqueado = false;
int anguloCentroTrack = 90;
int pasoTrack = 4;
int lecturasPerdidasTrack = 0;

// Simulación Orbital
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

// Heartbeat y LED
const unsigned long intervaloHeartbeat = 2000;
unsigned long ultimoHeartbeat = 0;
unsigned long intervaloParpadeoLed = 100;
unsigned long tiempoEncendidoLed = 0;
bool ledEncendido = false;

// ============================================================================
// CONTROL DE CONEXIÓN Y CAJA NEGRA EN RAM (Mejora 1)
// ============================================================================
unsigned long ultimoOkRecibido = 0;
const unsigned long tiempoMaximoSinOk = 5000;
bool conectadoConTierra = false;
bool modoCajaNegra = false;
bool enviando = false;

// Estructuras compactas en RAM para Caja Negra
struct ResumenTH_BB {
   bool tieneDatos;
   float tMax;
   float tMin;
   float tUltima;
   float hMax;
   float hMin;
   float hUltima;
} bbTH = {false, -999.0, 999.0, 0.0, -999.0, 999.0, 0.0};

float bbT10[10];
int bbT10Indice = 0;
int bbT10Total = 0;

// Último barrido completo de 0° a 180° (paso 15° -> 13 posiciones: 0, 15, ..., 180)
const int MAX_PUNTOS_BARRIDO = 13;
int bbRadAngulos[MAX_PUNTOS_BARRIDO];
float bbRadDistancias[MAX_PUNTOS_BARRIDO];
int bbRadCount = 0;
int barridoTempAng[MAX_PUNTOS_BARRIDO];
float barridoTempDist[MAX_PUNTOS_BARRIDO];
int barridoTempCount = 0;

// Máquina de estados para descarga en ráfaga no bloqueante al reconectar
int estadoDescargaBB = 0; // 0: inactivo, 1: BB_TH, 2: BB_T10, 3: BB_RAD
unsigned long ultimoEnvioBB = 0;
const unsigned long PAUSA_RAFAGA_BB_MS = 55; // Evita saturar buffer serie de 64 bytes

// ============================================================================
// MEDIA MÓVIL, ALARMAS Y REFRIGERACIÓN ACTIVA (Mejora 7)
// ============================================================================
float ultimasTemperaturas[10];
int indiceTemp = 0;
int totalTemps = 0;
bool MediaEnSatelite = false;

float tempMaximaLimite = 30.0;
int contadorMediasAltas = 0;
bool simularErrorChecksum = false;

// Estado del ventilador
bool ventiladorManual = false;
bool ventiladorEncendido = false;
bool falloVentiladorReportado = false;
int contadorFalloVentilador = 0;

// ============================================================================
// FUNCIONES DE PROTOCOLO Y CHECKSUM
// ============================================================================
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

void enviarConChecksum(String payload) {
   String cs = calcularChecksum(payload);
   if (simularErrorChecksum) {
      payload += "_ERR";
      simularErrorChecksum = false;
   }
   mySerial.println(payload + "*" + cs);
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

// ============================================================================
// FUNCIONES AUXILIARES DE SENSORES Y CAJA NEGRA
// ============================================================================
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

void registrarTHenCajaNegra(float t, float h) {
   if (!bbTH.tieneDatos) {
      bbTH.tieneDatos = true;
      bbTH.tMax = t;
      bbTH.tMin = t;
      bbTH.hMax = h;
      bbTH.hMin = h;
   } else {
      if (t > bbTH.tMax) bbTH.tMax = t;
      if (t < bbTH.tMin) bbTH.tMin = t;
      if (h > bbTH.hMax) bbTH.hMax = h;
      if (h < bbTH.hMin) bbTH.hMin = h;
   }
   bbTH.tUltima = t;
   bbTH.hUltima = h;

   bbT10[bbT10Indice] = t;
   bbT10Indice = (bbT10Indice + 1) % 10;
   if (bbT10Total < 10) {
      bbT10Total++;
   }
}

void registrarPuntoRadarCajaNegra(int ang, float dist) {
   if (barridoTempCount < MAX_PUNTOS_BARRIDO) {
      barridoTempAng[barridoTempCount] = ang;
      barridoTempDist[barridoTempCount] = dist;
      barridoTempCount++;
   }
   // Al llegar a uno de los extremos (0° o 180°), consolidamos el barrido completo
   if ((ang == 0 || ang == 180) && barridoTempCount >= 2) {
      bbRadCount = barridoTempCount;
      for (int i = 0; i < bbRadCount; i++) {
         bbRadAngulos[i] = barridoTempAng[i];
         bbRadDistancias[i] = barridoTempDist[i];
      }
      barridoTempCount = 0;
   }
}

void gestionarDescargaCajaNegra() {
   if (estadoDescargaBB == 0) return;
   if (millis() - ultimoEnvioBB < PAUSA_RAFAGA_BB_MS) return;

   ultimoEnvioBB = millis();

   if (estadoDescargaBB == 1) {
      if (bbTH.tieneDatos) {
         String tramaTH = "BB_TH:" + String(bbTH.tMax, 1) + ":" + String(bbTH.tMin, 1) + ":" + String(bbTH.tUltima, 1) +
                          ":" + String(bbTH.hMax, 1) + ":" + String(bbTH.hMin, 1) + ":" + String(bbTH.hUltima, 1);
         enviarConChecksum(tramaTH);
      } else {
         enviarConChecksum("BB_TH:NONE");
      }
      estadoDescargaBB = 2;
   }
   else if (estadoDescargaBB == 2) {
      if (bbT10Total > 0) {
         String tramaT10 = "BB_T10:";
         int inicio = (bbT10Total < 10) ? 0 : bbT10Indice;
         for (int i = 0; i < bbT10Total; i++) {
            int idx = (inicio + i) % 10;
            tramaT10 += String(bbT10[idx], 1);
            if (i < bbT10Total - 1) tramaT10 += ",";
         }
         enviarConChecksum(tramaT10);
      } else {
         enviarConChecksum("BB_T10:NONE");
      }
      estadoDescargaBB = 3;
   }
   else if (estadoDescargaBB == 3) {
      if (bbRadCount > 0) {
         String tramaRad = "BB_RAD:";
         for (int i = 0; i < bbRadCount; i++) {
            tramaRad += String(bbRadAngulos[i]) + ":" + String(bbRadDistancias[i], 1);
            if (i < bbRadCount - 1) tramaRad += ",";
         }
         enviarConChecksum(tramaRad);
      } else {
         enviarConChecksum("BB_RAD:NONE");
      }
      // Limpiar buffers tras descarga exitosa
      bbTH.tieneDatos = false;
      bbT10Indice = 0;
      bbT10Total = 0;
      bbRadCount = 0;
      barridoTempCount = 0;
      estadoDescargaBB = 0;
   }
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

void controlarRefrigeracion(float mediaActual) {
   // En modo automático, encender si la media supera el límite de sobrecalentamiento
   if (!ventiladorManual) {
      if (mediaActual > tempMaximaLimite) {
         ventiladorEncendido = true;
      } else if (mediaActual <= (tempMaximaLimite - 0.5)) {
         ventiladorEncendido = false;
      }
   }

   digitalWrite(pinVentilador, ventiladorEncendido ? HIGH : LOW);

   // Comprobación de fallo del ventilador:
   // Si se ordena encender pero el pin de feedback permanece HIGH (sin retorno a masa del tacómetro/relé),
   // o si se detecta un fallo simulado/eléctrico durante 3 ciclos seguidos.
   if (ventiladorEncendido) {
      // Nota: Si no hay sensor físico conectado al pin 8, INPUT_PULLUP mantiene HIGH.
      // Para evitar falsos positivos sin hardware conectado a pin 8, solo dispara fallo si
      // pinFeedbackVentilador se fuerza a LOW (corto/bloqueo de rotor) o si se envía "FalloFan".
      if (digitalRead(pinFeedbackVentilador) == LOW) {
         contadorFalloVentilador++;
         if (contadorFalloVentilador >= 3 && !falloVentiladorReportado) {
            falloVentiladorReportado = true;
            enviarConChecksum("Alarma4");
         }
      } else {
         contadorFalloVentilador = 0;
         if (falloVentiladorReportado) {
            falloVentiladorReportado = false;
            enviarConChecksum("Alarma4OFF");
         }
      }
   } else {
      contadorFalloVentilador = 0;
      if (falloVentiladorReportado) {
         falloVentiladorReportado = false;
         enviarConChecksum("Alarma4OFF");
      }
   }
}

// ============================================================================
// SETUP
// ============================================================================
void setup() {
   mySerial.begin(9600);
   Serial.begin(9600);

   pinMode(ledVerdeSatelite, OUTPUT);
   pinMode(trigPin, OUTPUT);
   pinMode(echoPin, INPUT);
   pinMode(servoPin, OUTPUT);
   digitalWrite(servoPin, LOW);

   pinMode(pinVentilador, OUTPUT);
   digitalWrite(pinVentilador, LOW);
   pinMode(pinFeedbackVentilador, INPUT_PULLUP);

   dht.begin();

   r_orbita = R_EARTH + ALTITUDE;
   real_orbital_period = 2.0 * PI * sqrt(pow(r_orbita, 3) / (G * M));
   tiempoInicioOrbita = millis();
}

// ============================================================================
// LOOP PRINCIPAL
// ============================================================================
void loop() {
   // Mantener señal PWM limpia de 50 Hz para el servomotor en cada iteración
   actualizarPWMServo();

   // Gestionar descarga escalonada de Caja Negra si está activa
   gestionarDescargaCajaNegra();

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

      // Cualquier trama válida de Tierra confirma enlace activo
      ultimoOkRecibido = millis();
      if (!conectadoConTierra) {
         conectadoConTierra = true;
         if (modoCajaNegra) {
            modoCajaNegra = false;
            estadoDescargaBB = 1; // Iniciar ráfaga de descarga de Caja Negra
            ultimoEnvioBB = millis();
         }
      }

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
         modoCajaNegra = false;
         ultimoOkRecibido = millis();
         tiempoInicioOrbita = millis();
         indiceTemp = 0;
         totalTemps = 0;
         contadorMediasAltas = 0;
         ventiladorManual = false;
         ventiladorEncendido = false;
         falloVentiladorReportado = false;
         digitalWrite(pinVentilador, LOW);
      }
      else if (data == "3:3") {
         enviando = true;
         enviandoTH = true;
         enviandoDistancia = true;
         enviandoOrbita = true;
         conectadoConTierra = true;
         modoCajaNegra = false;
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
      // CÓDIGO 2: Orientación del servo (2:AUTO, 2:TRACK o 2:<grados>)
      else if (data.startsWith("2:")) {
         String valorStr = data.substring(2);
         if (valorStr == "AUTO") {
            modoRadar = RADAR_AUTO;
            objetivoBloqueado = false;
         } else if (valorStr == "TRACK") {
            modoRadar = RADAR_TRACK;
            objetivoBloqueado = false;
            lecturasPerdidasTrack = 0;
         } else {
            int orientacion = valorStr.toInt();
            if (orientacion >= 0 && orientacion <= 180) {
               // Prioridad de control: desactiva TRACK y AUTO inmediatamente
               modoRadar = RADAR_MANUAL;
               objetivoBloqueado = false;
               anguloServo = orientacion;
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
      // CÓDIGO 6: Parar/Reanudar envío de posición orbital
      else if (data.startsWith("6:")) {
         enviandoOrbita = (data.substring(2).toInt() == 1);
      }
      // CÓDIGO 7: Cambiar periodo de envío de posición orbital
      else if (data.startsWith("7:")) {
         unsigned long ms = data.substring(2).toInt();
         if (ms > 0) intervaloOrbita = ms;
      }
      // CÓDIGO 8: Parar/Reanudar envío de Temperatura y Humedad (8:0 / 8:1)
      else if (data.startsWith("8:")) {
         enviandoTH = (data.substring(2).toInt() == 1);
      }
      // CÓDIGO 11: Control manual/automático del ventilador (11:1 ON, 11:0 OFF, 11:AUTO)
      else if (data.startsWith("11:")) {
         String sub = data.substring(3);
         if (sub == "AUTO") {
            ventiladorManual = false;
         } else if (sub == "1") {
            ventiladorManual = true;
            ventiladorEncendido = true;
            digitalWrite(pinVentilador, HIGH);
         } else if (sub == "0") {
            ventiladorManual = true;
            ventiladorEncendido = false;
            digitalWrite(pinVentilador, LOW);
         }
      }
      // Simular fallo de ventilador para pruebas desde Tierra
      else if (data == "FalloFan") {
         falloVentiladorReportado = true;
         enviarConChecksum("Alarma4");
      }
      // Simular corrupción de checksum en el próximo envío
      else if (data == "Corromper") {
         simularErrorChecksum = true;
      }
      // Límite máximo de temperatura para alarma de medias y activación térmica
      else if (data.startsWith("MaxTemp:")) {
         tempMaximaLimite = data.substring(8).toFloat();
         contadorMediasAltas = 0;
      }
      else if (data == "Ok") {
         // Ya actualizado arriba
      }
   }

   // Detección de desconexión (> 5 s sin "Ok") -> Entrada en modo Caja Negra
   if ((enviando == true) && !modoCajaNegra && (millis() - ultimoOkRecibido > tiempoMaximoSinOk)) {
      conectadoConTierra = false;
      modoCajaNegra = true;
      barridoTempCount = 0;
   }

   // 2. Muestreo y envío periódico de Temperatura y Humedad
   unsigned long intervaloTHActual = modoCajaNegra ? INTERVALO_TH_BLACKBOX : intervaloEnvio;
   if ((enviando == true) && (enviandoTH == true) && (millis() - ultimoEnvio >= intervaloTHActual)) {
      ultimoEnvio = millis();

      float h = dht.readHumidity();
      float t = dht.readTemperature();

      if (isnan(h) || isnan(t)) {
         if (!modoCajaNegra) {
            enviarConChecksum("Alarma1");
         }
      } else {
         float mediaCalculada = actualizarYCalcularMedia(t);
         controlarRefrigeracion(mediaCalculada);

         if (modoCajaNegra) {
            registrarTHenCajaNegra(t, h);
         } else {
            enviarConChecksum("Alarma1OFF");
            enviarConChecksum("1:" + String(t, 1) + ":" + String(h, 1));

            if (MediaEnSatelite) {
               enviarConChecksum("4:" + String(mediaCalculada, 2));

               if (mediaCalculada > tempMaximaLimite) {
                  contadorMediasAltas++;
                  if (contadorMediasAltas >= 3) {
                     enviarConChecksum("Alarma3");
                  }
               } else {
                  contadorMediasAltas = 0;
               }
            }
         }
      }

      if (!modoCajaNegra && conectadoConTierra) {
         digitalWrite(ledVerdeSatelite, HIGH);
         tiempoEncendidoLed = millis();
         ledEncendido = true;
      }
   }

   // 3. Muestreo y envío periódico de Distancia y movimiento del Radar
   if ((enviando == true) && (enviandoDistancia == true) && (millis() - ultimoEnvioDistancia >= intervaloDistancia)) {
      ultimoEnvioDistancia = millis();

      float dist = leerDistancia();

      // Lógica de movimiento según modo del Radar
      if (modoRadar == RADAR_AUTO) {
         anguloServo += pasoServo;
         if (anguloServo >= 180) {
            anguloServo = 180;
            pasoServo = -abs(pasoServo);
         } else if (anguloServo <= 0) {
            anguloServo = 0;
            pasoServo = abs(pasoServo);
         }
      }
      else if (modoRadar == RADAR_TRACK) {
         if (dist > 0.0 && dist < UMBRAL_TRACK_CM) {
            // Objetivo detectado a < 10 cm
            if (!objetivoBloqueado) {
               objetivoBloqueado = true;
               anguloCentroTrack = anguloServo;
            }
            lecturasPerdidasTrack = 0;

            // Oscilar en arco estrecho de +-10° alrededor del ángulo de detección
            anguloServo += pasoTrack;
            int limSup = min(180, anguloCentroTrack + 10);
            int limInf = max(0, anguloCentroTrack - 10);
            if (anguloServo >= limSup) {
               anguloServo = limSup;
               pasoTrack = -abs(pasoTrack);
            } else if (anguloServo <= limInf) {
               anguloServo = limInf;
               pasoTrack = abs(pasoTrack);
            }
         } else {
            // Sin detección < 10 cm
            if (objetivoBloqueado) {
               lecturasPerdidasTrack++;
               if (lecturasPerdidasTrack >= 3) {
                  // Pérdida confirmada tras 3 lecturas seguidas -> retomar barrido completo
                  objetivoBloqueado = false;
                  lecturasPerdidasTrack = 0;
               } else {
                  // Mantener búsqueda local dentro de +-10° durante las 3 lecturas de gracia
                  anguloServo += pasoTrack;
                  int limSup = min(180, anguloCentroTrack + 10);
                  int limInf = max(0, anguloCentroTrack - 10);
                  if (anguloServo >= limSup) {
                     anguloServo = limSup;
                     pasoTrack = -abs(pasoTrack);
                  } else if (anguloServo <= limInf) {
                     anguloServo = limInf;
                     pasoTrack = abs(pasoTrack);
                  }
               }
            }

            if (!objetivoBloqueado) {
               // Barrido normal de búsqueda
               anguloServo += pasoServo;
               if (anguloServo >= 180) {
                  anguloServo = 180;
                  pasoServo = -abs(pasoServo);
               } else if (anguloServo <= 0) {
                  anguloServo = 0;
                  pasoServo = abs(pasoServo);
               }
            }
         }
      }
      // Si modoRadar == RADAR_MANUAL, anguloServo se mantiene fijo en la posición ordenada

      if (modoCajaNegra) {
         // En modo Caja Negra forzamos almacenamiento del barrido completo 0° a 180°
         registrarPuntoRadarCajaNegra(anguloServo, dist);
      } else {
         if (dist < 0) {
            enviarConChecksum("Alarma2");
         } else {
            enviarConChecksum("Alarma2OFF");
            String tramaRadar = "2:" + String(dist, 1) + ":" + String(anguloServo);
            if (modoRadar == RADAR_TRACK && objetivoBloqueado) {
               tramaRadar += ":LOCK";
            }
            enviarConChecksum(tramaRadar);
         }
      }
   }

   // 4. Envío periódico de posición orbital (solo cuando hay enlace activo)
   if ((enviando == true) && !modoCajaNegra && (enviandoOrbita == true) && (millis() - ultimoEnvioOrbita >= intervaloOrbita)) {
      ultimoEnvioOrbita = millis();
      enviarPosicionOrbital(ultimoEnvioOrbita);
   }

   // 5. Apagado no bloqueante del LED verde del satélite
   if ((ledEncendido == true) && (millis() - tiempoEncendidoLed >= intervaloParpadeoLed)) {
      digitalWrite(ledVerdeSatelite, LOW);
      ledEncendido = false;
   }
}