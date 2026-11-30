# [V3] PROTOCOLO DE APLICACION CON CHECKSUM (*CS)
#  Python -> Satelite:  1 Iniciar/Resetear | 2/3 Pausar/Reanudar T/H | 4/5 Pausar/Reanudar distancia
#                       6:ms periodo T/H | 7:ms periodo distancia | 8 barrido | 9:angulo apuntar
#                       10:1 media en el satelite | 10:0 media en tierra
#                       11:1/11:0 reanudar/pausar orbita | 12:ms periodo orbita | 13 simular error CS
#  Satelite -> Python:  1:T:H | 2:sensor:angulo:distancia | 3:media | 4 fallo sensor T/H
#                       5:sensor fallo sensor de distancia | 6 fallo comunicacion | 8:X:Y:Z orbita
#                       9 trama corrupta descartada por checksum en Tierra
import serial
import threading
import time
import math
import os
from datetime import datetime
import winsound
from tkinter import *
from tkinter import ttk
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

device = 'COM3'  # COM3 arduino tierra
FICHERO_EVENTOS = "eventos_satelite.txt"
COLOR_FONDO = "#0F172A"
COLOR_GRAFICA = "#1E293B"
R_EARTH = 6371000.0

try:
    mySerial = serial.Serial(device, 9600)
except Exception:
    mySerial = None

# --- FUNCIONES DE REGISTRO DE EVENTOS (Versión 3) ---
def registrar_evento(tipo_evento, descripcion):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea_log = f"{fecha_hora} | {tipo_evento} | {descripcion}\n"
    try:
        with open(FICHERO_EVENTOS, "a", encoding="utf-8") as f:
            f.write(linea_log)
    except Exception as e:
        print(f"Error al escribir en el log: {e}")

if mySerial is None or not mySerial.is_open:
    registrar_evento("Alarma", f"Error: El puerto serie no está abierto ({device})")

# --- FUNCIONES DE CHECKSUM (Versión 3) ---
def calcular_checksum(mensaje):
    suma = sum(mensaje.encode('utf-8')) & 0xFF
    return f"{suma:02X}"

def enviar_con_checksum(payload):
    if mySerial and mySerial.is_open:
        cs = calcular_checksum(payload)
        trama = f"{payload}*{cs}\n"
        mySerial.write(trama.encode('utf-8'))
        return True
    else:
        msg_err = f"Error: El puerto serie no está abierto (intento de envío: '{payload}')"
        print(msg_err)
        registrar_evento("Alarma", msg_err)
        return False

def verificar_y_extraer(trama):
    if '*' not in trama:
        return None
    payload, cs_recibido = trama.rsplit('*', 1)
    if calcular_checksum(payload) == cs_recibido.strip().upper():
        return payload
    return None

# Elementos para las gráficas
temperaturas = []
humedades = []
eje_x = []
pausas = []
inicio = None
VENTANA = 60
en_pausa = False
cortar = False
hilo_iniciado = False

medias = []
eje_medias = []
alarmas_x = []
alarmas_y = []
fallos_sensor = []
fallos_com = []

# [V3] Órbita ecuatorial 2D
orbita_x = []
orbita_y = []

# Radar: una posición por grado (0 a 360)
radar = [None] * 361
angulo_actual = None

# Estado de las alarmas
estado_sensor = "OK"
estado_com = "OK"
estado_media = "OK"
falla1 = False
falla2 = False

# Media de las temperaturas
media_en_satelite = False
limite = 30.0
medias_seguidas = 0
cola = [0.0] * 10
posicion = 0
cantidad = 0

def guardar_en_cola(t):
    global posicion, cantidad
    cola[posicion] = t
    posicion = (posicion + 1) % 10
    if cantidad < 10:
        cantidad += 1

def calcular_media():
    if cantidad == 0:
        return 0.0
    return sum(cola[:cantidad]) / cantidad

def nueva_media(media, segundos):
    global medias_seguidas, estado_media
    eje_medias.append(segundos)
    medias.append(media)
    print("Media de las ultimas temperaturas:", round(media, 2), "C")
    if media > limite:
        medias_seguidas += 1
    else:
        medias_seguidas = 0
    if medias_seguidas >= 3:
        if estado_media != "ALARMA":
            registrar_evento("Alarma", f"3 medias seguidas ({round(media, 2)}°C) por encima de {limite}°C")
        estado_media = "ALARMA"
        alarmas_x.append(segundos)
        alarmas_y.append(media)
        print("ALARMA: 3 medias seguidas por encima del limite de", limite, "C")
        winsound.Beep(1500, 300)
    else:
        estado_media = "OK"

