import tkinter as tk                                                # Interfaz gráfica principal
from tkinter import *                                               # Widgets básicos de Tkinter
from tkinter import messagebox, ttk                                 # Ventanas emergentes y desplegables
import serial                                                       # Comunicación por puerto serie con Arduino Tierra
import time                                                         # Control segundos transcurridos
from datetime import datetime                                       # Fecha y hora para el registro de eventos
import math                                                         # Funciones matemáticas
import os                                                           # Comprobación de ficheros (eventos, caja negra, Tierra)
import matplotlib.pyplot as plt                                       # Para el círculo/imagen de la Tierra en la órbita
from matplotlib.figure import Figure                                # Contenedor de gráficas de Matplotlib
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg 

# Configuramos el puerto serie:
device = 'COM6'
try:
    mySerial = serial.Serial(device, 9600) # Abre el puerto a 9600 baudios
except:
    mySerial = None

# Paleta de colores de la interfaz y estados
COLOR_FONDO = "#143833"
COLOR_GRAFICA_INTERIOR = "#1E293B"
COLOR_OK = "#16A34A"         # Verde: funcionando
COLOR_PAUSA = "#D97706"      # Amarillo: parado por elección del controlador
COLOR_FALLO = "#DC2626"      # Rojo: alarma o fallo
COLOR_RECUPERADO = "#0284C7" # Azul: error corregido, listo para reanudar
COLOR_NEUTRO = "#334155"     # Gris pizarra: en espera antes de iniciar

# Ficheros persistentes dentro de la misma carpeta del script (v4)
CARPETA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
FICHERO_EVENTOS = os.path.join(CARPETA_SCRIPT, "eventos_satelite.txt")
FICHERO_CAJA_NEGRA = os.path.join(CARPETA_SCRIPT, "caja_negra.txt")

# Variables para almacenar datos y tiempo real (solo últimas 10 tomas en gráfica T/H)
temperaturas = []
humedad = []
medias_temp = []
eje_x = []
eje_x_med = []

# Variables para la órbita 2D del satélite
R_EARTH = 6371000.0
orbita_x = []
orbita_y = []

# Cola circular de 10 elementos en Tierra
cola_circular_tierra = [0.0] * 10
indice_cola = 0
total_en_cola = 0
calcular_en_satelite = False

# Variables para control independiente de subsistemas y alarmas
tiempo_inicio = None
th_pausado = False
radar_pausado = False
orbita_pausada = False
sistema_pausado = False
alarma_activa = False
tipo_alarma_activa = None  # 'TH', 'RADAR', 'MEDIA', 'COM'
contador_medias_altas_tierra = 0

# Datos y modo para el radar
angulos_radar = []
distancias_radar = []
modo_radar_actual = "AUTO"  # "AUTO", "TRACK", "FIJADO"
angulo_fijado_usuario = None

# --- FUNCIONES DE CHECKSUM ---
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
        actualizar_indicador(lbl_estado_com, "Com: SIN PUERTO", COLOR_FALLO)
        return False

def verificar_y_extraer(trama):
    """Verifica el checksum recibido. Devuelve el mensaje limpio o None si está corrupto."""
    if '*' not in trama:
        return None
    payload, cs_recibido = trama.rsplit('*', 1)
    if calcular_checksum(payload) == cs_recibido.strip().upper():
        return payload
    return None

# --- FUNCIONES DE INDICADORES DE ESTADO Y SINCRONIZACIÓN DE BOTONES ---
def actualizar_indicador(etiqueta, texto, color_bg):
    etiqueta.config(text=texto, bg=color_bg)

def actualizar_apariencia_botones_toggle():
    """Sincroniza el texto y color de cada botón individual entre Parar y Reanudar."""
    if th_pausado:
        BButtonTH.config(text="Reanudar T/H", bg="#15803D")
    else:
        BButtonTH.config(text="Parar T/H", bg="#BC0C0C")

    if radar_pausado:
        BButtonRadar.config(text="Reanudar Radar", bg="#15803D")
    else:
        BButtonRadar.config(text="Parar Radar", bg="#DC2626")

    if orbita_pausada:
        BButtonOrbita.config(text="Reanudar Órb.", bg="#15803D")
    else:
        BButtonOrbita.config(text="Parar Órb.", bg="#B91C1C")

def parpadear_heartbeat():
    """Enciende el indicador de latido en verde brillante durante 220 ms al recibir heartbeat."""
    lbl_heartbeat.config(text="♥ LATIDO", bg="#22C55E", fg="#052E16")
    window.after(220, lambda: lbl_heartbeat.config(text="♡ LATIDO", bg="#1E293B", fg="#94A3B8"))

# --- LIMITACIÓN A LAS ÚLTIMAS 10 TOMAS EN LA GRÁFICA T/H ---
def recortar_ultimas_10_th():
    """Mantiene en memoria gráfica únicamente las últimas 10 muestras válidas de T, H y Media."""
    while len(eje_x) > 10:
        eje_x.pop(0)
        temperaturas.pop(0)
        if humedad:
            humedad.pop(0)
    while len(eje_x_med) > 10:
        eje_x_med.pop(0)
        medias_temp.pop(0)

# --- FUNCIONES DE ETIQUETAS TRANSLÚCIDAS EN PUNTOS ---
def actualizar_etiquetas_th():
    """Coloca etiquetas pequeñas y translúcidas justo en máx (rojo), mín (azul) y último (amarillo)."""
    validos_t = [(x, y) for x, y in zip(eje_x, temperaturas) if y is not None]
    validos_h = [(x, y) for x, y in zip(eje_x, humedad) if y is not None]

    if validos_t:
        max_t = max(validos_t, key=lambda p: p[1])
        min_t = min(validos_t, key=lambda p: p[1])
        ult_t = validos_t[-1]

        lbl_t_max.xy = max_t
        lbl_t_max.set_text(f"{max_t[1]:.1f}")
        lbl_t_max.set_visible(True)

        lbl_t_min.xy = min_t
        lbl_t_min.set_text(f"{min_t[1]:.1f}")
        lbl_t_min.set_visible(True)

        lbl_t_ult.xy = ult_t
        lbl_t_ult.set_text(f"{ult_t[1]:.1f}")
        lbl_t_ult.set_visible(True)
    else:
        lbl_t_max.set_visible(False)
        lbl_t_min.set_visible(False)
        lbl_t_ult.set_visible(False)

    if validos_h:
        max_h = max(validos_h, key=lambda p: p[1])
        min_h = min(validos_h, key=lambda p: p[1])
        ult_h = validos_h[-1]

        lbl_h_max.xy = max_h
        lbl_h_max.set_text(f"{max_h[1]:.1f}")
        lbl_h_max.set_visible(True)

        lbl_h_min.xy = min_h
        lbl_h_min.set_text(f"{min_h[1]:.1f}")
        lbl_h_min.set_visible(True)

        lbl_h_ult.xy = ult_h
        lbl_h_ult.set_text(f"{ult_h[1]:.1f}")
        lbl_h_ult.set_visible(True)
    else:
        lbl_h_max.set_visible(False)
        lbl_h_min.set_visible(False)
        lbl_h_ult.set_visible(False)

