import tkinter as tk                                                # Interfaz gráfica principal
from tkinter import *                                               # Widgets básicos de Tkinter
from tkinter import messagebox, ttk                                 # Ventanas emergentes y desplegables
import serial                                                       # Comunicación por puerto serie con Arduino Tierra
import time                                                         # Control segundos transcurridos
from datetime import datetime                                       # Fecha y hora para el registro de eventos (V3)
import math                                                         # Funciones matemáticas
import os                                                           # Comprobación de ficheros (eventos e imagen Tierra)
import matplotlib.pyplot as plt                                       # Para el círculo/imagen de la Tierra en la órbita
from matplotlib.figure import Figure                                # Contenedor de gráficas de Matplotlib
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg 

# Configuramos el puerto serie:
device = 'COM5'
try:
    mySerial = serial.Serial(device, 9600) # Abre el puerto a 9600 baudios
except:
    mySerial = None

# Color de fondo principal de la interfaz
COLOR_FONDO = "#143833"
COLOR_GRAFICA_INTERIOR = "#1E293B"

# Fichero persistente de registro de eventos (Versión 3)
FICHERO_EVENTOS = "eventos_satelite.txt"

# Variables para almacenar datos y tiempo real (en segundos desde Inicio)
temperaturas = []
humedad = []
medias_temp = []
eje_x = []
eje_x_med = []

# Variables para la órbita 2D del satélite (Versión 3)
R_EARTH = 6371000.0
orbita_x = []
orbita_y = []

# Cola circular de 10 elementos en Tierra
cola_circular_tierra = [0.0] * 10
indice_cola = 0
total_en_cola = 0
calcular_en_satelite = False

# Variables para control de tiempo, reseteo y huecos de pausa
tiempo_inicio = None
sistema_pausado = False
alarma_activa = False
contador_medias_altas_tierra = 0

# Datos para el radar
angulos_radar = []
distancias_radar = []

# --- FUNCIONES DE CHECKSUM (Versión 3) ---
def calcular_checksum(mensaje):
    """Calcula la suma de bytes del mensaje módulo 256 en hexadecimal de 2 dígitos."""
    suma = sum(mensaje.encode('utf-8')) & 0xFF
    return f"{suma:02X}"

def enviar_con_checksum(payload):
    """Envía un mensaje al Arduino Tierra añadiendo *CHECKSUM al final."""
    if mySerial and mySerial.is_open:
        cs = calcular_checksum(payload)
        trama = f"{payload}*{cs}\n"
        mySerial.write(trama.encode('utf-8'))
        return True
    else:
        mensaje_error = f"Error: El puerto serie no está abierto (intento de envío: '{payload}')"
        print(mensaje_error)
        registrar_evento("Alarma", mensaje_error)
        tituloLabel.config(text="Error: El puerto serie no está abierto", fg="#F87171")
        return False

def verificar_y_extraer(trama):
    """Verifica el checksum recibido. Devuelve el mensaje limpio o None si está corrupto."""
    if '*' not in trama:
        return None
    payload, cs_recibido = trama.rsplit('*', 1)
    if calcular_checksum(payload) == cs_recibido.strip().upper():
        return payload
    return None

# --- FUNCIONES DE REGISTRO DE EVENTOS (Versión 3) ---
def registrar_evento(tipo_evento, descripcion):
    """Guarda un evento (Comando, Alarma u Observación) con fecha y hora en el fichero."""
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea_log = f"{fecha_hora} | {tipo_evento} | {descripcion}\n"
    try:
        with open(FICHERO_EVENTOS, "a", encoding="utf-8") as f:
            f.write(linea_log)
    except Exception as e:
        print(f"Error al guardar evento: {e}")

def guardar_observacion():
    """Guarda una observación escrita por el usuario desde la interfaz."""
    texto = entrada_observacion.get().strip()
    if texto:
        registrar_evento("Observación", texto)
        entrada_observacion.delete(0, tk.END)
        tituloLabel.config(text="Observación registrada en historial", fg="white")

