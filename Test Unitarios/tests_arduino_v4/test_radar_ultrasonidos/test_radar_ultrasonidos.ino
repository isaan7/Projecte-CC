const int trigPin = 3;
const int echoPin = 4;

void setup() {
  Serial.begin(9600);
  pinMode(trigPin, OUTPUT);
  pinMode(echoPin, INPUT);
  Serial.println("=== TEST UNITARIO: ULTRASONIDOS HC-SR04 (PINS 3 y 4) ===");
}

void loop() {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);

  long duracion = pulseIn(echoPin, HIGH, 30000);
  if (duracion == 0) {
    Serial.println("[WARN] Sin eco (fuera de rango o desconectado)");
  } else {
    float dist = duracion * 0.0343 / 2.0;
    Serial.print("[OK] Distancia: ");
    Serial.print(dist, 1);
    Serial.println(dist < 10.0 ? " cm -> [OBJETIVO EN RANGO TRACK < 10 cm]" : " cm");
  }
  delay(500);
}