def actualizar_etiquetas_radar():
    """Coloca etiquetas pequeñas y translúcidas en el punto más cercano (rojo) y último (amarillo)."""
    if distancias_radar and angulos_radar:
        idx_min = min(range(len(distancias_radar)), key=lambda i: distancias_radar[i])
        ang_min = angulos_radar[idx_min]
        dist_min = distancias_radar[idx_min]

        ang_ult = angulos_radar[-1]
        dist_ult = distancias_radar[-1]

        lbl_rad_min.xy = (ang_min, dist_min)
        lbl_rad_min.set_text(f"{dist_min:.1f}")
        lbl_rad_min.set_visible(True)

        lbl_rad_ult.xy = (ang_ult, dist_ult)
        lbl_rad_ult.set_text(f"{dist_ult:.1f}")
        lbl_rad_ult.set_visible(True)
    else:
        lbl_rad_min.set_visible(False)
        lbl_rad_ult.set_visible(False)

# --- FUNCIONES DE REGISTRO DE EVENTOS Y CAJA NEGRA ---
def registrar_evento(tipo_evento, descripcion):
    """Guarda un evento (Comando, Alarma u Observación) con fecha y hora en eventos_satelite.txt."""
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea_log = f"{fecha_hora} | {tipo_evento} | {descripcion}\n"
    try:
        with open(FICHERO_EVENTOS, "a", encoding="utf-8") as f:
            f.write(linea_log)
    except Exception as e:
        print(f"Error al guardar evento: {e}")

def guardar_caja_negra(seccion, contenido):
    """Guarda los datos descargados de la Caja Negra del satélite en caja_negra.txt."""
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea_bb = f"[{fecha_hora}] {seccion}: {contenido}\n"
    try:
        with open(FICHERO_CAJA_NEGRA, "a", encoding="utf-8") as f:
            f.write(linea_bb)
    except Exception as e:
        print(f"Error al guardar caja negra: {e}")

def guardar_observacion():
    texto = entrada_observacion.get().strip()
    if texto:
        registrar_evento("Observación", texto)
        entrada_observacion.delete(0, tk.END)
        tituloLabel.config(text="Observación registrada en historial", fg="white")