def abrir_ventana_eventos():
    """Abre una ventana para consultar y filtrar los eventos por fecha/hora y tipo."""
    ventana_log = Toplevel(window)
    ventana_log.title("Registro de Eventos del Sistema - Versión 3")
    ventana_log.geometry("750x450")
    ventana_log.configure(bg=COLOR_FONDO)

    frame_filtros = Frame(ventana_log, bg=COLOR_FONDO)
    frame_filtros.pack(fill=X, padx=10, pady=10)

    Label(frame_filtros, text="Tipo de Evento:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    combo_tipo = ttk.Combobox(frame_filtros, values=["Todos", "Comando", "Alarma", "Observación"], state="readonly", width=15)
    combo_tipo.set("Todos")
    combo_tipo.pack(side=LEFT, padx=5)

    Label(frame_filtros, text="Filtrar Fecha/Hora (YYYY-MM-DD):", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    entrada_fecha = Entry(frame_filtros, width=18)
    entrada_fecha.pack(side=LEFT, padx=5)

    texto_eventos = Text(ventana_log, wrap=WORD, font=("Courier", 9), bg="#1E293B", fg="white")
    texto_eventos.pack(fill=BOTH, expand=True, padx=10, pady=(0, 10))

    def actualizar_lista():
        texto_eventos.delete("1.0", tk.END)
        tipo_sel = combo_tipo.get()
        fecha_sel = entrada_fecha.get().strip()

        if not os.path.exists(FICHERO_EVENTOS):
            texto_eventos.insert(tk.END, "Todavía no hay eventos registrados.\n")
            return

        with open(FICHERO_EVENTOS, "r", encoding="utf-8") as f:
            for linea in f:
                partes = [p.strip() for p in linea.split("|")]
                if len(partes) == 3:
                    fecha_ev, tipo_ev, desc_ev = partes
                    coincide_tipo = (tipo_sel == "Todos" or tipo_ev == tipo_sel)
                    coincide_fecha = (fecha_sel == "" or fecha_sel in fecha_ev)
                    if coincide_tipo and coincide_fecha:
                        texto_eventos.insert(tk.END, f"[{fecha_ev}] ({tipo_ev.upper()}) -> {desc_ev}\n")

    Button(frame_filtros, text="Filtrar / Actualizar", bg="#3B82F6", fg="white", font=("Arial", 9, "bold"), command=actualizar_lista).pack(side=LEFT, padx=5)
    actualizar_lista()

# --- FUNCIONES DE CÁLCULO Y ALARMAS ---
def calcular_media_tierra(nueva_temp):
    global indice_cola, total_en_cola 
    cola_circular_tierra[indice_cola] = nueva_temp
    indice_cola = (indice_cola + 1) % 10
    if total_en_cola < 10:
        total_en_cola += 1
    return sum(cola_circular_tierra[:total_en_cola]) / total_en_cola

def comprobar_alarma_temperatura(valor_media):
    global contador_medias_altas_tierra, alarma_activa
    try:
        limite = float(entrada_max_temp.get())
    except:
        limite = 30.0

    if valor_media > limite:
        contador_medias_altas_tierra += 1
        if contador_medias_altas_tierra >= 3:
            activar_parada_por_alarma(f"ALARMA 3 medias consecutivas > {limite}°C")
    else:
        contador_medias_altas_tierra = 0

def activar_parada_por_alarma(mensaje_alarma):
    global sistema_pausado, alarma_activa
    if not alarma_activa:
        alarma_activa = True
        sistema_pausado = True
        enviar_con_checksum("3:2")
        registrar_evento("Alarma", mensaje_alarma)
        tituloLabel.config(text=mensaje_alarma, fg="#F87171")
        window.bell()
        messagebox.showwarning("Alarma del Sistema", mensaje_alarma)

# Registrar si no hay conexión con Arduino Tierra al arrancar
if mySerial is None or not mySerial.is_open:
    registrar_evento("Alarma", f"Error: El puerto serie no está abierto ({device})")

# Leemos los datos del puerto serie y actualizamos las gráficas
def leer_datos():
    global tiempo_inicio
    if mySerial and mySerial.is_open:
        while mySerial.in_waiting > 0:
            raw_linea = mySerial.readline().decode('utf-8', errors='ignore').rstrip()
            if raw_linea:
                linea = verificar_y_extraer(raw_linea)
                if linea is None:
                    print(f"Mensaje corrupto descartado: {raw_linea}")
                    registrar_evento("Alarma", f"Mensaje corrupto descartado por Checksum: {raw_linea}")
                    continue

                print(f"Dades rebudes vàlides: {linea}")
                try:
                    trozos = linea.split(':')
                    codigo = trozos[0]

                    # CÓDIGO 1: Temperatura y Humedad -> "1:temp:hum"
                    if codigo == '1' and len(trozos) >= 3 and not sistema_pausado:
                        if tiempo_inicio is None:
                            tiempo_inicio = time.time()
                        t_actual = round(time.time() - tiempo_inicio, 1)

                        temp_valor = float(trozos[1])
                        hum_valor = float(trozos[2])

                        eje_x.append(t_actual)
                        temperaturas.append(temp_valor)
                        humedad.append(hum_valor)

                        if not calcular_en_satelite:
                            media_val = calcular_media_tierra(temp_valor)
                            eje_x_med.append(t_actual)
                            medias_temp.append(media_val)
                            comprobar_alarma_temperatura(media_val)

                        linea_temp.set_data(eje_x, temperaturas)
                        linea_hum.set_data(eje_x, humedad)
                        linea_med.set_data(eje_x_med, medias_temp)
                        ax.set_xlim(t_actual - 15, max(20, t_actual + 5)) #comprobar q funciona!!! (t_actual-15)
                        ax.set_ylim(0, 100)
                        canvas.draw()

                    # CÓDIGO 4: Media enviada desde el Satélite -> "4:media"
                    elif codigo == '4' and len(trozos) >= 2 and not sistema_pausado:
                        if calcular_en_satelite:
                            if tiempo_inicio is None:
                                tiempo_inicio = time.time()
                            t_actual = round(time.time() - tiempo_inicio, 1)
                            media_val = float(trozos[1])

                            eje_x_med.append(t_actual)
                            medias_temp.append(media_val)
                            linea_med.set_data(eje_x_med, medias_temp)
                            canvas.draw()

                    # CÓDIGO 2: Distancia y Ángulo para el Radar -> "2:dist:angulo"
                    elif codigo == '2' and len(trozos) >= 3 and not sistema_pausado:
                        dist_val = float(trozos[1])
                        ang_grados = float(trozos[2])
                        ang_rad = math.radians(ang_grados)

                        angulos_radar.append(ang_rad)
                        distancias_radar.append(dist_val)
                        if len(angulos_radar) > 15:
                            angulos_radar.pop(0)
                            distancias_radar.pop(0)
                        
                        puntos_radar.set_data(angulos_radar, distancias_radar)
                        linea_barrido.set_data([0, ang_rad], [0, max(100, dist_val)])
                        ax_radar.set_ylim(0, max(100, max(distancias_radar) + 10))
                        canvas.draw()

                    # CÓDIGO 7: Posición Orbital -> "7:X:Y:Z" (Versión 3)
                    elif codigo == '7' and len(trozos) >= 4 and not sistema_pausado:
                        x_pos = float(trozos[1])
                        y_pos = float(trozos[2])

                        orbita_x.append(x_pos)
                        orbita_y.append(y_pos)

                        linea_orbita.set_data(orbita_x, orbita_y)
                        punto_satelite.set_data([x_pos], [y_pos])
                        canvas.draw()

                    # ALARMAS DESDE ARDUINO
                    elif codigo == '3':
                        activar_parada_por_alarma("ALARMA: Fallo en sensor Temperatura/Humedad")
                    elif codigo == '5':
                        activar_parada_por_alarma("ALARMA: Fallo en sensor de Distancia")
                    elif codigo == '6':
                        activar_parada_por_alarma("ALARMA SATÉLITE: 3 medias consecutivas excesivas")
                    elif codigo == '88':
                        registrar_evento("Alarma", "Arduino Tierra descartó un mensaje corrupto del Satélite")
                        tituloLabel.config(text="Aviso: Trama corrupta descartada en Tierra", fg="#FBBF24")
                    elif codigo == '99':
                        activar_parada_por_alarma("ALARMA: Pérdida de comunicación con el Satélite")

                except Exception as e:
                    print(f"Error al procesar la línea: {e}")

    window.after(200, leer_datos)

# --- FUNCIONES DE VALIDACIÓN Y CONTROL INDIVIDUAL (ESTILO V2_EXAMEN) ---
def leer_entero(casilla, nombre, minimo, maximo):
    texto = casilla.get().strip()
    try:
        valor = int(texto)
    except ValueError:
        tituloLabel.config(text=f"Aviso {nombre}: '{texto}' no es entero", fg="#F87171")
        return None
    if valor < minimo or valor > maximo:
        tituloLabel.config(text=f"Aviso {nombre}: rango {minimo}-{maximo}", fg="#F87171")
        return None
    return valor

# BOTÓN INICIAR: Resetea completamente las gráficas y empieza desde t=0
def AClick():
    global temperaturas, humedad, medias_temp, eje_x, eje_x_med
    global angulos_radar, distancias_radar, orbita_x, orbita_y
    global tiempo_inicio, sistema_pausado, alarma_activa
    global indice_cola, total_en_cola, contador_medias_altas_tierra

    temperaturas.clear()
    humedad.clear()
    medias_temp.clear()
    eje_x.clear()
    eje_x_med.clear()
    angulos_radar.clear()
    distancias_radar.clear()
    orbita_x.clear()
    orbita_y.clear()

    indice_cola = 0
    total_en_cola = 0
    contador_medias_altas_tierra = 0
    tiempo_inicio = time.time()
    sistema_pausado = False
    alarma_activa = False

    linea_temp.set_data([], [])
    linea_hum.set_data([], [])
    linea_med.set_data([], [])
    puntos_radar.set_data([], [])
    linea_barrido.set_data([], [])
    linea_orbita.set_data([], [])
    punto_satelite.set_data([], [])
    ax.set_xlim(0, 20)
    ax.set_ylim(0, 50)
    canvas.draw()

    if mySerial and mySerial.is_open:
        mySerial.reset_input_buffer()
        enviar_con_checksum("Inicio")
        registrar_evento("Comando", "Inicio / Reseteo del sistema")
        tituloLabel.config(text="Gráfica Iniciada (Reseteada)", fg="white")
    else:
        registrar_evento("Alarma", "Error: El puerto serie no está abierto al pulsar Iniciar")
        tituloLabel.config(text="Error: El puerto serie no está abierto", fg="#F87171")

# BOTÓN PARAR: Pausa la gráfica manteniendo el reloj interno corriendo para crear el hueco
def BClick():
    global sistema_pausado
    sistema_pausado = True
    if enviar_con_checksum("3:2"):
        registrar_evento("Comando", "Parar transmisión (3:2)")
        tituloLabel.config(text="Gráfica Parada", fg="white")

# BOTÓN REANUDAR: Retoma la captura usando el tiempo real transcurrido (generando el hueco)
def CClick():
    global sistema_pausado, alarma_activa, contador_medias_altas_tierra
    if tiempo_inicio is None:
        AClick()
        return

    sistema_pausado = False
    alarma_activa = False
    contador_medias_altas_tierra = 0

    if len(eje_x) > 0:
        t_hueco = round(time.time() - tiempo_inicio, 1)
        eje_x.append(t_hueco)
        temperaturas.append(None)
        humedad.append(None)
    
    if len(eje_x_med) > 0:
        t_hueco = round(time.time() - tiempo_inicio, 1)
        eje_x_med.append(t_hueco)
        medias_temp.append(None)

    if enviar_con_checksum("3:3"):
        registrar_evento("Comando", "Reanudar transmisión (3:3)")
        tituloLabel.config(text="Gráfica Reanudada", fg="white")

def fijar_periodo_th():
    ms = leer_entero(entrada_periodo_th, "Periodo T/H", 500, 60000)
    if ms is not None and enviar_con_checksum(f"1:{ms}"):
        registrar_evento("Comando", f"Periodo T/H fijado a {ms} ms (1:{ms})")
        tituloLabel.config(text=f"Periodo T/H: {ms} ms", fg="white")

def fijar_periodo_dist():
    ms = leer_entero(entrada_periodo_dist, "Periodo Dist.", 200, 30000)
    if ms is not None and enviar_con_checksum(f"5:{ms}"):
        registrar_evento("Comando", f"Periodo Distancia fijado a {ms} ms (5:{ms})")
        tituloLabel.config(text=f"Periodo Distancia: {ms} ms", fg="white")

def fijar_periodo_orbita():
    ms = leer_entero(entrada_periodo_orbita, "Periodo Órbita", 200, 30000)
    if ms is not None and enviar_con_checksum(f"7:{ms}"):
        registrar_evento("Comando", f"Periodo Órbita fijado a {ms} ms (7:{ms})")
        tituloLabel.config(text=f"Periodo Órbita: {ms} ms", fg="white")

def fijar_angulo_servo():
    grados = leer_entero(entrada_angulo, "Ángulo Servo", 0, 180)
    if grados is not None and enviar_con_checksum(f"2:{grados}"):
        registrar_evento("Comando", f"Servo fijado a {grados}° (2:{grados})")
        tituloLabel.config(text=f"Radar fijo en {grados}°", fg="white")

def activar_barrido_servo():
    if enviar_con_checksum("2:AUTO"):
        registrar_evento("Comando", "Radar en modo barrido (2:AUTO)")
        tituloLabel.config(text="Radar en modo barrido automático", fg="white")

def toggle_distancia(estado):
    cmd = f"4:{estado}"
    if enviar_con_checksum(cmd):
        txt = "Reanudada" if estado == 1 else "Pausada"
        registrar_evento("Comando", f"Distancia {txt} ({cmd})")
        tituloLabel.config(text=f"Distancia {txt}", fg="white")

def toggle_orbita(estado):
    cmd = f"6:{estado}"
    if enviar_con_checksum(cmd):
        txt = "Reanudada" if estado == 1 else "Pausada"
        registrar_evento("Comando", f"Órbita {txt} ({cmd})")
        tituloLabel.config(text=f"Órbita {txt}", fg="white")

def simular_error_cs():
    if enviar_con_checksum("Corromper"):
        registrar_evento("Comando", "Simulación de error Checksum solicitada (Corromper)")
        tituloLabel.config(text="Enviada orden de simular corrupción CS", fg="#FBBF24")

def MediaSateliteClick():
    global calcular_en_satelite
    calcular_en_satelite = True
    if enviar_con_checksum("MediaSatelite"):
        registrar_evento("Comando", "Cálculo de media cambiado a Satélite")
        tituloLabel.config(text="Modo Media: Calculando en Satélite", fg="white")

def MediaTierraClick():
    global calcular_en_satelite
    calcular_en_satelite = False
    if enviar_con_checksum("MediaTierra"):
        registrar_evento("Comando", "Cálculo de media cambiado a Tierra")
        tituloLabel.config(text="Modo Media: Calculando en Tierra", fg="white")

def enviar_max_temp():
    valor = entrada_max_temp.get().strip()
    if valor and enviar_con_checksum(f"MaxTemp:{valor}"):
        registrar_evento("Comando", f"Nuevo límite Tª máxima: {valor}°C")
        tituloLabel.config(text=f"Límite Tª Alarma: {valor}°C", fg="white")

# BOTÓN CERRAR: Detiene la transmisión, cierra el puerto serie de forma segura y finaliza el programa
def cerrar_programa():
    try:
        if mySerial and mySerial.is_open:
            enviar_con_checksum("3:2")  # Ordena al satélite detener el envío antes de salir
            mySerial.close()            # Libera el puerto COM para futuras ejecuciones
    except Exception as e:
        print(f"Error al cerrar el puerto serie: {e}")
    
    registrar_evento("Comando", "Cierre de la aplicación por el usuario")
    window.quit()
    window.destroy()

# Configuramos la ventana de la interfaz más alargada horizontalmente (panorámica):
window = Tk()
window.title("Control y Monitorización Arduino - Versión 3")
window.geometry("1420x620")
window.configure(bg=COLOR_FONDO)

# Configuramos la cuadrícula: columna 0 para controles y columna 1 (más ancha) para las 3 gráficas en fila
for r in range(13):
    window.rowconfigure(r, weight=1)
window.rowconfigure(13, weight=0)
window.columnconfigure(0, weight=1)
window.columnconfigure(1, weight=4)

# Etiqueta del estado de la gráfica (Fila 0):
tituloLabel = Label(window, text="Pulsa Iniciar para empezar", font=("Courier", 11, "bold"), bg=COLOR_FONDO, fg="white")
tituloLabel.grid(row=0, column=0, columnspan=2, padx=5, pady=4, sticky=N + S + E + W)

# Botones principales (Filas 1 a 3):
AButton = Button(window, text="Iniciar", bg="#0AAE28", fg="white", font=("Arial", 10, "bold"), command=AClick)
AButton.grid(row=1, column=0, padx=10, pady=2, sticky=N + S + E + W)

BButton = Button(window, text="Parar", bg="#BC0C0C", fg="white", font=("Arial", 10, "bold"), command=BClick)
BButton.grid(row=2, column=0, padx=10, pady=2, sticky=N + S + E + W)

CButton = Button(window, text="Reanudar", bg='#818CF8', fg="white", font=("Arial", 10, "bold"), command=CClick)
CButton.grid(row=3, column=0, padx=10, pady=2, sticky=N + S + E + W)

# --- CONTROLES INDIVIDUALES POR PARÁMETRO (Filas 4 a 7, estilo V2_Examen) ---
# Fila 4: Periodo T/H (ms)
frame_pth = Frame(window, bg=COLOR_FONDO)
frame_pth.grid(row=4, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_pth, text="Periodo T/H (ms):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_periodo_th = Entry(frame_pth, width=6, font=('Arial', 9), justify='center')
entrada_periodo_th.insert(0, "3000")
entrada_periodo_th.pack(side=LEFT, padx=3)
Button(frame_pth, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_periodo_th).pack(side=LEFT)

# Fila 5: Periodo Distancia (ms) + Pausar/Reanudar
frame_pdist = Frame(window, bg=COLOR_FONDO)
frame_pdist.grid(row=5, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_pdist, text="Periodo Dist (ms):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_periodo_dist = Entry(frame_pdist, width=6, font=('Arial', 9), justify='center')
entrada_periodo_dist.insert(0, "1000")
entrada_periodo_dist.pack(side=LEFT, padx=3)
Button(frame_pdist, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_periodo_dist).pack(side=LEFT, padx=(0, 2))
Button(frame_pdist, text="Off", bg="#B91C1C", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_distancia(0)).pack(side=LEFT, padx=1)
Button(frame_pdist, text="On", bg="#15803D", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_distancia(1)).pack(side=LEFT, padx=1)

# Fila 6: Periodo Órbita (ms) + Pausar/Reanudar
frame_porb = Frame(window, bg=COLOR_FONDO)
frame_porb.grid(row=6, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_porb, text="Periodo Órb (ms):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_periodo_orbita = Entry(frame_porb, width=6, font=('Arial', 9), justify='center')
entrada_periodo_orbita.insert(0, "1000")
entrada_periodo_orbita.pack(side=LEFT, padx=3)
Button(frame_porb, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_periodo_orbita).pack(side=LEFT, padx=(0, 2))
Button(frame_porb, text="Off", bg="#B91C1C", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_orbita(0)).pack(side=LEFT, padx=1)
Button(frame_porb, text="On", bg="#15803D", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_orbita(1)).pack(side=LEFT, padx=1)

# Fila 7: Ángulo Servo (0-180°) + Barrido
frame_ang = Frame(window, bg=COLOR_FONDO)
frame_ang.grid(row=7, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_ang, text="Ángulo (0-180°):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_angulo = Entry(frame_ang, width=5, font=('Arial', 9), justify='center')
entrada_angulo.insert(0, "90")
entrada_angulo.pack(side=LEFT, padx=3)
Button(frame_ang, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_angulo_servo).pack(side=LEFT, padx=(0, 2))
Button(frame_ang, text="Barrido", bg="#7C3AED", fg="white", font=('Arial', 8, 'bold'), command=activar_barrido_servo).pack(side=LEFT)

# Filas 8 y 9: Dónde se calcula la media
MediaSat = Button(window, text='Media Satélite', bg="#FBAE14", fg='white', font=('Arial', 9, 'bold'), command=MediaSateliteClick)
MediaSat.grid(row=8, column=0, padx=10, pady=2, sticky=N + S + E + W)

MediaTie = Button(window, text='Media Tierra', bg="#19E4DE", fg='white', font=('Arial', 9, 'bold'), command=MediaTierraClick)
MediaTie.grid(row=9, column=0, padx=10, pady=2, sticky=N + S + E + W)

# Fila 10: Control de Temperatura Máxima para Alarma
frame_max = Frame(window, bg=COLOR_FONDO)
frame_max.grid(row=10, column=0, padx=10, pady=2, sticky=N + S + E + W)
Label(frame_max, text="T. Máx Alarma (°C):", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_max_temp = Entry(frame_max, width=5, font=('Arial', 9), justify='center')
entrada_max_temp.insert(0, "30.0")
entrada_max_temp.pack(side=LEFT, padx=4)
Button(frame_max, text="Fijar", bg="#F59E0B", fg="white", font=('Arial', 8, 'bold'), command=enviar_max_temp).pack(side=LEFT)

# Fila 11: Observaciones
frame_obs = Frame(window, bg=COLOR_FONDO)
frame_obs.grid(row=11, column=0, padx=10, pady=2, sticky=N + S + E + W)
entrada_observacion = Entry(frame_obs, font=('Arial', 9))
entrada_observacion.pack(side=LEFT, fill=X, expand=True, padx=(0, 4))
Button(frame_obs, text="Anotar Obs.", bg="#4B5563", fg="white", font=('Arial', 8, 'bold'), command=guardar_observacion).pack(side=LEFT)

# Fila 12: Consultar Eventos + Simular Error CS
frame_logs = Frame(window, bg=COLOR_FONDO)
frame_logs.grid(row=12, column=0, padx=10, pady=2, sticky=N + S + E + W)
Button(frame_logs, text="Eventos (Log)", bg="#1F2937", fg="white", font=('Arial', 8, 'bold'), command=abrir_ventana_eventos).pack(side=LEFT, fill=X, expand=True, padx=(0, 3))
Button(frame_logs, text="Error CS", bg="#B45309", fg="white", font=('Arial', 8, 'bold'), command=simular_error_cs).pack(side=LEFT)

# Fila 13: Botón rojo de Cerrar abajo a la izquierda
CerrarButton = Button(window, text="Cerrar", bg="#DC2626", fg="white", font=("Arial", 9, "bold"), command=cerrar_programa)
CerrarButton.grid(row=13, column=0, padx=10, pady=(2, 6), sticky=E + W)

# Creamos la figura con fondo oscuro y las 3 gráficas en fila (1x3)
fig = Figure(figsize=(12.2, 4.5), dpi=90, facecolor=COLOR_FONDO)
ax = fig.add_subplot(131, facecolor=COLOR_GRAFICA_INTERIOR)
ax_radar = fig.add_subplot(132, projection='polar', facecolor=COLOR_GRAFICA_INTERIOR)
ax_orbita = fig.add_subplot(133, facecolor=COLOR_GRAFICA_INTERIOR)

# --- Subgráfica 1: Temperatura, Humedad y Media ---
linea_temp, = ax.plot([], [], color='#F87171', marker='o', label='Temp')
linea_hum, = ax.plot([], [], color='#38BDF8', marker='o', label='Hum')
linea_med, = ax.plot([], [], color='#4ADE80', marker='s', linestyle='--', label='Media (10)')
ax.set_title("Evolución Tª, Humedad y Media", fontsize=10, color='white')
ax.set_xlabel("Tiempo (s)", color='white')
ax.set_ylabel("Valor", color='white')
ax.tick_params(colors='white')
for spine in ax.spines.values():
    spine.set_color('#475569')
ax.legend(loc='upper left', fontsize=8, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
ax.grid(True, color='#334155', linestyle='--', alpha=0.7)

# --- Subgráfica 2: Radar Ultrasonidos (0° a 180°) ---
ax_radar.set_thetamin(0)
ax_radar.set_thetamax(180)
ax_radar.set_title("Radar", fontsize=10, color='white')
ax_radar.tick_params(colors='white')
ax_radar.spines['polar'].set_color('#475569')
ax_radar.grid(True, color='#334155', linestyle='--', alpha=0.7)
puntos_radar, = ax_radar.plot([], [], 'ro', markersize=6, label='Objeto')
linea_barrido, = ax_radar.plot([], [], '#4ADE80', linewidth=1.5)

# --- Subgráfica 3: Órbita Ecuatorial 2D (tierra.jpg recortada sin halo blanco) ---
carpeta_actual = os.path.dirname(os.path.abspath(__file__))
posibles_nombres = ["tierra.jpg", "tierra.png", "tierra.png.jpg"]
ruta_imagen_tierra = next(
    (os.path.join(carpeta_actual, nombre) for nombre in posibles_nombres if os.path.exists(os.path.join(carpeta_actual, nombre))),
    None
)

if ruta_imagen_tierra:
    img_tierra = plt.imread(ruta_imagen_tierra)
    ancho_visual = R_EARTH * 1.74
    alto_visual = R_EARTH * 1.42
    im_artista = ax_orbita.imshow(
        img_tierra,
        extent=[-ancho_visual, ancho_visual, -alto_visual, alto_visual],
        zorder=1
    )
    recorte_circular = plt.Circle((0, 0), R_EARTH, transform=ax_orbita.transData)
    im_artista.set_clip_path(recorte_circular)
else:
    tierra_circulo = plt.Circle((0, 0), R_EARTH, color='orange', fill=False, linewidth=2, label='Tierra')
    ax_orbita.add_artist(tierra_circulo)

linea_orbita, = ax_orbita.plot([], [], color='#38BDF8', linestyle='--', linewidth=1.3, label='Trayectoria', zorder=2)
punto_satelite, = ax_orbita.plot([], [], 'ro', markersize=7, label='Satélite', zorder=3)
ax_orbita.set_xlim(-7.5e6, 7.5e6)
ax_orbita.set_ylim(-7.5e6, 7.5e6)
ax_orbita.set_aspect('equal', 'box')
ax_orbita.set_title("Órbita Ecuatorial (Polo Norte)", fontsize=10, color='white')
ax_orbita.set_xlabel("X (m)", color='white')
ax_orbita.set_ylabel("Y (m)", color='white')
ax_orbita.tick_params(colors='white')
for spine in ax_orbita.spines.values():
    spine.set_color('#475569')
ax_orbita.legend(loc='upper right', fontsize=8, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
ax_orbita.grid(True, color='#334155', linestyle=':', alpha=0.7)

fig.tight_layout(pad=2.2)

# Juntamos las gráficas y la interfaz en la columna 1 ocupando toda la altura hasta la fila 13:
canvas = FigureCanvasTkAgg(fig, master=window)
canvas_widget = canvas.get_tk_widget()
canvas_widget.configure(bg=COLOR_FONDO, highlightthickness=0)
canvas_widget.grid(row=1, column=1, rowspan=13, padx=10, pady=10, sticky=N + S + E + W)

# Vinculamos también el cierre con la 'X' de la ventana al cierre limpio
window.protocol("WM_DELETE_WINDOW", cerrar_programa)

window.after(500, leer_datos)
window.mainloop()