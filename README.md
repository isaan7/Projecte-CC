## 📌 Estado de la Versión 3 (V3)

### 🔍 Pendiente de revisión
* **Revisión de comentarios en el código:** Repasar y limpiar/unificar los comentarios tanto en los `.ino` (Satélite y Tierra) como en `interfaz.py` para que coincidan con la estructura final y el protocolo actualizado.
* **Verificación funcional completa:** Comprobar en banco de pruebas cada comando, alarma, desconexión y registro en `eventos_satelite.txt`.

### ✅ Novedades implementadas en V3
* **Barra superior de estado (Semáforo) e indicador de Latido (`Heartbeat`):**
  * Cuadro parpadeante arriba a la izquierda (`♥ LATIDO`) que se ilumina cada vez que se recibe el latido periódico del satélite (`código 9`).
  * Indicadores individuales en tiempo real para **T/H**, **Radar**, **Órbita**, **Media** y **Comunicación**:
    * 🟢 **Verde:** Subsistema activo y recibiendo datos con normalidad.
    * 🟡 **Amarillo:** Pausado manualmente por el controlador.
    * 🔴 **Rojo:** Fallo de sensor, alarma activa o pérdida de comunicación.
* **Controles individuales para cada parámetro:**
  * Sustitución de la caja única de comandos por entradas dedicadas con su propio botón **Fijar** para **Periodo T/H (`1:ms`)**, **Periodo Distancia (`5:ms`)**, **Periodo Órbita (`7:ms`)** y **Ángulo del Servo (`2:grados`)**.
  * Protocolo numérico para seleccionar el cálculo de media móvil: **Media Satélite (`10:1`)** y **Media Tierra (`10:0`)**.
* **Separación del botón Parar:**
  * División del control de parada en dos botones independientes (**`Parar T/H`** con comando `8:0` y **`Parar Radar`** con comando `4:0`) para poder detener un subsistema sin afectar al otro, manteniendo el hueco temporal real al reanudar.
* **Ventana temporal dinámica en la gráfica T/H:**
  * El eje X de la gráfica de Temperatura, Humedad y Media se desplaza adaptándose al tiempo transcurrido (`[t_actual - 15, t_actual + 5]`), evitando que los puntos se compacten y se vuelvan ilegibles en sesiones largas.
* **Robustez, Órbita 2D y Log de Eventos:**
  * Detección de errores con **Checksum (`*CS`)** y botón de simulación de corrupción (`Corromper`), gráfica orbital ecuatorial 2D (`7:X:Y:Z`) con recorte de imagen terrestre y registro persistente en `eventos_satelite.txt` con filtro por fecha y tipo.

---

## 🚀 Versión 4 (V4)

### ✅ Funcionalidades ya implementadas en V4
* **Corrección de espasmos del servomotor (por software):**
  * Desacople dinámico (`attach()` / `detach()`) y pausa breve de `SoftwareSerial` durante el pulso PWM para evitar colisiones de interrupciones y temblores en reposo sin añadir condensadores ni componentes externos.
* **Modo Seguimiento de Objetivo (*Target Lock* — `2:TRACK`):**
  * Además del barrido continuo (`2:AUTO`) y el ángulo fijo (`2:grados`), al activar **`Track`** el radar barre hasta detectar un objeto a menos de **40 cm**. En ese momento detiene el barrido completo y oscila en un arco estrecho (`±10°`) alrededor del objeto para mantenerlo centrado (si lo pierde 3 lecturas seguidas, retoma el barrido).
  * *Prioridad de control:* Si el usuario fija un ángulo manualmente (por clic o comando), el modo `TRACK` se desactiva y prevalece la orden directa de posición.
* **Control Manual Directo por Clic en el Radar:**
  * Posicionamiento inmediato haciendo **clic directamente sobre la gráfica polar del radar**, apuntando el servo al ángulo seleccionado y dibujando una línea guía.
* **Etiquetas de valores en las gráficas (T/H y Radar):**
  * Etiquetas pequeñas y translúcidas situadas justo encima de cada punto relevante para no estorbar la visualización:
    * **Temperatura y Humedad:** 🔴 Máxima | 🔵 Mínima | 🟡 Última lectura.
    * **Radar:** 🔴 Distancia más cercana (mínima) | 🟡 Última distancia medida.

> 📂 **Carpeta `pruebas`:** En la carpeta `pruebas` están los códigos de V4 con la función de **Caja Negra** implementada.

### 💡 Otras ideas propuestas para V4 
* **Caja Negra en el Satélite (Buffer Offline):**
  * Si se pierde el enlace LoRa o deja de recibirse el *heartbeat* durante varios segundos, el satélite almacena las lecturas críticas (o máximos/mínimos) en un array circular/EEPROM y las descarga en ráfaga al recuperar la conexión.
* **Replay / Reproducción de Misiones Pasadas:**
  * Cargar un archivo de telemetría guardado previamente y reproducirlo en las tres gráficas (T/H, Radar y Órbita) a velocidades `x1`, `x2` o `x5` como un vuelo real (simulando descarga en cada paso por la estación terrena o cada 3 días y liberando memoria en el satélite).
* **Sistema de Refrigeración Activa:**
  * Incorporar un motor con ventilador que se active automáticamente al superar un umbral de sobrecalentamiento, incluyendo su alarma de fallo y opción de encendido/apagado manual desde la estación terrena.