def abrir_ventana_eventos():
    ventana_log = Toplevel(window)
    ventana_log.title("Registro de Eventos y Caja Negra - Versión 4")
    ventana_log.geometry("780x470")
    ventana_log.configure(bg=COLOR_FONDO)

    frame_filtros = Frame(ventana_log, bg=COLOR_FONDO)
    frame_filtros.pack(fill=X, padx=10, pady=10)

    Label(frame_filtros, text="Archivo:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    combo_archivo = ttk.Combobox(frame_filtros, values=["Eventos (eventos_satelite.txt)", "Caja Negra (caja_negra.txt)"], state="readonly", width=27)
    combo_archivo.set("Eventos (eventos_satelite.txt)")
    combo_archivo.pack(side=LEFT, padx=5)

    Label(frame_filtros, text="Tipo:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    combo_tipo = ttk.Combobox(frame_filtros, values=["Todos", "Comando", "Alarma", "Observación"], state="readonly", width=13)
    combo_tipo.set("Todos")
    combo_tipo.pack(side=LEFT, padx=5)

    Label(frame_filtros, text="Fecha:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    entrada_fecha = Entry(frame_filtros, width=12)
    entrada_fecha.pack(side=LEFT, padx=5)

    texto_eventos = Text(ventana_log, wrap=WORD, font=("Courier", 9), bg="#1E293B", fg="white")
    texto_eventos.pack(fill=BOTH, expand=True, padx=10, pady=(0, 10))

    def actualizar_lista():
        texto_eventos.delete("1.0", tk.END)
        archivo_sel = combo_archivo.get()
        tipo_sel = combo_tipo.get()
        fecha_sel = entrada_fecha.get().strip()

        if "Caja Negra" in archivo_sel:
            if not os.path.exists(FICHERO_CAJA_NEGRA):
                texto_eventos.insert(tk.END, "Todavía no hay descargas de Caja Negra registradas.\n")
                return
            with open(FICHERO_CAJA_NEGRA, "r", encoding="utf-8") as f:
                for linea in f:
                    if fecha_sel == "" or fecha_sel in linea:
                        texto_eventos.insert(tk.END, linea)
        else:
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

    Button(frame_filtros, text="Actualizar", bg="#3B82F6", fg="white", font=("Arial", 9, "bold"), command=actualizar_lista).pack(side=LEFT, padx=5)
    actualizar_lista()

# --- FUNCIONES DE CÁLCULO, ALARMAS Y RECUPERACIÓN ---
def calcular_media_tierra(nueva_temp):
    global indice_cola, total_en_cola 
    cola_circular_tierra[indice_cola] = nueva_temp
    indice_cola = (indice_cola + 1) % 10
    if total_en_cola < 10:
        total_en_cola += 1
    return sum(cola_circular_tierra[:total_en_cola]) / total_en_cola

def comprobar_alarma_temperatura(valor_media):
    global contador_medias_altas_tierra, alarma_activa, tipo_alarma_activa
    try:
        limite = float(entrada_max_temp.get())
    except:
        limite = 30.0

    if valor_media > limite:
        contador_medias_altas_tierra += 1
        if contador_medias_altas_tierra >= 3:
            actualizar_indicador(lbl_estado_media, "Media: ALARMA", COLOR_FALLO)
            activar_parada_por_alarma(f"ALARMA 3 medias consecutivas > {limite}°C", "MEDIA")
    else:
        contador_medias_altas_tierra = 0
        if alarma_activa and tipo_alarma_activa == "MEDIA":
            notificar_alarma_corregida("MEDIA", "Media de temperatura normalizada")
        elif not alarma_activa:
            actualizar_indicador(lbl_estado_media, "Media: OK", COLOR_OK)

def activar_parada_por_alarma(mensaje_alarma, origen="GENERAL"):
    global sistema_pausado, th_pausado, radar_pausado, orbita_pausada, alarma_activa, tipo_alarma_activa
    if not alarma_activa:
        alarma_activa = True
        tipo_alarma_activa = origen
        sistema_pausado = True
        th_pausado = True
        radar_pausado = True
        orbita_pausada = True
        actualizar_apariencia_botones_toggle()
        enviar_con_checksum("3:2")
        registrar_evento("Alarma", mensaje_alarma)
        tituloLabel.config(text=mensaje_alarma, fg="#F87171")
        window.bell()
        messagebox.showwarning("Alarma del Sistema", mensaje_alarma)

def notificar_alarma_corregida(origen, descripcion_recuperacion):
    """Desactiva el estado de bloqueo de alarma y avisa al controlador para que pulse Reanudar."""
    global alarma_activa, tipo_alarma_activa
    if alarma_activa and (tipo_alarma_activa == origen or tipo_alarma_activa is None):
        alarma_activa = False
        tipo_alarma_activa = None
        registrar_evento("Alarma", f"RECUPERADO: {descripcion_recuperacion}")
        tituloLabel.config(text=f"✔ {descripcion_recuperacion} — Pulsa REANUDAR para continuar", fg="#38BDF8")
        window.bell()

        if origen == "TH":
            actualizar_indicador(lbl_estado_th, "T/H: LISTO", COLOR_RECUPERADO)
        elif origen == "RADAR":
            actualizar_indicador(lbl_estado_radar, "Radar: LISTO", COLOR_RECUPERADO)
        elif origen == "MEDIA":
            actualizar_indicador(lbl_estado_media, "Media: LISTO", COLOR_RECUPERADO)
        elif origen == "COM":
            actualizar_indicador(lbl_estado_com, "Com: LISTO", COLOR_RECUPERADO)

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

                    # CÓDIGO 9: Heartbeat recibido del Satélite
                    if codigo == '9':
                        parpadear_heartbeat()
                        if not (alarma_activa and tipo_alarma_activa == "COM"):
                            actualizar_indicador(lbl_estado_com, "Com: OK", COLOR_OK)
                        continue

                    if codigo not in ('88', '99', '90'):
                        if not (alarma_activa and tipo_alarma_activa == "COM"):
                            actualizar_indicador(lbl_estado_com, "Com: OK", COLOR_OK)

                    # CÓDIGO 1: Temperatura y Humedad -> "1:temp:hum"
                    if codigo == '1' and len(trozos) >= 3 and not sistema_pausado and not th_pausado:
                        if tiempo_inicio is None:
                            tiempo_inicio = time.time()
                        t_actual = round(time.time() - tiempo_inicio, 1)

                        temp_valor = float(trozos[1])
                        hum_valor = float(trozos[2])

                        eje_x.append(t_actual)
                        temperaturas.append(temp_valor)
                        humedad.append(hum_valor)
                        actualizar_indicador(lbl_estado_th, "T/H: OK", COLOR_OK)

                        if not calcular_en_satelite:
                            media_val = calcular_media_tierra(temp_valor)
                            eje_x_med.append(t_actual)
                            medias_temp.append(media_val)
                            comprobar_alarma_temperatura(media_val)

                        recortar_ultimas_10_th()
                        linea_temp.set_data(eje_x, temperaturas)
                        linea_hum.set_data(eje_x, humedad)
                        linea_med.set_data(eje_x_med, medias_temp)
                        actualizar_etiquetas_th()
                        if eje_x:
                            ax.set_xlim(max(0, eje_x[0] - 1), max(20, eje_x[-1] + 3))
                        ax.set_ylim(0, 100)
                        canvas.draw()

                    # CÓDIGO 4: Media enviada desde el Satélite -> "4:media"
                    elif codigo == '4' and len(trozos) >= 2 and not sistema_pausado and not th_pausado:
                        if calcular_en_satelite:
                            if tiempo_inicio is None:
                                tiempo_inicio = time.time()
                            t_actual = round(time.time() - tiempo_inicio, 1)
                            media_val = float(trozos[1])

                            eje_x_med.append(t_actual)
                            medias_temp.append(media_val)
                            recortar_ultimas_10_th()
                            linea_med.set_data(eje_x_med, medias_temp)
                            canvas.draw()

                    # CÓDIGO 2: Distancia y Ángulo para el Radar -> "2:dist:angulo"
                    elif codigo == '2' and len(trozos) >= 3 and not sistema_pausado and not radar_pausado:
                        dist_val = float(trozos[1])
                        ang_grados = float(trozos[2])
                        ang_rad = math.radians(ang_grados)

                        if modo_radar_actual == "AUTO":
                            actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)
                        elif modo_radar_actual == "FIJADO":
                            actualizar_indicador(lbl_estado_radar, f"Radar: {int(ang_grados)}°", "#2563EB")

                        if dist_val > 0:
                            angulos_radar.append(ang_rad)
                            distancias_radar.append(dist_val)
                            if len(angulos_radar) > 15:
                                angulos_radar.pop(0)
                                distancias_radar.pop(0)

                        r_lim = max(100, max(distancias_radar) + 10) if distancias_radar else 100
                        puntos_radar.set_data(angulos_radar, distancias_radar)
                        linea_barrido.set_data([0, ang_rad], [0, r_lim])
                        if modo_radar_actual == "FIJADO" and angulo_fijado_usuario is not None:
                            linea_fijada.set_data([0, math.radians(angulo_fijado_usuario)], [0, r_lim])
                        ax_radar.set_ylim(0, r_lim)
                        actualizar_etiquetas_radar()
                        canvas.draw()

                    # DESCARGA DE CAJA NEGRA -> BB_TH / BB_T10 / BB_RAD
                    elif codigo == 'BB_TH' and len(trozos) >= 7:
                        resumen = (f"Temp Máx={trozos[1]}°C, Mín={trozos[2]}°C, Última={trozos[3]}°C | "
                                   f"Hum Máx={trozos[4]}%, Mín={trozos[5]}%, Última={trozos[6]}%")
                        guardar_caja_negra("RESUMEN T/H OFFLINE (7s)", resumen)
                        registrar_evento("Observación", "Descarga de resumen T/H de Caja Negra recibida")

                    elif codigo == 'BB_T10' and len(trozos) >= 2:
                        valores_str = trozos[1].split(',')
                        guardar_caja_negra("ÚLTIMAS 10 TEMPERATURAS OFFLINE", trozos[1])
                        if tiempo_inicio is None:
                            tiempo_inicio = time.time()
                        t_base = round(time.time() - tiempo_inicio, 1)
                        n_pts = len(valores_str)
                        for idx_p, val_s in enumerate(valores_str):
                            try:
                                val_f = float(val_s)
                                t_pt = round(max(0.0, t_base - (n_pts - 1 - idx_p) * 7.0), 1)
                                eje_x.append(t_pt)
                                temperaturas.append(val_f)
                                humedad.append(None)
                            except ValueError:
                                pass
                        recortar_ultimas_10_th()
                        linea_temp.set_data(eje_x, temperaturas)
                        actualizar_etiquetas_th()
                        if eje_x:
                            ax.set_xlim(max(0, eje_x[0] - 1), max(20, eje_x[-1] + 3))
                        canvas.draw_idle()

                    elif codigo == 'BB_RAD' and len(trozos) >= 2:
                        guardar_caja_negra("ÚLTIMO BARRIDO RADAR (0°-180°)", trozos[1])
                        tituloLabel.config(text="Caja Negra descargada en caja_negra.txt", fg="#38BDF8")

                    # ESTADO DE TARGET LOCK DESDE EL SATÉLITE
                    elif codigo == 'Lock' and len(trozos) >= 2:
                        if modo_radar_actual == "TRACK":
                            if trozos[1] == '1':
                                ang_obj = trozos[2] if len(trozos) >= 3 else "?"
                                linea_barrido.set_color('#F87171')
                                actualizar_indicador(lbl_estado_radar, f"LOCK: {ang_obj}°", "#DC2626")
                                tituloLabel.config(text=f"TARGET LOCK: Objetivo enganchado en {ang_obj}°", fg="#F87171")
                            else:
                                linea_barrido.set_color('#38BDF8')
                                actualizar_indicador(lbl_estado_radar, "Radar: TRACK", "#2563EB")
                                tituloLabel.config(text="Radar: Modo seguimiento buscando (< 40 cm)", fg="white")
                            canvas.draw()

                    # CÓDIGO 7: Posición Orbital -> "7:X:Y:Z"
                    elif codigo == '7' and len(trozos) >= 4 and not sistema_pausado and not orbita_pausada:
                        x_pos = float(trozos[1])
                        y_pos = float(trozos[2])

                        orbita_x.append(x_pos)
                        orbita_y.append(y_pos)
                        actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)

                        linea_orbita.set_data(orbita_x, orbita_y)
                        punto_satelite.set_data([x_pos], [y_pos])
                        canvas.draw()

                    # ALARMAS Y RECUPERACIONES DESDE ARDUINO
                    elif codigo == '3':
                        actualizar_indicador(lbl_estado_th, "T/H: FALLO", COLOR_FALLO)
                        activar_parada_por_alarma("ALARMA: Fallo en sensor Temperatura/Humedad", "TH")
                    elif codigo == '30':
                        notificar_alarma_corregida("TH", "Sensor Temperatura/Humedad corregido")
                    elif codigo == '5':
                        actualizar_indicador(lbl_estado_radar, "Radar: FALLO", COLOR_FALLO)
                        activar_parada_por_alarma("ALARMA: Fallo en sensor de Distancia", "RADAR")
                    elif codigo == '50':
                        notificar_alarma_corregida("RADAR", "Sensor de Distancia corregido")
                    elif codigo == '6':
                        actualizar_indicador(lbl_estado_media, "Media: ALARMA", COLOR_FALLO)
                        activar_parada_por_alarma("ALARMA SATÉLITE: 3 medias consecutivas excesivas", "MEDIA")
                    elif codigo == '60':
                        notificar_alarma_corregida("MEDIA", "Media de temperatura en rango normal")
                    elif codigo == '88':
                        registrar_evento("Alarma", "Arduino Tierra descartó un mensaje corrupto del Satélite")
                        tituloLabel.config(text="Aviso: Trama corrupta descartada en Tierra", fg="#FBBF24")
                    elif codigo == '99':
                        actualizar_indicador(lbl_estado_com, "Com: FALLO", COLOR_FALLO)
                        activar_parada_por_alarma("ALARMA: Pérdida de comunicación con el Satélite", "COM")
                    elif codigo == '90':
                        notificar_alarma_corregida("COM", "Enlace con Satélite restablecido")

                except Exception as e:
                    print(f"Error al procesar la línea: {e}")

    window.after(200, leer_datos)

# --- FUNCIONES DE VALIDACIÓN Y CONTROL INDIVIDUAL ALTERNABLE ---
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

# BOTÓN INICIAR
def AClick():
    global temperaturas, humedad, medias_temp, eje_x, eje_x_med
    global angulos_radar, distancias_radar, orbita_x, orbita_y
    global tiempo_inicio, sistema_pausado, th_pausado, radar_pausado, orbita_pausada, alarma_activa, tipo_alarma_activa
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
    th_pausado = False
    radar_pausado = False
    orbita_pausada = False
    alarma_activa = False
    tipo_alarma_activa = None
    actualizar_apariencia_botones_toggle()

    linea_temp.set_data([], [])
    linea_hum.set_data([], [])
    linea_med.set_data([], [])
    puntos_radar.set_data([], [])
    linea_barrido.set_data([], [])
    linea_orbita.set_data([], [])
    punto_satelite.set_data([], [])
    actualizar_etiquetas_th()
    actualizar_etiquetas_radar()
    ax.set_xlim(0, 20)
    ax.set_ylim(0, 50)
    canvas.draw()

    if mySerial and mySerial.is_open:
        mySerial.reset_input_buffer()
        enviar_con_checksum("Inicio")
        registrar_evento("Comando", "Inicio / Reseteo del sistema")
        tituloLabel.config(text="Gráfica Iniciada (Reseteada)", fg="white")
        actualizar_indicador(lbl_estado_th, "T/H: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_media, "Media: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_com, "Com: OK", COLOR_OK)
    else:
        registrar_evento("Alarma", "Error: El puerto serie no está abierto al pulsar Iniciar")
        tituloLabel.config(text="Error: El puerto serie no está abierto", fg="#F87171")
        actualizar_indicador(lbl_estado_com, "Com: SIN PUERTO", COLOR_FALLO)

# BOTÓN ALTERNABLE PARAR / REANUDAR T/H
def ToggleTHClick():
    global th_pausado, sistema_pausado, alarma_activa, tipo_alarma_activa, contador_medias_altas_tierra
    if tiempo_inicio is None:
        AClick()
        return

    if not th_pausado:
        th_pausado = True
        if enviar_con_checksum("8:0"):
            registrar_evento("Comando", "Parar recepción T/H (8:0)")
            tituloLabel.config(text="Recepción T/H Parada", fg="white")
            actualizar_indicador(lbl_estado_th, "T/H: PAUSA", COLOR_PAUSA)
    else:
        if len(eje_x) > 0:
            t_hueco = round(time.time() - tiempo_inicio, 1)
            eje_x.append(t_hueco)
            temperaturas.append(None)
            humedad.append(None)
        if len(eje_x_med) > 0:
            t_hueco = round(time.time() - tiempo_inicio, 1)
            eje_x_med.append(t_hueco)
            medias_temp.append(None)
        recortar_ultimas_10_th()

        th_pausado = False
        sistema_pausado = False
        if tipo_alarma_activa in ("TH", "MEDIA"):
            alarma_activa = False
            tipo_alarma_activa = None
        contador_medias_altas_tierra = 0

        if enviar_con_checksum("8:1"):
            registrar_evento("Comando", "Reanudar recepción T/H (8:1)")
            tituloLabel.config(text="Recepción T/H Reanudada", fg="white")
            actualizar_indicador(lbl_estado_th, "T/H: OK", COLOR_OK)
            actualizar_indicador(lbl_estado_media, "Media: OK", COLOR_OK)

    actualizar_apariencia_botones_toggle()

# BOTÓN ALTERNABLE PARAR / REANUDAR RADAR
def ToggleRadarClick():
    global radar_pausado, sistema_pausado, alarma_activa, tipo_alarma_activa
    if tiempo_inicio is None:
        AClick()
        return

    if not radar_pausado:
        radar_pausado = True
        if enviar_con_checksum("4:0"):
            registrar_evento("Comando", "Parar recepción Radar (4:0)")
            tituloLabel.config(text="Recepción Radar Parada", fg="white")
            actualizar_indicador(lbl_estado_radar, "Radar: PAUSA", COLOR_PAUSA)
    else:
        radar_pausado = False
        sistema_pausado = False
        if tipo_alarma_activa == "RADAR":
            alarma_activa = False
            tipo_alarma_activa = None

        if enviar_con_checksum("4:1"):
            registrar_evento("Comando", "Reanudar recepción Radar (4:1)")
            tituloLabel.config(text="Recepción Radar Reanudada", fg="white")
            actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)

    actualizar_apariencia_botones_toggle()

