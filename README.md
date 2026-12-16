## 📌 Estado de la Versión 3 (V3)

### 🔍 Pendiente de revisión
* **Revisión de comentarios en el código:** Repasar y limpiar/unificar los comentarios tanto en los `.ino` (Satélite y Tierra) como en `Interfaz_V4.py` para que coincidan con la estructura final y el protocolo actualizado.
* **Verificación funcional completa:** Comprobar en banco de pruebas cada comando, alarma, desconexión y registro de eventos.

### ✅ Novedades implementadas en V3
* **Barra superior de estado (Semáforo) e indicador de Latido (`Heartbeat`):**
  * Cuadro parpadeante arriba a la izquierda (`♥ LATIDO`) que se ilumina cada vez que se recibe el latido periódico del satélite (`código 9`).
  * Indicadores individuales en tiempo real para **T/H**, **Radar**, **Órbita**, **Media**, **Ventilador** y **Comunicación**:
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
* **Robustez, Órbita y Log de Eventos:**
  * Detección de errores con **Checksum (`*CS`)**, botón de simulación de corrupción (`Error CS`) y registro persistente de eventos con filtro por fecha y tipo.

---

## 🚀 Versión 4 (V4)

### ✅ Funcionalidades implementadas en V4
* **Caja Negra en el Satélite (Buffer Offline operativo):**
  * Si se pierde el enlace con la estación terrena (ausencia de confirmaciones `Ok` durante más de 5 s), el satélite entra automáticamente en modo **Caja Negra** y reduce la frecuencia de muestreo de T/H a **7 s** para ahorrar energía.
  * Almacena en RAM el resumen de máximos, mínimos y última lectura (`BB_TH`), las últimas 10 temperaturas (`BB_T10`) y el último barrido completo del radar de `0°` a `180°` (`BB_RAD`), descargándolos en ráfaga al restablecer la conexión y guardándolos en `caja_negra.txt`.
* **Corrección definitiva de espasmos del servomotor (PWM directo por software):**
  * Sustitución de `Servo.h` por generación directa de pulsos PWM de 20 ms (`600–2350 µs`) deshabilitando interrupciones únicamente durante el pulso activo (`noInterrupts()`), eliminando por completo los temblores en reposo sin añadir componentes externos y sin interrumpir la recepción de `SoftwareSerial`.
* **Botones alternables Parar / Reanudar por subsistema:**
  * Los botones individuales de **T/H** (`8:0` / `8:1`) y **Radar** (`4:0` / `4:1`) cambian dinámicamente de texto y color entre **Parar** (rojo) y **Reanudar** (verde) según el estado de cada subsistema, permitiendo pausar o reactivar cada función de forma independiente o todas a la vez mediante **`Reanudar Todo`**.
* **Modo Seguimiento de Objetivo (*Target Lock* — `2:TRACK`):**
  * Además del barrido continuo (`2:AUTO`) y el ángulo fijo (`2:grados`), al activar **`Track`** el radar barre hasta detectar un objeto cercano. En ese momento detiene el barrido completo y oscila en un arco estrecho alrededor del objeto para mantenerlo centrado (si lo pierde varias lecturas seguidas, retoma el barrido).
  * *Prioridad de control:* Si el usuario fija un ángulo manualmente (por clic o comando), el modo `TRACK` se desactiva y prevalece la orden directa de posición.
* **Control Manual Directo por Clic en el Radar:**
  * Posicionamiento inmediato haciendo **clic directamente sobre la gráfica polar del radar** (tanto en la vista principal como en la ampliada), apuntando el servo al ángulo seleccionado y dibujando una línea guía.
* **Etiquetas de valores en las gráficas (T/H y Radar):**
  * Etiquetas pequeñas y translúcidas situadas justo encima de cada punto relevante para no estorbar la visualización:
    * **Temperatura y Humedad:** 🔴 Máxima | 🟢 Mínima | 🟡 Última lectura.
    * **Radar:** 🔴 Distancia más cercana (mínima) | 🟡 Última distancia medida.
* **Modelo Orbital 3D con Textura Terrestre:**
  * Representación tridimensional de la Tierra ($R_{\text{Earth}} = 6\,371\,000\text{ m}$) con textura equirectangular mapeada y alineada con el meridiano $0^\circ$ y las coordenadas cartesianas $(X, Y, Z)$ del satélite.
  * En la interfaz principal la cámara 3D realiza seguimiento automático centrado sobre la posición del satélite; al ampliar el gráfico se habilita la rotación libre con el ratón junto con un botón **`Centrar Vista`**.
* **Ventanas Ampliadas Sincronizadas en Tiempo Real:**
  * Al hacer clic en cualquiera de las gráficas (T/H, Radar u Órbita 3D), se abre una ventana ampliada sincronizada en tiempo real con botón **`Minimizar`** para volver al panel principal.
* **Sistema de Refrigeración Activa:**
  * Control del ventilador integrado con indicador de estado (`Vent`) y botón único alternable **`Encender Vent.` / `Apagar Vent.`** (`11:1` / `11:0`) desde la interfaz terrena, además de gestión de alarma por fallo (`código 12` / `120`).
* **Gestión de Usuarios, Roles y Seguridad (`usuarios.json`):**
  * Pantalla de acceso con **Inicio de Sesión**, **Registro** de nuevos operadores, recuperación/cambio de contraseña verificada mediante **DNI** y **Vista de Administrador**.
  * Jerarquía de permisos entre el superadministrador (`Admin`) y administradores delegados, ocultando las acciones confidenciales de administración frente a operadores estándar.
  * Botón **`Cerrar Sesión`** que devuelve el satélite a su estado inicial (`3:2`, `2:AUTO`, `11:0`), limpia las gráficas locales y regresa a la pantalla de autenticación sin cerrar la aplicación.
* **Registro de Eventos Vinculado a Excel (`eventos_satelite.xlsx`):**
  * Persistencia simultánea en libro Excel formateado (`eventos_satelite.xlsx`, con respaldo en `.csv` y `.txt`) de comandos, alarmas, observaciones, sesiones y acciones de administración.
  * Visor **`Eventos (Log)`** con lectura directa desde Excel, filtros por tipo y fecha/hora, botón **`Limpiar Consola`** (vacía la vista sin borrar el archivo) y botón **`Abrir Excel`** tanto en el visor como en el panel principal (generando una copia filtrada `eventos_satelite_operador.xlsx` para usuarios sin permisos de administrador)[cite: 4, 5, 6].