def recepcion():
    global cortar, angulo_actual, estado_sensor, estado_com, falla1, falla2
    while True:
        try:
            if mySerial and mySerial.is_open and mySerial.in_waiting > 0:
                raw_linea = mySerial.readline().decode('utf-8', errors='ignore').rstrip()
                if not raw_linea:
                    continue

                linea = verificar_y_extraer(raw_linea)
                if linea is None:
                    print("Trama corrupta descartada en Python:", raw_linea)
                    registrar_evento("Alarma", f"Trama corrupta descartada por Checksum en Python: {raw_linea}")
                    continue

                if linea == "4":
                    print("ALARMA: fallo del sensor de temperatura y humedad")
                    winsound.Beep(1000, 500)
                    if inicio is not None:
                        fallos_sensor.append(time.time() - inicio)
                    if estado_sensor != "FALLO":
                        registrar_evento("Alarma", "Fallo del sensor de temperatura y humedad (Código 4)")
                    estado_sensor = "FALLO"
                elif linea == "6":
                    print("ALARMA: fallo de comunicacion con el satelite")
                    winsound.Beep(500, 500)
                    if inicio is not None:
                        fallos_com.append(time.time() - inicio)
                    if estado_com != "FALLO":
                        registrar_evento("Alarma", "Fallo de comunicación con el satélite (Código 6)")
                    estado_com = "FALLO"
                elif linea == "9":
                    print("AVISO: Arduino Tierra descartó una trama corrupta del satélite")
                    registrar_evento("Alarma", "Arduino Tierra descartó una trama corrupta por Checksum (Código 9)")
                elif linea == "5:1":
                    print("ALARMA: fallo del sensor de distancia 1")
                    winsound.Beep(800, 500)
                    if not falla1:
                        registrar_evento("Alarma", "Fallo del sensor de distancia 1 (Código 5:1)")
                    falla1 = True
                elif linea == "5:2":
                    print("ALARMA: fallo del sensor de distancia 2")
                    winsound.Beep(800, 500)
                    if not falla2:
                        registrar_evento("Alarma", "Fallo del sensor de distancia 2 (Código 5:2)")
                    falla2 = True

                if linea not in ("6", "9"):
                    estado_com = "OK"

                trozos = linea.split(':')

                # 1:T:H
                if len(trozos) == 3 and trozos[0] == '1' and not en_pausa and inicio is not None:
                    temperatura = float(trozos[1])
                    humedad = float(trozos[2])
                    segundos = time.time() - inicio
                    print("Temperatura:", temperatura, "C   Humedad:", humedad, "%")

                    if cortar:
                        eje_x.append(segundos)
                        temperaturas.append(float('nan'))
                        humedades.append(float('nan'))
                        eje_medias.append(segundos)
                        medias.append(float('nan'))
                        cortar = False

                    eje_x.append(segundos)
                    temperaturas.append(temperatura)
                    humedades.append(humedad)
                    estado_sensor = "OK"

                    guardar_en_cola(temperatura)
                    if not media_en_satelite:
                        nueva_media(calcular_media(), segundos)

                # 3:media
                elif len(trozos) == 2 and trozos[0] == '3' and media_en_satelite and not en_pausa and inicio is not None:
                    nueva_media(float(trozos[1]), time.time() - inicio)

                # 2:sensor:angulo:distancia
                elif len(trozos) == 4 and trozos[0] == '2' and inicio is not None:
                    sensor = trozos[1]
                    ang = int(trozos[2])
                    distancia = float(trozos[3])
                    print("Distancia sensor", sensor, "a", ang, "grados:", distancia, "cm")
                    if 0 <= ang <= 360:
                        radar[ang] = distancia
                    if sensor == '1':
                        angulo_actual = ang
                        falla1 = False
                    else:
                        falla2 = False

                # [V3] 8:X:Y:Z (Órbita)
                elif len(trozos) == 4 and trozos[0] == '8' and inicio is not None:
                    orbita_x.append(float(trozos[1]))
                    orbita_y.append(float(trozos[2]))
        except Exception as e:
            print("Error en recepción:", e)
        time.sleep(0.05)

def color(estado):
    return '#16A34A' if estado == "OK" else '#DC2626'