# BOTÓN ALTERNABLE PARAR / REANUDAR ÓRBITA
def ToggleOrbitaClick():
    global orbita_pausada, sistema_pausado
    if tiempo_inicio is None:
        AClick()
        return

    if not orbita_pausada:
        orbita_pausada = True
        if enviar_con_checksum("6:0"):
            registrar_evento("Comando", "Órbita Pausada (6:0)")
            tituloLabel.config(text="Órbita Pausada", fg="white")
            actualizar_indicador(lbl_estado_orbita, "Órbita: PAUSA", COLOR_PAUSA)
    else:
        orbita_pausada = False
        sistema_pausado = False
        if enviar_con_checksum("6:1"):
            registrar_evento("Comando", "Órbita Reanudada (6:1)")
            tituloLabel.config(text="Órbita Reanudada", fg="white")
            actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)

    actualizar_apariencia_botones_toggle()

# BOTÓN REANUDAR TODO
def CClick():
    global sistema_pausado, th_pausado, radar_pausado, orbita_pausada, alarma_activa, tipo_alarma_activa, contador_medias_altas_tierra
    if tiempo_inicio is None:
        AClick()
        return

    if th_pausado:
        if len(eje_x) > 0:
            t_hueco = round(time.time() - tiempo_inicio, 1)
            eje_x.append(t_hueco)
            temperaturas.append(None)
            humedad.append(None)
        if len(eje_x_med) > 0:
            t_hueco = round(time.time() - tiempo_inicio, 1)
            eje_x_med.append(t_hueco)
            medias_temp.append(None)
        recortar_ultimas_10_th()

    sistema_pausado = False
    th_pausado = False
    radar_pausado = False
    orbita_pausada = False
    alarma_activa = False
    tipo_alarma_activa = None
    contador_medias_altas_tierra = 0
    actualizar_apariencia_botones_toggle()

    ok1 = enviar_con_checksum("3:3")
    ok2 = enviar_con_checksum("8:1")
    ok3 = enviar_con_checksum("4:1")
    ok4 = enviar_con_checksum("6:1")
    if ok1 and ok2 and ok3 and ok4:
        registrar_evento("Comando", "Reanudar todo: T/H, Radar y Órbita (3:3, 8:1, 4:1, 6:1)")
        tituloLabel.config(text="Recepción Total Reanudada", fg="white")
        actualizar_indicador(lbl_estado_th, "T/H: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_media, "Media: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_com, "Com: OK", COLOR_OK)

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

