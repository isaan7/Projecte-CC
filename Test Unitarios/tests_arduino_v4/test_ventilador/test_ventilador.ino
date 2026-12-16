const int pinVentilador = 7;

void setup() {
  Serial.begin(9600);
  pinMode(pinVentilador, OUTPUT);
  digitalWrite(pinVentilador, LOW);
  Serial.println("=== TEST UNITARIO: MOTOR VENTILADOR (PIN 7) ===");
}

void loop() {
  Serial.println("[TEST] Pin 7 -> HIGH (Encendido si es Active HIGH)");
  digitalWrite(pinVentilador, HIGH);
  delay(4000);

  Serial.println("[TEST] Pin 7 -> LOW (Apagado si es Active HIGH)");
  digitalWrite(pinVentilador, LOW);
  delay(4000);
}