def actualizar_grafica():
    if inicio is not None:
        ahora = time.time() - inicio
        ax.clear()
        ax.set_facecolor(COLOR_GRAFICA)
        if len(eje_x) > 0:
            n = min(len(eje_x), len(temperaturas), len(humedades))
            ax.plot(eje_x[:n], temperaturas[:n], color='#F87171', label='Temp (°C)')
            ax.plot(eje_x[:n], humedades[:n], color='#38BDF8', label='Hum (%)')

            m = min(len(eje_medias), len(medias))
            ax.plot(eje_medias[:m], medias[:m], color='#4ADE80', linestyle='--', label='Media 10')
            ax.axhline(limite, color='#FBBF24', linestyle=':', label='Límite')

            a = min(len(alarmas_x), len(alarmas_y))
            if a > 0:
                ax.plot(alarmas_x[:a], alarmas_y[:a], 'rx', markersize=10, label='Alarma media')
            if len(fallos_sensor) > 0:
                ax.vlines(fallos_sensor, 0, 100, color='red', alpha=0.5, label='Fallo sensor')
            if len(fallos_com) > 0:
                ax.vlines(fallos_com, 0, 100, color='orange', alpha=0.5, label='Fallo com.')

            for k, p in enumerate(pausas):
                fin = p[1] if p[1] is not None else ahora
                ax.axvspan(p[0], fin, color='gray', alpha=0.3, label='Pausa' if k == 0 else None)

        ax.set_xlim(max(0, ahora - VENTANA), max(VENTANA, ahora))
        ax.set_ylim(0, 100)
        ax.set_title('Tª, Humedad y Media', fontsize=10, color='white')
        ax.set_xlabel('Tiempo (s)', color='white')
        ax.tick_params(colors='white')
        for sp in ax.spines.values():
            sp.set_color('#475569')
        ax.grid(True, color='#334155', linestyle='--', alpha=0.6)
        ax.legend(loc='upper left', fontsize=7, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
        canvas.draw()

        # Gráfica 2: Radar 360°
        ax2.clear()
        ax2.set_facecolor(COLOR_GRAFICA)
        ax2.set_ylim(0, 200)
        ax2.set_rticks([50, 100, 150, 200])
        ax2.set_title('Radar 360° (cm)', fontsize=10, color='white')
        ax2.tick_params(colors='white')
        ax2.spines['polar'].set_color('#475569')
        ax2.grid(True, color='#334155', linestyle='--', alpha=0.6)
        angulos = []
        distancias = []
        for grado in range(361):
            if radar[grado] is not None and radar[grado] <= 200:
                angulos.append(math.radians(grado))
                distancias.append(radar[grado])
        ax2.plot(angulos, distancias, color='#4ADE80', marker='.', linestyle='None')
        if angulo_actual is not None:
            r1 = math.radians(angulo_actual)
            r2 = math.radians(angulo_actual + 180)
            ax2.plot([r1, r1], [0, 200], color='#4ADE80')
            ax2.plot([r2, r2], [0, 200], color='#38BDF8')
        canvas2.draw()

        # Gráfica 3: Órbita Ecuatorial 2D [V3]
        linea_orbita.set_data(orbita_x, orbita_y)
        if len(orbita_x) > 0:
            punto_satelite.set_data([orbita_x[-1]], [orbita_y[-1]])
        else:
            punto_satelite.set_data([], [])
        canvas3.draw()

        # Etiquetas de alarmas
        if falla1 and falla2:
            estado_distancia = "FALLO S1 y S2"
        elif falla1:
            estado_distancia = "FALLO S1"
        elif falla2:
            estado_distancia = "FALLO S2"
        else:
            estado_distancia = "OK"
        sensorLabel.config(text="Sensor T/H: " + estado_sensor, bg=color(estado_sensor))
        distanciaLabel.config(text="Distancia: " + estado_distancia, bg=color(estado_distancia))
        comLabel.config(text="Comunicación: " + estado_com, bg=color(estado_com))
        mediaLabel.config(text="Media: " + estado_media, bg=color(estado_media))

    window.after(1000, actualizar_grafica)

# --- FUNCIONES DE BOTONES ---
def Iniciar():
    global inicio, en_pausa, cortar, hilo_iniciado
    global posicion, cantidad, medias_seguidas, angulo_actual
    global estado_sensor, estado_com, estado_media, falla1, falla2

    # [V3] Reseteo completo de todas las listas y estados
    temperaturas.clear()
    humedades.clear()
    eje_x.clear()
    pausas.clear()
    medias.clear()
    eje_medias.clear()
    alarmas_x.clear()
    alarmas_y.clear()
    fallos_sensor.clear()
    fallos_com.clear()
    orbita_x.clear()
    orbita_y.clear()
    for i in range(361):
        radar[i] = None

    posicion = 0
    cantidad = 0
    medias_seguidas = 0
    angulo_actual = None
    en_pausa = False
    cortar = False
    estado_sensor = "OK"
    estado_com = "OK"
    estado_media = "OK"
    falla1 = False
    falla2 = False
    inicio = time.time()

    if mySerial and mySerial.is_open:
        mySerial.reset_input_buffer()
    enviar_con_checksum("1")
    registrar_evento("Comando", "Iniciar / Resetear sistema (1)")

    if not hilo_iniciado:
        hilo_iniciado = True
        threadRecepcion = threading.Thread(target=recepcion, daemon=True)
        threadRecepcion.start()

def Pausar():
    global en_pausa
    enviar_con_checksum("2")
    registrar_evento("Comando", "Pausar T/H (2)")
    if inicio is not None and not en_pausa:
        en_pausa = True
        pausas.append([time.time() - inicio, None])

def Reanudar():
    global en_pausa, cortar
    enviar_con_checksum("3")
    registrar_evento("Comando", "Reanudar T/H (3)")
    if en_pausa:
        en_pausa = False
        cortar = True
        pausas[-1][1] = time.time() - inicio

def PausarDistancia():
    enviar_con_checksum("4")
    registrar_evento("Comando", "Pausar distancia (4)")

def ReanudarDistancia():
    enviar_con_checksum("5")
    registrar_evento("Comando", "Reanudar distancia (5)")

def CambiarPeriodoTH():
    segundos = float(periodoTHEntry.get())
    cmd = "6:" + str(int(segundos * 1000))
    enviar_con_checksum(cmd)
    registrar_evento("Comando", f"Cambiar periodo T/H a {segundos}s ({cmd})")

def CambiarPeriodoDistancia():
    segundos = float(periodoDistanciaEntry.get())
    cmd = "7:" + str(int(segundos * 1000))
    enviar_con_checksum(cmd)
    registrar_evento("Comando", f"Cambiar periodo distancia a {segundos}s ({cmd})")

def Barrido():
    enviar_con_checksum("8")
    registrar_evento("Comando", "Modo barrido activado (8)")

def Apuntar():
    ang = int(anguloEntry.get())
    cmd = "9:" + str(ang)
    enviar_con_checksum(cmd)
    registrar_evento("Comando", f"Apuntar servo a {ang}° ({cmd})")

def CambiarMedia():
    global media_en_satelite
    if modoMedia.get() == 1:
        media_en_satelite = True
        enviar_con_checksum("10:1")
        registrar_evento("Comando", "Cálculo de media en Satélite (10:1)")
    else:
        media_en_satelite = False
        enviar_con_checksum("10:0")
        registrar_evento("Comando", "Cálculo de media en Tierra (10:0)")

def FijarLimite():
    global limite, medias_seguidas
    limite = float(limiteEntry.get())
    medias_seguidas = 0
    registrar_evento("Comando", f"Límite de media fijado en {limite}°C")

def PausarOrbita():
    enviar_con_checksum("11:0")
    registrar_evento("Comando", "Pausar órbita (11:0)")

def ReanudarOrbita():
    enviar_con_checksum("11:1")
    registrar_evento("Comando", "Reanudar órbita (11:1)")

def SimularErrorCS():
    enviar_con_checksum("13")
    registrar_evento("Comando", "Solicitada simulación de error Checksum (13)")

# [V3] Observaciones y ventana de consulta de eventos
def GuardarObservacion():
    texto = obsEntry.get().strip()
    if texto:
        registrar_evento("Observación", texto)
        obsEntry.delete(0, END)

def AbrirEventos():
    ventana_log = Toplevel(window)
    ventana_log.title("Registro de Eventos - Versión 3")
    ventana_log.geometry("760x450")
    ventana_log.configure(bg=COLOR_FONDO)

    filtros = Frame(ventana_log, bg=COLOR_FONDO)
    filtros.pack(fill=X, padx=10, pady=10)

    Label(filtros, text="Tipo:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    combo_tipo = ttk.Combobox(filtros, values=["Todos", "Comando", "Alarma", "Observación"], state="readonly", width=14)
    combo_tipo.set("Todos")
    combo_tipo.pack(side=LEFT, padx=5)

    Label(filtros, text="Fecha/Hora:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    entry_fecha = Entry(filtros, width=18)
    entry_fecha.pack(side=LEFT, padx=5)

    caja_texto = Text(ventana_log, wrap=WORD, font=("Courier", 9), bg=COLOR_GRAFICA, fg="white")
    caja_texto.pack(fill=BOTH, expand=True, padx=10, pady=(0, 10))

    def refrescar_log():
        caja_texto.delete("1.0", END)
        t_sel = combo_tipo.get()
        f_sel = entry_fecha.get().strip()
        if not os.path.exists(FICHERO_EVENTOS):
            caja_texto.insert(END, "Todavía no hay eventos registrados.\n")
            return
        with open(FICHERO_EVENTOS, "r", encoding="utf-8") as f:
            for linea in f:
                partes = [p.strip() for p in linea.split("|")]
                if len(partes) == 3:
                    fecha_ev, tipo_ev, desc_ev = partes
                    if (t_sel == "Todos" or tipo_ev == t_sel) and (f_sel == "" or f_sel in fecha_ev):
                        caja_texto.insert(END, f"[{fecha_ev}] ({tipo_ev.upper()}) -> {desc_ev}\n")

    Button(filtros, text="Filtrar / Actualizar", bg="#3B82F6", fg="white", font=("Arial", 9, "bold"), command=refrescar_log).pack(side=LEFT, padx=5)
    refrescar_log()

# [V3] Cierre limpio de puerto serie y ventana
def CerrarPrograma():
    try:
        if mySerial and mySerial.is_open:
            enviar_con_checksum("2")
            enviar_con_checksum("4")
            enviar_con_checksum("11:0")
            mySerial.close()
    except Exception as e:
        print("Error al cerrar puerto serie:", e)
    registrar_evento("Comando", "Cierre de la aplicación por el usuario")
    window.quit()
    window.destroy()

# --- INTERFAZ GRÁFICA PANORÁMICA (VERSIÓN 3) ---
window = Tk()
window.title("Estación Tierra - Versión 3")
window.configure(bg=COLOR_FONDO)
window.geometry("1380x660")

for c in range(4):
    window.columnconfigure(c, weight=1)
window.rowconfigure(2, weight=1)

tituloLabel = Label(window, text="Panel de Control Satélite - Versión 3", bg=COLOR_FONDO, fg="white", font=("Courier", 18, "bold"))
tituloLabel.grid(row=0, column=0, columnspan=4, padx=5, pady=6, sticky=N + S + E + W)

IniciarButton = Button(window, text="Iniciar / Resetear", bg='#0AAE28', fg="white", font=("Arial", 10, "bold"), command=Iniciar)
IniciarButton.grid(row=1, column=0, padx=5, pady=4, sticky=N + S + E + W)

PausarButton = Button(window, text="Pausar T/H", bg='#DC2626', fg="white", font=("Arial", 10, "bold"), command=Pausar)
PausarButton.grid(row=1, column=1, padx=5, pady=4, sticky=N + S + E + W)

ReanudarButton = Button(window, text="Reanudar T/H", bg='#F59E0B', fg="white", font=("Arial", 10, "bold"), command=Reanudar)
ReanudarButton.grid(row=1, column=2, padx=5, pady=4, sticky=N + S + E + W)

Button(window, text="Consultar Eventos (Log)", bg='#334155', fg="white", font=("Arial", 10, "bold"), command=AbrirEventos).grid(row=1, column=3, padx=5, pady=4, sticky=N + S + E + W)

# --- MARCO CON LAS 3 GRÁFICAS UNA AL LADO DE LA OTRA ---
frame_graficas = Frame(window, bg=COLOR_FONDO)
frame_graficas.grid(row=2, column=0, columnspan=4, padx=5, pady=5, sticky=N + S + E + W)
frame_graficas.columnconfigure(0, weight=2)
frame_graficas.columnconfigure(1, weight=1)
frame_graficas.columnconfigure(2, weight=1)
frame_graficas.rowconfigure(0, weight=1)

# 1. Gráfica Temperatura / Humedad
fig = Figure(figsize=(5.5, 3.2), facecolor=COLOR_FONDO)
ax = fig.add_subplot(111, facecolor=COLOR_GRAFICA)
fig.tight_layout(pad=2.0)
canvas = FigureCanvasTkAgg(fig, master=frame_graficas)
canvas.get_tk_widget().configure(bg=COLOR_FONDO, highlightthickness=0)
canvas.get_tk_widget().grid(row=0, column=0, padx=4, pady=2, sticky=N + S + E + W)

# 2. Gráfica Radar 360°
fig2 = Figure(figsize=(3.5, 3.2), facecolor=COLOR_FONDO)
fig2.subplots_adjust(top=0.84, bottom=0.10)
ax2 = fig2.add_subplot(111, projection='polar', facecolor=COLOR_GRAFICA)
canvas2 = FigureCanvasTkAgg(fig2, master=frame_graficas)
canvas2.get_tk_widget().configure(bg=COLOR_FONDO, highlightthickness=0)
canvas2.get_tk_widget().grid(row=0, column=1, padx=4, pady=2, sticky=N + S + E + W)

# 3. Gráfica Órbita Ecuatorial 2D [V3]
fig3 = Figure(figsize=(3.6, 3.2), facecolor=COLOR_FONDO)
ax3 = fig3.add_subplot(111, facecolor=COLOR_GRAFICA)

carpeta_actual = os.path.dirname(os.path.abspath(__file__))
posibles_imgs = ["tierra.png.jpg", "tierra.png", "tierra.jpg"]
ruta_img = next((os.path.join(carpeta_actual, n) for n in posibles_imgs if os.path.exists(os.path.join(carpeta_actual, n))), None)

if ruta_img:
    img_tierra = plt.imread(ruta_img)
    radio_vis = R_EARTH * 1.135
    im_art = ax3.imshow(img_tierra, extent=[-radio_vis, radio_vis, -radio_vis, radio_vis], zorder=1)
    im_art.set_clip_path(plt.Circle((0, 0), R_EARTH, transform=ax3.transData))
else:
    ax3.add_artist(plt.Circle((0, 0), R_EARTH, color='orange', fill=False, linewidth=2))

linea_orbita, = ax3.plot([], [], color='#38BDF8', linestyle='--', linewidth=1.2, label='Trayectoria', zorder=2)
punto_satelite, = ax3.plot([], [], 'ro', markersize=7, label='Satélite', zorder=3)
ax3.set_xlim(-7.5e6, 7.5e6)
ax3.set_ylim(-7.5e6, 7.5e6)
ax3.set_aspect('equal', 'box')
ax3.set_title("Órbita Ecuatorial (Polo Norte)", fontsize=10, color='white')
ax3.set_xlabel("X (m)", color='white', fontsize=8)
ax3.set_ylabel("Y (m)", color='white', fontsize=8)
ax3.tick_params(colors='white', labelsize=7)
for sp in ax3.spines.values():
    sp.set_color('#475569')
ax3.grid(True, color='#334155', linestyle=':', alpha=0.6)
ax3.legend(loc='upper right', fontsize=7, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
fig3.tight_layout(pad=2.0)

canvas3 = FigureCanvasTkAgg(fig3, master=frame_graficas)
canvas3.get_tk_widget().configure(bg=COLOR_FONDO, highlightthickness=0)
canvas3.get_tk_widget().grid(row=0, column=2, padx=4, pady=2, sticky=N + S + E + W)

# --- CONTROLES INFERIORES ---
controles = Frame(window, bg=COLOR_FONDO)
controles.grid(row=3, column=0, columnspan=4, padx=5, pady=4)

Button(controles, text="Pausar distancia", bg='#DC2626', fg="white", command=PausarDistancia).grid(row=0, column=0, padx=4, pady=3)
Button(controles, text="Reanudar distancia", bg='#F59E0B', fg="white", command=ReanudarDistancia).grid(row=0, column=1, padx=4, pady=3)
Button(controles, text="Modo barrido", bg='#7C3AED', fg="white", command=Barrido).grid(row=0, column=2, padx=4, pady=3)

Label(controles, text="Ángulo (0-180):", bg=COLOR_FONDO, fg="white").grid(row=0, column=3, padx=(8, 2))
anguloEntry = Entry(controles, width=6, justify='center')
anguloEntry.insert(0, "90")
anguloEntry.grid(row=0, column=4)
Button(controles, text="Apuntar", bg='#2563EB', fg="white", command=Apuntar).grid(row=0, column=5, padx=4)

Button(controles, text="Pausar Órbita", bg='#475569', fg="white", command=PausarOrbita).grid(row=0, column=6, padx=4)
Button(controles, text="Reanudar Órbita", bg='#0284C7', fg="white", command=ReanudarOrbita).grid(row=0, column=7, padx=4)
Button(controles, text="Simular Error CS", bg='#B45309', fg="white", command=SimularErrorCS).grid(row=0, column=8, padx=4)

Label(controles, text="Periodo T/H (s, mín 1):", bg=COLOR_FONDO, fg="white").grid(row=1, column=0)
periodoTHEntry = Entry(controles, width=6, justify='center')
periodoTHEntry.insert(0, "3")
periodoTHEntry.grid(row=1, column=1)
Button(controles, text="Cambiar", bg='#2563EB', fg="white", command=CambiarPeriodoTH).grid(row=1, column=2, padx=4, pady=3)

Label(controles, text="Periodo dist. (s, mín 0.15):", bg=COLOR_FONDO, fg="white").grid(row=1, column=3)
periodoDistanciaEntry = Entry(controles, width=6, justify='center')
periodoDistanciaEntry.insert(0, "0.2")
periodoDistanciaEntry.grid(row=1, column=4)
Button(controles, text="Cambiar", bg='#2563EB', fg="white", command=CambiarPeriodoDistancia).grid(row=1, column=5, padx=4, pady=3)

Label(controles, text="Observación:", bg=COLOR_FONDO, fg="white").grid(row=1, column=6, padx=(8, 2))
obsEntry = Entry(controles, width=18)
obsEntry.grid(row=1, column=7)
Button(controles, text="Anotar", bg='#4B5563', fg="white", command=GuardarObservacion).grid(row=1, column=8, padx=4)

Label(controles, text="Media calculada en:", bg=COLOR_FONDO, fg="white").grid(row=2, column=0)
modoMedia = IntVar(value=0)
Radiobutton(controles, text="Tierra", variable=modoMedia, value=0, bg=COLOR_FONDO, fg="white", selectcolor=COLOR_GRAFICA, command=CambiarMedia).grid(row=2, column=1)
Radiobutton(controles, text="Satélite", variable=modoMedia, value=1, bg=COLOR_FONDO, fg="white", selectcolor=COLOR_GRAFICA, command=CambiarMedia).grid(row=2, column=2)

Label(controles, text="Límite media (°C):", bg=COLOR_FONDO, fg="white").grid(row=2, column=3)
limiteEntry = Entry(controles, width=6, justify='center')
limiteEntry.insert(0, "30")
limiteEntry.grid(row=2, column=4)
Button(controles, text="Fijar", bg='#2563EB', fg="white", command=FijarLimite).grid(row=2, column=5, padx=4, pady=3)

# --- FILA INFERIOR: ETIQUETAS DE ESTADO + BOTÓN ROJO CERRAR ---
frame_estado = Frame(window, bg=COLOR_FONDO)
frame_estado.grid(row=4, column=0, columnspan=4, padx=10, pady=(2, 8), sticky=E + W)

Button(frame_estado, text="Cerrar", bg="#DC2626", fg="white", font=("Arial", 9, "bold"), width=12, command=CerrarPrograma).pack(side=LEFT, padx=(0, 15))

sensorLabel = Label(frame_estado, text="Sensor T/H: -", bg="#334155", fg="white", font=("Arial", 9, "bold"), width=22, pady=3)
sensorLabel.pack(side=LEFT, padx=5, expand=True, fill=X)

distanciaLabel = Label(frame_estado, text="Distancia: -", bg="#334155", fg="white", font=("Arial", 9, "bold"), width=22, pady=3)
distanciaLabel.pack(side=LEFT, padx=5, expand=True, fill=X)

comLabel = Label(frame_estado, text="Comunicación: -", bg="#334155", fg="white", font=("Arial", 9, "bold"), width=22, pady=3)
comLabel.pack(side=LEFT, padx=5, expand=True, fill=X)

mediaLabel = Label(frame_estado, text="Media: -", bg="#334155", fg="white", font=("Arial", 9, "bold"), width=22, pady=3)
mediaLabel.pack(side=LEFT, padx=5, expand=True, fill=X)

window.protocol("WM_DELETE_WINDOW", CerrarPrograma)
actualizar_grafica()
window.mainloop()