def aplicar_angulo_fijado(grados):
    global modo_radar_actual, angulo_fijado_usuario
    grados = max(0, min(180, int(round(grados))))
    modo_radar_actual = "FIJADO"
    angulo_fijado_usuario = grados

    entrada_angulo.delete(0, tk.END)
    entrada_angulo.insert(0, str(grados))

    r_lim = ax_radar.get_ylim()[1]
    linea_fijada.set_data([0, math.radians(grados)], [0, r_lim])
    linea_barrido.set_color('#FACC15')

    if enviar_con_checksum(f"2:{grados}"):
        registrar_evento("Comando", f"Servo fijado a {grados}° (2:{grados})")
        tituloLabel.config(text=f"Radar fijo en {grados}° (TRACK desactivado)", fg="#FACC15")
        actualizar_indicador(lbl_estado_radar, f"Radar: {grados}°", "#2563EB")
    canvas.draw_idle()

def fijar_angulo_servo():
    grados = leer_entero(entrada_angulo, "Ángulo Servo", 0, 180)
    if grados is not None:
        aplicar_angulo_fijado(grados)

def activar_barrido_servo():
    global modo_radar_actual, angulo_fijado_usuario
    modo_radar_actual = "AUTO"
    angulo_fijado_usuario = None
    linea_fijada.set_data([], [])
    linea_barrido.set_color('#4ADE80')
    if enviar_con_checksum("2:AUTO"):
        registrar_evento("Comando", "Radar en modo barrido (2:AUTO)")
        tituloLabel.config(text="Radar en modo barrido automático", fg="white")
        actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)
    canvas.draw_idle()

