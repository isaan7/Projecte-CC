/* [V3] PROTOCOLO DE APLICACION CON CHECKSUM (*CS)
   Todos los mensajes tienen el formato "codigo*CS" o "codigo:datos*CS" + '\n'.

   Tierra -> Satelite (ordenes)
     1            Iniciar / Resetear sistema
     2 / 3        Pausar / Reanudar temperatura y humedad (T/H)
     4 / 5        Pausar / Reanudar distancia
     6:ms         Nuevo periodo de T/H, en milisegundos        (ejemplo: 6:5000)
     7:ms         Nuevo periodo de distancia, en milisegundos  (ejemplo: 7:500)
     8            Modo barrido (el servo va y viene sin parar)
     9:angulo     Apuntar a un angulo fijo, de 0 a 180         (ejemplo: 9:90)
     10:1 / 10:0  La media se calcula en el satelite / en tierra
     11:1 / 11:0  Reanudar / Pausar envio de posicion orbital [V3]
     12:ms        Nuevo periodo de posicion orbital (ms)       [V3]
     13           Simular corrupcion de checksum en el siguiente envio [V3]

   Satelite -> Tierra
     1:T:H          Temperatura y humedad                      (ejemplo: 1:23.50:45.00)
     2:s:angulo:d   Distancia d (cm) del sensor s (1 o 2)
     3:media        Media de las 10 ultimas temperaturas
     4              Fallo del sensor de T/H
     5:s            Fallo del sensor de distancia s (1 o 2)
     7              Latido (el satelite sigue vivo)
     8:X:Y:Z        Posicion orbital 2D en metros              [V3]

   Arduino de tierra -> Python
     6              Fallo de comunicacion con el satelite
     9              Trama corrupta descartada por checksum en Tierra [V3]
*/
#include <DHT.h>
#include <SoftwareSerial.h>
#include <Servo.h>
SoftwareSerial mySerial(10, 11); // RX, TX
#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

const int led = 7; // LED en el pin 7 (verde)
bool stateled = LOW;
bool enviarDatos = false;
long ultimoEnvio = 0;
long intervalo = 3000;
long inicioLed = 0;
bool iniciado = false;
const long intervalolatido = 2000;
long ultimolatido = 0;

// Variables para la alarma del sensor de humedad y temperatura
bool esperandoTimeout = false;
long nextTimeoutHT;

// Variables para los dos sensores de distancia (montados de espaldas sobre el servo)
const int trigPin1 = 5;
const int echoPin1 = 6;
const int trigPin2 = 3;
const int echoPin2 = 4;
const int servoPin = 9;
Servo servo;
bool enviarDistancia = false;
long ultimaDistancia = 0;
long intervaloDistancia = 200;
int angulo = 0;
int paso = 5;
bool barrido = true;

// Alarma de los sensores de distancia
bool esperandoTimeoutD1 = false;
long nextTimeoutD1;
bool esperandoTimeoutD2 = false;
long nextTimeoutD2;

// Cola circular con las ultimas 10 temperaturas
float cola[10];
int posicion = 0;
int cantidad = 0;
bool mediaEnSatelite = false;

// [V3] Variables para la simulacion orbital ecuatorial (400 km altura, compresion x90)
const double G = 6.67430e-11;
const double M = 5.97219e24;
const double R_EARTH = 6371000.0;
const double ALTITUDE = 400000.0;
const double TIME_COMPRESSION = 90.0;
double r_orbita;
double real_orbital_period;
bool enviarOrbita = false;
unsigned long ultimaOrbita = 0;
unsigned long intervaloOrbita = 1000;
unsigned long tiempoInicioOrbita = 0;

// [V3] Bandera para probar el fallo de Checksum
bool simularErrorChecksum = false;

// [V3] Calcula checksum de 1 byte en hexadecimal (2 digitos)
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

