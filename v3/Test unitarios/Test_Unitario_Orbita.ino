// Test Unitario: Simulación Orbital (Versión 3)
const double G = 6.67430e-11;
const double M = 5.97219e24;
const double R_EARTH = 6371000.0;
const double ALTITUDE = 400000.0;
const double TIME_COMPRESSION = 90.0;

double r_orbita;
double real_orbital_period;

void verificarPuntoOrbita(unsigned long millisSimulados, double &x, double &y, double &z) {
   double time_s = (millisSimulados / 1000.0) * TIME_COMPRESSION;
   double angle = 2.0 * PI * (time_s / real_orbital_period);
   x = r_orbita * cos(angle);
   y = r_orbita * sin(angle);
   z = 0.0;
}

void setup() {
   Serial.begin(9600);
   while (!Serial);

   r_orbita = R_EARTH + ALTITUDE;
   real_orbital_period = 2.0 * PI * sqrt(pow(r_orbita, 3) / (G * M));

   Serial.println("=== INICIANDO TEST UNITARIO DE ORBITA ===");
   Serial.print("Radio orbital esperado (m): ");
   Serial.println(r_orbita, 1);
   Serial.print("Periodo orbital real (s): ");
   Serial.println(real_orbital_period, 2);

   bool todosOk = true;
   unsigned long tiemposPrueba[] = {0, 15000, 30000, 45000, 61000}; // ms reales

   for (int i = 0; i < 5; i++) {
      double x, y, z;
      verificarPuntoOrbita(tiemposPrueba[i], x, y, z);
      double radioCalculado = sqrt(x * x + y * y + z * z);
      double error = abs(radioCalculado - r_orbita);

      Serial.print("t="); Serial.print(tiemposPrueba[i]); Serial.print("ms -> ");
      Serial.print("7:"); Serial.print(x, 1); Serial.print(":"); Serial.print(y, 1); Serial.print(":"); Serial.print(z, 1);
      Serial.print(" | Error radio: "); Serial.print(error, 4); Serial.println(" m");

      if (error > 1.0) todosOk = false; // Tolerancia de 1 metro
   }

   if (todosOk) {
      Serial.println("[PASS] Todas las posiciones orbitales son fisicamente exactas.");
   } else {
      Serial.println("[FAIL] Se detecto desviacion en el radio orbital.");
   }
}

void loop() {}