def activar_track_servo():
    global modo_radar_actual, angulo_fijado_usuario
    modo_radar_actual = "TRACK"
    angulo_fijado_usuario = None
    linea_fijada.set_data([], [])
    linea_barrido.set_color('#38BDF8')
    if enviar_con_checksum("2:TRACK"):
        registrar_evento("Comando", "Radar en modo seguimiento (2:TRACK)")
        tituloLabel.config(text="Radar en modo seguimiento (< 40 cm)", fg="#38BDF8")
        actualizar_indicador(lbl_estado_radar, "Radar: TRACK", "#2563EB")
    canvas.draw_idle()

def al_hacer_clic_radar(event):
    if event.inaxes != ax_radar or event.xdata is None:
        return
    grados = math.degrees(event.xdata)
    if grados < 0:
        grados += 360
    if 0 <= grados <= 180:
        aplicar_angulo_fijado(grados)
    elif 180 < grados <= 270:
        aplicar_angulo_fijado(180)
    else:
        aplicar_angulo_fijado(0)

def simular_error_cs():
    if enviar_con_checksum("Corromper"):
        registrar_evento("Comando", "Simulación de error Checksum solicitada (Corromper)")
        tituloLabel.config(text="Enviada orden de simular corrupción CS", fg="#FBBF24")

def MediaSateliteClick():
    global calcular_en_satelite
    calcular_en_satelite = True
    if enviar_con_checksum("10:1"):
        registrar_evento("Comando", "Cálculo de media cambiado a Satélite (10:1)")
        tituloLabel.config(text="Modo Media: Satélite (10:1)", fg="white")

def MediaTierraClick():
    global calcular_en_satelite
    calcular_en_satelite = False
    if enviar_con_checksum("10:0"):
        registrar_evento("Comando", "Cálculo de media cambiado a Tierra (10:0)")
        tituloLabel.config(text="Modo Media: Tierra (10:0)", fg="white")

def enviar_max_temp():
    valor = entrada_max_temp.get().strip()
    if valor and enviar_con_checksum(f"MaxTemp:{valor}"):
        registrar_evento("Comando", f"Nuevo límite Tª máxima: {valor}°C")
        tituloLabel.config(text=f"Límite Tª Alarma: {valor}°C", fg="white")

def cerrar_programa():
    try:
        if mySerial and mySerial.is_open:
            enviar_con_checksum("3:2")
            mySerial.close()
    except Exception as e:
        print(f"Error al cerrar el puerto serie: {e}")
    
    registrar_evento("Comando", "Cierre de la aplicación por el usuario")
    window.quit()
    window.destroy()

# Configuramos la ventana de la interfaz panorámica:
window = Tk()
window.title("Control y Monitorización Arduino - Versión 4")
window.geometry("1440x630")
window.configure(bg=COLOR_FONDO)

window.rowconfigure(0, weight=0)
for r in range(1, 13):
    window.rowconfigure(r, weight=1)
window.rowconfigure(13, weight=0)
window.columnconfigure(0, weight=1)
window.columnconfigure(1, weight=4)

# --- FILA 0: CUADRO HEARTBEAT + TÍTULO + INDICADORES DE ESTADO ---
frame_superior = Frame(window, bg=COLOR_FONDO)
frame_superior.grid(row=0, column=0, columnspan=2, padx=10, pady=(6, 2), sticky="ew")

lbl_heartbeat = Label(
    frame_superior,
    text="♡ LATIDO",
    font=("Arial", 9, "bold"),
    bg="#1E293B",
    fg="#94A3B8",
    width=11,
    pady=4,
    relief="ridge",
    bd=2
)
lbl_heartbeat.pack(side=LEFT, padx=(0, 12))

tituloLabel = Label(frame_superior, text="Pulsa Iniciar para empezar", font=("Courier", 11, "bold"), bg=COLOR_FONDO, fg="white", anchor="w")
tituloLabel.pack(side=LEFT, fill=X, expand=True)

frame_estados = Frame(frame_superior, bg=COLOR_FONDO)
frame_estados.pack(side=RIGHT)