// [V3] Envia un mensaje a Tierra con *CHECKSUM
void enviarConChecksum(String payload) {
  String cs = calcularChecksum(payload);
  if (simularErrorChecksum) {
    payload += "_ERR"; // Corrompe el mensaje tras calcular su checksum
    simularErrorChecksum = false;
  }
  mySerial.println(payload + "*" + cs);
}

// [V3] Verifica checksum y devuelve el mensaje limpio o "" si es corrupto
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

float medirDistancia(int trig, int echo) {
  digitalWrite(trig, LOW);
  delayMicroseconds(2);
  digitalWrite(trig, HIGH);
  delayMicroseconds(10);
  digitalWrite(trig, LOW);
  long duracion = pulseIn(echo, HIGH, 40000);
  if (duracion == 0) {
    if (digitalRead(echo) == HIGH) {
      return 999;
    }
    return -1;
  }
  return duracion * 0.0343 / 2;
}

void moverServo(int grados, int espera) {
  servo.attach(servoPin);
  servo.write(grados);
  delay(espera);
  servo.detach();
}

// [V3] Calcula y envia la posicion orbital (X, Y, Z)
void enviarPosicionOrbital(unsigned long currentMillis) {
  double time_s = ((currentMillis - tiempoInicioOrbita) / 1000.0) * TIME_COMPRESSION;
  double angle = 2.0 * PI * (time_s / real_orbital_period);
  double x = r_orbita * cos(angle);
  double y = r_orbita * sin(angle);
  double z = 0.0;
  String msg = "8:" + String(x, 1) + ":" + String(y, 1) + ":" + String(z, 1);
  enviarConChecksum(msg);
}

void setup() {
  Serial.begin(9600);
  mySerial.begin(9600);
  dht.begin();
  pinMode(led, OUTPUT);
  pinMode(trigPin1, OUTPUT);
  pinMode(echoPin1, INPUT);
  pinMode(trigPin2, OUTPUT);
  pinMode(echoPin2, INPUT);
  moverServo(angulo, 500);

  // [V3] Inicializacion de constantes orbitales
  r_orbita = R_EARTH + ALTITUDE;
  real_orbital_period = 2.0 * PI * sqrt(pow(r_orbita, 3) / (G * M));
  tiempoInicioOrbita = millis();
}

