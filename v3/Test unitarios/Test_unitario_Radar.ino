#include <Servo.h>

Servo radarServo;
const int trigPin = 3;
const int echoPin = 4;
const int servoPin = 6;

void setup() {
  Serial.begin(9600);
  pinMode(trigPin, OUTPUT);
  pinMode(echoPin, INPUT);
  radarServo.attach(servoPin);
  Serial.println("=== TEST UNITARIO RADAR INICIADO ===");
}

long medirDistancia() {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);

  // Timeout de 25000 us (~4 metros máximo) para no bloquear el programa
  long duracion = pulseIn(echoPin, HIGH, 25000);
  if (duracion == 0) return -1; // Indica error o fuera de rango
  return duracion * 0.034 / 2;
}

void loop() {
  for (int ang = 0; ang <= 180; ang += 15) {
    radarServo.write(ang);
    delay(250);
    long dist = medirDistancia();
    Serial.print("Angulo: "); Serial.print(ang);
    Serial.print(" deg | Distancia: ");
    if (dist == -1) Serial.println("ERROR / SIN ECO");
    else { Serial.print(dist); Serial.println(" cm"); }
  }
}