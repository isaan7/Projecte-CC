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

// Tiempos Distancia y Radar
unsigned long intervaloDistancia = 1000;
unsigned long ultimoEnvioDistancia = 0;
bool enviandoDistancia = true;
bool modoBarrido = true;
int anguloServo = 90;
int pasoServo = 15;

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

// Tiempo de parpadeo LED
unsigned long intervaloParpadeoLed = 100;
unsigned long tiempoEncendidoLed = 0;
bool ledEncendido = false;

// Control de conexión con Tierra
unsigned long ultimoOkRecibido = 0;
const unsigned long tiempoMaximoSinOk = 5000;
bool conectadoConTierra = false;

// Variable para controlar si el satélite debe enviar datos o no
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

// Calcula el checksum de 1 byte (suma de caracteres % 256) en formato Hexadecimal de 2 dígitos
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

// Envía un mensaje con checksum: "mensaje*CS"
void enviarConChecksum(String payload) {
   String cs = calcularChecksum(payload);
   // Si el usuario activó la prueba de error, alteramos el mensaje después de calcular el checksum
   if (simularErrorChecksum) {
      payload += "_ERR";
      simularErrorChecksum = false;
   }
   mySerial.println(payload + "*" + cs);
}

// Verifica si una trama recibida tiene checksum válido y devuelve el payload limpio (o "" si es corrupta)
String verificarYExtraer(String trama) {
   int posAsterisco = trama.lastIndexOf('*');
   if (posAsterisco == -1) return "";
   String payload = trama.substring(0, posAsterisco);
   String csRecibido = trama.substring(posAsterisco + 1);
   csRecibido.toUpperCase();
   if (calcularChecksum(payload) == csRecibido) {
      return payload;
   }
   return ""; // Mensaje corrupto descartado
}

// Añadimos las temperaturas al vector circular y calculamos su media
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

// Lee la distancia con HC-SR04 en cm, en caso de error devuelve -1.0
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

// Calcula y envía la posición orbital simulada
void enviarPosicionOrbital(unsigned long currentMillis) {
   double time_s = ((currentMillis - tiempoInicioOrbita) / 1000.0) * TIME_COMPRESSION;
   double angle = 2.0 * PI * (time_s / real_orbital_period);
   double x = r_orbita * cos(angle);
   double y = r_orbita * sin(angle);
   double z = 0.0;

   String msg = "7:" + String(x, 1) + ":" + String(y, 1) + ":" + String(z, 1);
   enviarConChecksum(msg);
}

void setup(){
   mySerial.begin(9600);
   Serial.begin(9600);
   pinMode(ledVerdeSatelite, OUTPUT);
   pinMode(trigPin, OUTPUT);
   pinMode(echoPin, INPUT);
   
   radarServo.attach(servoPin);
   radarServo.write(anguloServo);
   dht.begin();

   // Inicialización parámetros orbitales
   r_orbita = R_EARTH + ALTITUDE;
   real_orbital_period = 2.0 * PI * sqrt(pow(r_orbita, 3) / (G * M));
   tiempoInicioOrbita = millis();
} 

void loop() {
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

      // CALCULAR MEDIAS (Dónde se calculan)
      if (data == "MediaSatelite") {
         MediaEnSatelite = true;
         contadorMediasAltas = 0;
      }
      else if (data == "MediaTierra") {
         MediaEnSatelite = false;
         contadorMediasAltas = 0;
      }
      // BOTONES INICIO / PARAR / REANUDAR
      else if (data == "Inicio") {
         enviando = true;
         enviandoDistancia = true;
         enviandoOrbita = true;
         conectadoConTierra = true;
         ultimoOkRecibido = millis();
         tiempoInicioOrbita = millis();
         indiceTemp = 0;
         totalTemps = 0;
         contadorMediasAltas = 0;
      }
      else if (data == "3:3") {
         enviando = true;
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
      // CÓDIGO 2: Orientación del servo (manual en grados o modo Barrido)
      else if (data.startsWith("2:")) {
         String valorStr = data.substring(2);
         if (valorStr == "AUTO") {
            modoBarrido = true;
         } else {
            int orientacion = valorStr.toInt();
            if (orientacion >= 0 && orientacion <= 180) {
               modoBarrido = false;
               anguloServo = orientacion;
               radarServo.write(anguloServo);
            }
         }
      }
      // CÓDIGO 4: Parar/Reanudar envío de distancia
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
   if ((enviando == true) && (millis() - ultimoEnvio >= intervaloEnvio)) {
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

      if (modoBarrido) {
         anguloServo += pasoServo;
         if (anguloServo >= 180) {
            anguloServo = 180;
            pasoServo = -pasoServo;
         } else if (anguloServo <= 0) {
            anguloServo = 0;
            pasoServo = -pasoServo;
         }
         radarServo.write(anguloServo);
      }

      float dist = leerDistancia();
      if (dist < 0) {
         enviarConChecksum("Alarma2");
      } else {
         enviarConChecksum("Alarma2OFF");
         enviarConChecksum("2:" + String(dist, 1) + ":" + String(anguloServo));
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