lbl_estado_th = Label(frame_estados, text="T/H: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=13, pady=4, relief="ridge", bd=1)
lbl_estado_th.pack(side=LEFT, padx=3)

lbl_estado_radar = Label(frame_estados, text="Radar: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=14, pady=4, relief="ridge", bd=1)
lbl_estado_radar.pack(side=LEFT, padx=3)

lbl_estado_orbita = Label(frame_estados, text="Órbita: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=14, pady=4, relief="ridge", bd=1)
lbl_estado_orbita.pack(side=LEFT, padx=3)

lbl_estado_media = Label(frame_estados, text="Media: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=14, pady=4, relief="ridge", bd=1)
lbl_estado_media.pack(side=LEFT, padx=3)

color_com_inicial = COLOR_NEUTRO if (mySerial and mySerial.is_open) else COLOR_FALLO
texto_com_inicial = "Com: ESPERA" if (mySerial and mySerial.is_open) else "Com: SIN PUERTO"
lbl_estado_com = Label(frame_estados, text=texto_com_inicial, font=("Arial", 8, "bold"), bg=color_com_inicial, fg="white", width=15, pady=4, relief="ridge", bd=1)
lbl_estado_com.pack(side=LEFT, padx=(3, 0))

# --- COLUMNA 0: CONTROLES ---
AButton = Button(window, text="Iniciar", bg="#0AAE28", fg="white", font=("Arial", 10, "bold"), command=AClick)
AButton.grid(row=1, column=0, padx=10, pady=2, sticky=N + S + E + W)

frame_parar = Frame(window, bg=COLOR_FONDO)
frame_parar.grid(row=2, column=0, padx=10, pady=2, sticky="nsew")
frame_parar.columnconfigure(0, weight=1, uniform="parar_tercios")
frame_parar.columnconfigure(1, weight=1, uniform="parar_tercios")
frame_parar.columnconfigure(2, weight=1, uniform="parar_tercios")
frame_parar.rowconfigure(0, weight=1)

BButtonTH = Button(frame_parar, text="Parar T/H", bg="#BC0C0C", fg="white", font=("Arial", 8, "bold"), command=ToggleTHClick)
BButtonTH.grid(row=0, column=0, padx=(0, 2), sticky="nsew")

BButtonRadar = Button(frame_parar, text="Parar Radar", bg="#DC2626", fg="white", font=("Arial", 8, "bold"), command=ToggleRadarClick)
BButtonRadar.grid(row=0, column=1, padx=2, sticky="nsew")

BButtonOrbita = Button(frame_parar, text="Parar Órb.", bg="#B91C1C", fg="white", font=("Arial", 8, "bold"), command=ToggleOrbitaClick)
BButtonOrbita.grid(row=0, column=2, padx=(2, 0), sticky="nsew")

CButton = Button(window, text="Reanudar Todo", bg='#818CF8', fg="white", font=("Arial", 10, "bold"), command=CClick)
CButton.grid(row=3, column=0, padx=10, pady=2, sticky=N + S + E + W)

frame_pth = Frame(window, bg=COLOR_FONDO)
frame_pth.grid(row=4, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_pth, text="Periodo T/H (ms):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_periodo_th = Entry(frame_pth, width=6, font=('Arial', 9), justify='center')
entrada_periodo_th.insert(0, "3000")
entrada_periodo_th.pack(side=LEFT, padx=3)
Button(frame_pth, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_periodo_th).pack(side=LEFT)

frame_pdist = Frame(window, bg=COLOR_FONDO)
frame_pdist.grid(row=5, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_pdist, text="Periodo Dist (ms):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_periodo_dist = Entry(frame_pdist, width=6, font=('Arial', 9), justify='center')
entrada_periodo_dist.insert(0, "1000")
entrada_periodo_dist.pack(side=LEFT, padx=3)
Button(frame_pdist, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_periodo_dist).pack(side=LEFT, padx=(0, 2))

frame_porb = Frame(window, bg=COLOR_FONDO)
frame_porb.grid(row=6, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_porb, text="Periodo Órb (ms):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_periodo_orbita = Entry(frame_porb, width=6, font=('Arial', 9), justify='center')
entrada_periodo_orbita.insert(0, "1000")
entrada_periodo_orbita.pack(side=LEFT, padx=3)
Button(frame_porb, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_periodo_orbita).pack(side=LEFT, padx=(0, 2))

frame_ang = Frame(window, bg=COLOR_FONDO)
frame_ang.grid(row=7, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_ang, text="Ángulo (0-180°):", width=14, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_angulo = Entry(frame_ang, width=4, font=('Arial', 9), justify='center')
entrada_angulo.insert(0, "90")
entrada_angulo.pack(side=LEFT, padx=2)
Button(frame_ang, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_angulo_servo).pack(side=LEFT, padx=1)
Button(frame_ang, text="Barrido", bg="#7C3AED", fg="white", font=('Arial', 8, 'bold'), command=activar_barrido_servo).pack(side=LEFT, padx=1)
Button(frame_ang, text="Track", bg="#0284C7", fg="white", font=('Arial', 8, 'bold'), command=activar_track_servo).pack(side=LEFT, padx=1)

MediaSat = Button(window, text='Media Satélite', bg="#FBAE14", fg='white', font=('Arial', 9, 'bold'), command=MediaSateliteClick)
MediaSat.grid(row=8, column=0, padx=10, pady=2, sticky=N + S + E + W)

MediaTie = Button(window, text='Media Tierra', bg="#19E4DE", fg='white', font=('Arial', 9, 'bold'), command=MediaTierraClick)
MediaTie.grid(row=9, column=0, padx=10, pady=2, sticky=N + S + E + W)

frame_max = Frame(window, bg=COLOR_FONDO)
frame_max.grid(row=10, column=0, padx=10, pady=2, sticky=N + S + E + W)
Label(frame_max, text="T. Máx Alarma (°C):", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_max_temp = Entry(frame_max, width=5, font=('Arial', 9), justify='center')
entrada_max_temp.insert(0, "30.0")
entrada_max_temp.pack(side=LEFT, padx=4)
Button(frame_max, text="Fijar", bg="#F59E0B", fg="white", font=('Arial', 8, 'bold'), command=enviar_max_temp).pack(side=LEFT)

frame_obs = Frame(window, bg=COLOR_FONDO)
frame_obs.grid(row=11, column=0, padx=10, pady=2, sticky=N + S + E + W)
entrada_observacion = Entry(frame_obs, font=('Arial', 9))
entrada_observacion.pack(side=LEFT, fill=X, expand=True, padx=(0, 4))
Button(frame_obs, text="Anotar Obs.", bg="#4B5563", fg="white", font=('Arial', 8, 'bold'), command=guardar_observacion).pack(side=LEFT)

frame_logs = Frame(window, bg=COLOR_FONDO)
frame_logs.grid(row=12, column=0, padx=10, pady=2, sticky=N + S + E + W)
Button(frame_logs, text="Eventos / Caja Negra", bg="#1F2937", fg="white", font=('Arial', 8, 'bold'), command=abrir_ventana_eventos).pack(side=LEFT, fill=X, expand=True, padx=(0, 3))
Button(frame_logs, text="Error CS", bg="#B45309", fg="white", font=('Arial', 8, 'bold'), command=simular_error_cs).pack(side=LEFT)

CerrarButton = Button(window, text="Cerrar", bg="#DC2626", fg="white", font=("Arial", 9, "bold"), command=cerrar_programa)
CerrarButton.grid(row=13, column=0, padx=10, pady=(2, 6), sticky=E + W)

# --- COLUMNA 1: FIGURA CON LAS 3 GRÁFICAS EN FILA (1x3) ---
fig = Figure(figsize=(12.2, 4.5), dpi=90, facecolor=COLOR_FONDO)
ax = fig.add_subplot(131, facecolor=COLOR_GRAFICA_INTERIOR)
ax_radar = fig.add_subplot(132, projection='polar', facecolor=COLOR_GRAFICA_INTERIOR)
ax_orbita = fig.add_subplot(133, facecolor=COLOR_GRAFICA_INTERIOR)

# Subgráfica 1: Temperatura, Humedad y Media (últimas 10 tomas)
linea_temp, = ax.plot([], [], color='#F87171', marker='o', label='Temp')
linea_hum, = ax.plot([], [], color='#38BDF8', marker='o', label='Hum')
linea_med, = ax.plot([], [], color='#4ADE80', marker='s', linestyle='--', label='Media (10)')
ax.set_title("Tª, Humedad y Media (Últimas 10)", fontsize=10, color='white')
ax.set_xlabel("Tiempo (s)", color='white')
ax.set_ylabel("Valor", color='white')
ax.tick_params(colors='white')
for spine in ax.spines.values():
    spine.set_color('#475569')
ax.legend(loc='upper left', fontsize=8, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
ax.grid(True, color='#334155', linestyle='--', alpha=0.7)

# Etiquetas pequeñas y translúcidas justo en el punto para T y H
estilo_max = dict(boxstyle="round,pad=0.14", fc="#7F1D1D", ec="#EF4444", lw=0.7, alpha=0.72)
estilo_min = dict(boxstyle="round,pad=0.14", fc="#1E3A8A", ec="#3B82F6", lw=0.7, alpha=0.72)
estilo_ult = dict(boxstyle="round,pad=0.14", fc="#713F12", ec="#FACC15", lw=0.7, alpha=0.72)

lbl_t_max = ax.annotate("", xy=(0, 0), xytext=(0, 6), textcoords="offset points", ha='center', fontsize=6.8, fontweight='bold', color='#FCA5A5', bbox=estilo_max, visible=False)
lbl_t_min = ax.annotate("", xy=(0, 0), xytext=(0, -11), textcoords="offset points", ha='center', fontsize=6.8, fontweight='bold', color='#93C5FD', bbox=estilo_min, visible=False)
lbl_t_ult = ax.annotate("", xy=(0, 0), xytext=(7, 0), textcoords="offset points", ha='left', va='center', fontsize=6.8, fontweight='bold', color='#FEF08A', bbox=estilo_ult, visible=False)

lbl_h_max = ax.annotate("", xy=(0, 0), xytext=(0, 6), textcoords="offset points", ha='center', fontsize=6.8, fontweight='bold', color='#FCA5A5', bbox=estilo_max, visible=False)
lbl_h_min = ax.annotate("", xy=(0, 0), xytext=(0, -11), textcoords="offset points", ha='center', fontsize=6.8, fontweight='bold', color='#93C5FD', bbox=estilo_min, visible=False)
lbl_h_ult = ax.annotate("", xy=(0, 0), xytext=(7, 0), textcoords="offset points", ha='left', va='center', fontsize=6.8, fontweight='bold', color='#FEF08A', bbox=estilo_ult, visible=False)

# Subgráfica 2: Radar Ultrasonidos (0° a 180°)
ax_radar.set_thetamin(0)
ax_radar.set_thetamax(180)
ax_radar.set_title("Radar (Clic para fijar)", fontsize=10, color='white')
ax_radar.tick_params(colors='white')
ax_radar.spines['polar'].set_color('#475569')
ax_radar.grid(True, color='#334155', linestyle='--', alpha=0.7)
puntos_radar, = ax_radar.plot([], [], 'ro', markersize=6, label='Objeto')
linea_barrido, = ax_radar.plot([], [], '#4ADE80', linewidth=1.5)
linea_fijada, = ax_radar.plot([], [], '#FACC15', linewidth=1.2, linestyle=':')

lbl_rad_min = ax_radar.annotate("", xy=(0, 0), xytext=(0, 6), textcoords="offset points", ha='center', fontsize=6.8, fontweight='bold', color='#FCA5A5', bbox=estilo_max, visible=False)
lbl_rad_ult = ax_radar.annotate("", xy=(0, 0), xytext=(6, -6), textcoords="offset points", ha='left', fontsize=6.8, fontweight='bold', color='#FEF08A', bbox=estilo_ult, visible=False)

# Subgráfica 3: Órbita Ecuatorial 2D
posibles_nombres = ["tierra.jpg", "tierra.png", "tierra.png.jpg"]
ruta_imagen_tierra = next(
    (os.path.join(CARPETA_SCRIPT, nombre) for nombre in posibles_nombres if os.path.exists(os.path.join(CARPETA_SCRIPT, nombre))),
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

canvas = FigureCanvasTkAgg(fig, master=window)
canvas.mpl_connect('button_press_event', al_hacer_clic_radar)
canvas_widget = canvas.get_tk_widget()
canvas_widget.configure(bg=COLOR_FONDO, highlightthickness=0)
canvas_widget.grid(row=1, column=1, rowspan=13, padx=10, pady=10, sticky=N + S + E + W)

window.protocol("WM_DELETE_WINDOW", cerrar_programa)

window.after(500, leer_datos)
window.mainloop()