void loop() {
  // Enviamos el latido con checksum
  if (millis() - ultimolatido >= intervalolatido) {
    ultimolatido = millis();
    enviarConChecksum("7");
  }

  // Recibe ordenes de tierra con verificacion de checksum
  if (mySerial.available()) {
    String rawOrden = mySerial.readStringUntil('\n');
    rawOrden.trim();

    String orden = verificarYExtraer(rawOrden);
    if (orden == "") {
      Serial.print("Orden corrupta descartada: ");
      Serial.println(rawOrden);
      return;
    }

    int codigo = orden.toInt();
    long valor = 0;
    int separador = orden.indexOf(':');
    if (separador != -1) {
      valor = orden.substring(separador + 1).toInt();
    }

    if (codigo == 1) {                       // [V3] Iniciar o Resetear sistema
      iniciado = true;
      enviarDatos = true;
      enviarDistancia = true;
      enviarOrbita = true;
      posicion = 0;
      cantidad = 0;
      tiempoInicioOrbita = millis();
      ultimoEnvio = millis() - intervalo;
    } else if (codigo == 2 && iniciado) {    // Pausar T/H
      enviarDatos = false;
    } else if (codigo == 3 && iniciado) {    // Reanudar T/H
      enviarDatos = true;
      ultimoEnvio = millis() - intervalo;
    } else if (codigo == 4 && iniciado) {    // Pausar distancia
      enviarDistancia = false;
      esperandoTimeoutD1 = false;
      esperandoTimeoutD2 = false;
    } else if (codigo == 5 && iniciado) {    // Reanudar distancia
      enviarDistancia = true;
    } else if (codigo == 6 && valor >= 1000) { // Periodo T/H
      intervalo = valor;
    } else if (codigo == 7 && valor >= 150) {  // Periodo distancia
      intervaloDistancia = valor;
    } else if (codigo == 8) {                // Modo barrido
      barrido = true;
    } else if (codigo == 9 && valor >= 0 && valor <= 180) { // Apuntar a angulo fijo
      barrido = false;
      angulo = valor;
      moverServo(angulo, 500);
    } else if (codigo == 10) {               // Donde se calcula la media
      mediaEnSatelite = (valor == 1);
    } else if (codigo == 11 && iniciado) {   // [V3] Reanudar (1) / Pausar (0) orbita
      enviarOrbita = (valor == 1);
    } else if (codigo == 12 && valor >= 200) { // [V3] Nuevo periodo de orbita
      intervaloOrbita = valor;
    } else if (codigo == 13) {               // [V3] Simular error checksum
      simularErrorChecksum = true;
    }
  }

  // Enviar datos T/H cada "intervalo"
  if (iniciado && millis() - ultimoEnvio >= intervalo) {
    ultimoEnvio = millis();
    float h = dht.readHumidity();
    float t = dht.readTemperature();

    if (isnan(h) || isnan(t)) {
      if (!esperandoTimeout) {
        esperandoTimeout = true;
        nextTimeoutHT = millis() + 5000;
      }
    } else {
      esperandoTimeout = false;
      if (enviarDatos) {
        enviarConChecksum("1:" + String(t, 2) + ":" + String(h, 2));

        cola[posicion] = t;
        posicion = (posicion + 1) % 10;
        if (cantidad < 10) {
          cantidad++;
        }
        if (mediaEnSatelite) {
          float suma = 0;
          for (int i = 0; i < cantidad; i++) {
            suma += cola[i];
          }
          enviarConChecksum("3:" + String(suma / cantidad, 2));
        }

        digitalWrite(led, HIGH);
        stateled = HIGH;
        inicioLed = millis();
      }
    }
  }

  if (stateled && millis() - inicioLed >= 200) {
    digitalWrite(led, LOW);
    stateled = LOW;
  }

  if (esperandoTimeout && (millis() >= nextTimeoutHT)) {
    enviarConChecksum("4");
    nextTimeoutHT = millis() + 4000;
  }

  // Sensores de distancia
  if (iniciado && enviarDistancia && millis() - ultimaDistancia >= intervaloDistancia) {
    ultimaDistancia = millis();

    float d1 = medirDistancia(trigPin1, echoPin1);
    if (d1 < 0) {
      if (!esperandoTimeoutD1) {
        esperandoTimeoutD1 = true;
        nextTimeoutD1 = millis() + 1000;
      }
    } else {
      esperandoTimeoutD1 = false;
      enviarConChecksum("2:1:" + String(angulo) + ":" + String(d1, 2));
    }

    float d2 = medirDistancia(trigPin2, echoPin2);
    if (d2 < 0) {
      if (!esperandoTimeoutD2) {
        esperandoTimeoutD2 = true;
        nextTimeoutD2 = millis() + 1000;
      }
    } else {
      esperandoTimeoutD2 = false;
      enviarConChecksum("2:2:" + String(angulo + 180) + ":" + String(d2, 2));
    }

    if (barrido) {
      angulo = angulo + paso;
      if (angulo >= 180) {
        angulo = 180;
        paso = -5;
      }
      if (angulo <= 0) {
        angulo = 0;
        paso = 5;
      }
      moverServo(angulo, 150);
    }
  }

  if (esperandoTimeoutD1 && (millis() >= nextTimeoutD1)) {
    enviarConChecksum("5:1");
    nextTimeoutD1 = millis() + 2000;
  }
  if (esperandoTimeoutD2 && (millis() >= nextTimeoutD2)) {
    enviarConChecksum("5:2");
    nextTimeoutD2 = millis() + 2000;
  }

  // [V3] Envio periodico de posicion orbital
  if (iniciado && enviarOrbita && millis() - ultimaOrbita >= intervaloOrbita) {
    ultimaOrbita = millis();
    enviarPosicionOrbital(ultimaOrbita);
  }
}