const int servoPin = 6;
unsigned long ultimoPulsoServoUs = 0;
const unsigned long PERIODO_SERVO_US = 20000UL;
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

void setup() {
  Serial.begin(9600);
  pinMode(servoPin, OUTPUT);
  digitalWrite(servoPin, LOW);
  Serial.println("=== TEST UNITARIO: SERVO PWM SOFTWARE (PIN 6) ===");
}

void loop() {
  static unsigned long ultimoCambio = 0;
  static int estado = 0;

  actualizarPWMServo();

  if (millis() - ultimoCambio >= 2500) {
    ultimoCambio = millis();
    if (estado == 0) { anguloServo = 0;   Serial.println("Posición: 0°"); }
    if (estado == 1) { anguloServo = 90;  Serial.println("Posición: 90°"); }
    if (estado == 2) { anguloServo = 180; Serial.println("Posición: 180°"); }
    estado = (estado + 1) % 3;
  }
}
