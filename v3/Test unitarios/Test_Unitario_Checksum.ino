// Test Unitario: Protocolo Checksum (Versión 3)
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
   while (!Serial);

   Serial.println("=== INICIANDO TEST UNITARIO DE CHECKSUM (ARDUINO) ===");
   int pasados = 0;

   // Caso 1: Mensaje válido de temperatura y humedad
   String msg1 = "1:24.5:50.0";
   String trama1 = msg1 + "*" + calcularChecksum(msg1);
   if (verificarYExtraer(trama1) == msg1) {
      Serial.println("[PASS] Caso 1: Trama valida aceptada (" + trama1 + ")");
      pasados++;
   } else {
      Serial.println("[FAIL] Caso 1: Fallo al validar trama correcta");
   }

   // Caso 2: Mensaje corrupto (un digito cambiado tras calcular CS)
   String tramaCorrupta = "1:94.5:50.0*" + calcularChecksum(msg1);
   if (verificarYExtraer(tramaCorrupta) == "") {
      Serial.println("[PASS] Caso 2: Trama corrupta rechazada correctamente");
      pasados++;
   } else {
      Serial.println("[FAIL] Caso 2: Se acepto una trama corrupta");
   }

   // Caso 3: Trama sin delimitador '*'
   if (verificarYExtraer("1:24.5:50.0") == "") {
      Serial.println("[PASS] Caso 3: Trama sin checksum rechazada");
      pasados++;
   } else {
      Serial.println("[FAIL] Caso 3: Se acepto trama sin '*'");
   }

   Serial.print("Resultado final: "); Serial.print(pasados); Serial.println("/3 tests superados.");
}

void loop() {}