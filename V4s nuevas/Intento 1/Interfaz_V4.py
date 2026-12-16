import tkinter as tk
from tkinter import *
from tkinter import messagebox, ttk
import serial
import time
from datetime import datetime
import math
import os
import json
import threading
import queue
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

# ============================================================================
# RUTAS Y FICHEROS PERSISTENTES
# ============================================================================
CARPETA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
FICHERO_EVENTOS = os.path.join(CARPETA_SCRIPT, "eventos_satelite.txt")
FICHERO_CAJA_NEGRA = os.path.join(CARPETA_SCRIPT, "caja_negra.txt")
FICHERO_USUARIOS = os.path.join(CARPETA_SCRIPT, "usuarios.json")

# ============================================================================
# CONFIGURACIÓN PUERTO SERIE E HILO DE LECTURA NO BLOQUEANTE
# ============================================================================
device = 'COM6'
try:
    mySerial = serial.Serial(device, 9600, timeout=0.1)
except Exception:
    mySerial = None

cola_recepcion_serie = queue.Queue()
hilo_serie_activo = True

# Paleta de colores
COLOR_FONDO = "#143833"
COLOR_GRAFICA_INTERIOR = "#1E293B"
COLOR_OK = "#16A34A"        # Verde: funcionando / Reanudar
COLOR_PAUSA = "#D97706"     # Amarillo: pausado
COLOR_FALLO = "#DC2626"     # Rojo: alarma / fallo / Parar
COLOR_NEUTRO = "#334155"    # Gris pizarra

# ============================================================================
# VARIABLES GLOBALES DE TELEMETRÍA Y ESTADO
# ============================================================================
usuario_activo = "Sin identificar"

temperaturas = []
humedad = []
medias_temp = []
eje_x = []
eje_x_med = []

R_EARTH = 6371000.0
orbita_x = []
orbita_y = []

cola_circular_tierra = [0.0] * 10
indice_cola = 0
total_en_cola = 0
calcular_en_satelite = False

tiempo_inicio = None
th_pausado = False
radar_pausado = False
orbita_pausada = False
sistema_pausado = False
alarma_activa = False
contador_medias_altas_tierra = 0

# Estado Radar y Línea Guía Manual (Mejoras 4 y 5)
angulos_radar = []
distancias_radar = []
modo_track_activo = False
angulo_guia_manual = None

# Estado Refrigeración Activa (Mejora 7)
ventilador_encendido_manual = False

# Acumulador temporal para volcado de Caja Negra (Mejora 1)
buffer_descarga_bb = {}

# Referencias a ventanas ampliadas activas para actualización en tiempo real (Mejora 9)
ventanas_ampliadas = {}

# ============================================================================
# GESTIÓN DE USUARIOS Y ROLES (Mejora 8)
# ============================================================================
def cargar_usuarios():
    if not os.path.exists(FICHERO_USUARIOS):
        return {}
    try:
        with open(FICHERO_USUARIOS, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def guardar_usuarios(usuarios):
    try:
        with open(FICHERO_USUARIOS, "w", encoding="utf-8") as f:
            json.dump(usuarios, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"Error guardando usuarios: {e}")

# ============================================================================
# FUNCIONES DE CHECKSUM Y COMUNICACIÓN SERIE
# ============================================================================
def calcular_checksum(mensaje):
    suma = sum(mensaje.encode('utf-8')) & 0xFF
    return f"{suma:02X}"

def enviar_con_checksum(payload):
    if mySerial and mySerial.is_open:
        try:
            cs = calcular_checksum(payload)
            trama = f"{payload}*{cs}\n"
            mySerial.write(trama.encode('utf-8'))
            return True
        except Exception as e:
            registrar_evento("Alarma", f"Error de escritura serie ({payload}): {e}")
            return False
    else:
        mensaje_error = f"Error: El puerto serie no está abierto (intento de envío: '{payload}')"
        print(mensaje_error)
        registrar_evento("Alarma", mensaje_error)
        if 'tituloLabel' in globals():
            tituloLabel.config(text="Error: El puerto serie no está abierto", fg="#F87171")
            actualizar_indicador(lbl_estado_com, "Com: SIN PUERTO", COLOR_FALLO)
        return False

def verificar_y_extraer(trama):
    if '*' not in trama:
        return None
    payload, cs_recibido = trama.rsplit('*', 1)
    if calcular_checksum(payload) == cs_recibido.strip().upper():
        return payload
    return None

def hilo_lector_serie():
    """Hilo en segundo plano para leer el puerto serie sin bloquear Tkinter."""
    while hilo_serie_activo:
        if mySerial and mySerial.is_open:
            try:
                if mySerial.in_waiting > 0:
                    raw_linea = mySerial.readline().decode('utf-8', errors='ignore').rstrip()
                    if raw_linea:
                        cola_recepcion_serie.put(raw_linea)
                else:
                    time.sleep(0.02)
            except Exception as e:
                print(f"Error en hilo serie: {e}")
                time.sleep(0.2)
        else:
            time.sleep(0.2)

# ============================================================================
# REGISTRO DE EVENTOS CON TRAZABILIDAD DE USUARIO (Mejora 8)
# ============================================================================
def registrar_evento(tipo_evento, descripcion, usuario_forzado=None):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    usr = usuario_forzado if usuario_forzado is not None else usuario_activo
    linea_log = f"{fecha_hora} | {usr} | {tipo_evento} | {descripcion}\n"
    try:
        with open(FICHERO_EVENTOS, "a", encoding="utf-8") as f:
            f.write(linea_log)
    except Exception as e:
        print(f"Error al guardar evento: {e}")

def registrar_evento_admin(accion_detalle):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea_log = f"[{fecha_hora}] --> (Administrador) {accion_detalle}\n"
    try:
        with open(FICHERO_EVENTOS, "a", encoding="utf-8") as f:
            f.write(linea_log)
    except Exception as e:
        print(f"Error al guardar evento admin: {e}")

def guardar_observacion():
    texto = entrada_observacion.get().strip()
    if texto:
        registrar_evento("Observación", texto)
        entrada_observacion.delete(0, tk.END)
        tituloLabel.config(text="Observación registrada en historial", fg="white")

def abrir_ventana_eventos():
    ventana_log = Toplevel(window)
    ventana_log.title("Registro de Eventos del Sistema")
    ventana_log.geometry("820x460")
    ventana_log.configure(bg=COLOR_FONDO)

    frame_filtros = Frame(ventana_log, bg=COLOR_FONDO)
    frame_filtros.pack(fill=X, padx=10, pady=10)

    Label(frame_filtros, text="Tipo de Evento:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
    combo_tipo = ttk.Combobox(frame_filtros, values=["Todos", "Comando", "Alarma", "Observación", "Sesión", "Administrador"], state="readonly", width=15)
    combo_tipo.set("Todos")
    combo_tipo.pack(side=LEFT, padx=5)

    Label(frame_filtros, text="Filtrar Fecha/Hora:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=5)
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
                linea_limpia = linea.strip()
                if not linea_limpia:
                    continue
                if "--> (Administrador)" in linea_limpia:
                    if (tipo_sel in ("Todos", "Administrador")) and (fecha_sel == "" or fecha_sel in linea_limpia):
                        texto_eventos.insert(tk.END, linea_limpia + "\n")
                else:
                    partes = [p.strip() for p in linea_limpia.split("|")]
                    if len(partes) == 4:
                        fecha_ev, usr_ev, tipo_ev, desc_ev = partes
                        coincide_tipo = (tipo_sel == "Todos" or tipo_ev == tipo_sel)
                        coincide_fecha = (fecha_sel == "" or fecha_sel in fecha_ev)
                        if coincide_tipo and coincide_fecha:
                            texto_eventos.insert(tk.END, f"[{fecha_ev}] [Usuario: {usr_ev}] ({tipo_ev.upper()}) -> {desc_ev}\n")

    Button(frame_filtros, text="Filtrar / Actualizar", bg="#3B82F6", fg="white", font=("Arial", 9, "bold"), command=actualizar_lista).pack(side=LEFT, padx=5)
    actualizar_lista()

# ============================================================================
# PERSISTENCIA DE CAJA NEGRA (Mejora 1)
# ============================================================================
def guardar_caja_negra_txt(datos_bb):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(FICHERO_CAJA_NEGRA, "a", encoding="utf-8") as f:
            f.write("====================================================================\n")
            f.write(f"VOLCADO DE CAJA NEGRA RECIBIDO: {fecha_hora} (Operador: {usuario_activo})\n")
            f.write("====================================================================\n")
            f.write(f"1. RESUMEN T/H (BB_TH):  {datos_bb.get('BB_TH', 'Sin datos')}\n")
            f.write(f"2. ÚLTIMAS 10 Tª (BB_T10): {datos_bb.get('BB_T10', 'Sin datos')}\n")
            f.write(f"3. BARRIDO RADAR 0-180° (BB_RAD): {datos_bb.get('BB_RAD', 'Sin datos')}\n\n")
        registrar_evento("Comando", "Volcado de Caja Negra recibido y guardado en caja_negra.txt")
        tituloLabel.config(text="Caja Negra descargada en caja_negra.txt", fg="#38BDF8")
    except Exception as e:
        print(f"Error al escribir caja_negra.txt: {e}")

# ============================================================================
# INDICADORES, CÁLCULOS Y ALARMAS
# ============================================================================
def actualizar_indicador(etiqueta, texto, color_bg):
    etiqueta.config(text=texto, bg=color_bg)

def parpadear_heartbeat():
    lbl_heartbeat.config(text="♥ LATIDO", bg="#22C55E", fg="#052E16")
    window.after(220, lambda: lbl_heartbeat.config(text="♡ LATIDO", bg="#1E293B", fg="#94A3B8"))

def calcular_media_tierra(nueva_temp):
    global indice_cola, total_en_cola
    cola_circular_tierra[indice_cola] = nueva_temp
    indice_cola = (indice_cola + 1) % 10
    if total_en_cola < 10:
        total_en_cola += 1
    return sum(cola_circular_tierra[:total_en_cola]) / total_en_cola

def comprobar_alarma_temperatura(valor_media):
    global contador_medias_altas_tierra
    try:
        limite = float(entrada_max_temp.get())
    except Exception:
        limite = 30.0

    if valor_media > limite:
        contador_medias_altas_tierra += 1
        if contador_medias_altas_tierra >= 3:
            actualizar_indicador(lbl_estado_media, "Media: ALARMA", COLOR_FALLO)
            activar_parada_por_alarma(f"ALARMA 3 medias consecutivas > {limite}°C")
    else:
        contador_medias_altas_tierra = 0
        actualizar_indicador(lbl_estado_media, "Media: OK", COLOR_OK)

def activar_parada_por_alarma(mensaje_alarma):
    global sistema_pausado, th_pausado, radar_pausado, orbita_pausada, alarma_activa
    if not alarma_activa:
        alarma_activa = True
        sistema_pausado = True
        th_pausado = True
        radar_pausado = True
        orbita_pausada = True
        actualizar_botones_subsistemas()
        enviar_con_checksum("3:2")
        registrar_evento("Alarma", mensaje_alarma)
        tituloLabel.config(text=mensaje_alarma, fg="#F87171")
        window.bell()
        messagebox.showwarning("Alarma del Sistema", mensaje_alarma)

# ============================================================================
# ACTUALIZACIÓN DE ETIQUETAS EN GRÁFICAS (Mejora 6) Y VENTANAS AMPLIADAS (Mejora 9)
# ============================================================================
def actualizar_etiquetas_th(ax_obj, lbl_max, lbl_min, lbl_ult):
    datos_validos = [(x, t, h) for x, t, h in zip(eje_x, temperaturas, humedad) if t is not None and h is not None]
    if not datos_validos:
        lbl_max.set_visible(False)
        lbl_min.set_visible(False)
        lbl_ult.set_visible(False)
        return

    # Tomamos referencia sobre temperatura (o máximo global entre T y H para visibilidad)
    p_max = max(datos_validos, key=lambda item: item[1])
    p_min = min(datos_validos, key=lambda item: item[1])
    p_ult = datos_validos[-1]

    lbl_max.set_position((p_max[0], p_max[1] + 2.2))
    lbl_max.set_text(f"Max: {p_max[1]:.1f}°C")
    lbl_max.set_visible(True)

    lbl_min.set_position((p_min[0], p_min[1] + 2.2))
    lbl_min.set_text(f"Min: {p_min[1]:.1f}°C")
    lbl_min.set_visible(True)

    lbl_ult.set_position((p_ult[0], p_ult[1] + 2.2))
    lbl_ult.set_text(f"Últ: {p_ult[1]:.1f}°C / {p_ult[2]:.0f}%")
    lbl_ult.set_visible(True)

def actualizar_etiquetas_radar(lbl_min_rad, lbl_ult_rad):
    if not distancias_radar or not angulos_radar:
        lbl_min_rad.set_visible(False)
        lbl_ult_rad.set_visible(False)
        return

    idx_min = min(range(len(distancias_radar)), key=lambda i: distancias_radar[i])
    ang_min = angulos_radar[idx_min]
    dist_min = distancias_radar[idx_min]

    ang_ult = angulos_radar[-1]
    dist_ult = distancias_radar[-1]

    lbl_min_rad.set_position((ang_min, dist_min + 6.0))
    lbl_min_rad.set_text(f"Min: {dist_min:.1f} cm")
    lbl_min_rad.set_visible(True)

    lbl_ult_rad.set_position((ang_ult, dist_ult + 6.0))
    lbl_ult_rad.set_text(f"Últ: {dist_ult:.1f} cm")
    lbl_ult_rad.set_visible(True)

def refrescar_ventanas_ampliadas():
    """Sincroniza en tiempo real cualquier gráfica abierta en ventana Toplevel."""
    for tipo, info in list(ventanas_ampliadas.items()):
        if not info["win"].winfo_exists():
            del ventanas_ampliadas[tipo]
            continue

        if tipo == "TH":
            info["l_temp"].set_data(eje_x, temperaturas)
            info["l_hum"].set_data(eje_x, humedad)
            info["l_med"].set_data(eje_x_med, medias_temp)
            valid_x = [x for x in eje_x if x is not None]
            if valid_x:
                t_act = valid_x[-1]
                info["ax"].set_xlim(max(0, t_act - 15), max(20, t_act + 5))
            info["ax"].set_ylim(0, 100)
            actualizar_etiquetas_th(info["ax"], info["lbl_max"], info["lbl_min"], info["lbl_ult"])
            info["canvas"].draw_idle()

        elif tipo == "RADAR":
            info["puntos"].set_data(angulos_radar, distancias_radar)
            if angulos_radar and distancias_radar:
                max_r = max(100, max(distancias_radar) + 15)
                info["barrido"].set_data([0, angulos_radar[-1]], [0, max_r])
                info["ax"].set_ylim(0, max_r)
            if angulo_guia_manual is not None:
                max_r = info["ax"].get_ylim()[1]
                info["guia"].set_data([0, math.radians(angulo_guia_manual)], [0, max_r])
            else:
                info["guia"].set_data([], [])
            actualizar_etiquetas_radar(info["lbl_min"], info["lbl_ult"])
            info["canvas"].draw_idle()

        elif tipo == "ORBITA":
            info["l_orb"].set_data(orbita_x, orbita_y)
            if orbita_x and orbita_y:
                info["p_sat"].set_data([orbita_x[-1]], [orbita_y[-1]])
            else:
                info["p_sat"].set_data([], [])
            info["canvas"].draw_idle()

# ============================================================================
# PROCESAMIENTO DE COLA SERIE EN HILO PRINCIPAL DE TKINTER
# ============================================================================
def procesar_cola_serie():
    global tiempo_inicio, modo_track_activo

    hubo_cambios_graficas = False

    while not cola_recepcion_serie.empty():
        raw_linea = cola_recepcion_serie.get_nowait()
        linea = verificar_y_extraer(raw_linea)
        if linea is None:
            print(f"Mensaje corrupto descartado: {raw_linea}")
            registrar_evento("Alarma", f"Mensaje corrupto descartado por Checksum: {raw_linea}")
            continue

        try:
            trozos = linea.split(':')
            codigo = trozos[0]

            # CÓDIGO 9: Heartbeat
            if codigo == '9':
                parpadear_heartbeat()
                actualizar_indicador(lbl_estado_com, "Com: OK", COLOR_OK)
                continue

            if codigo not in ('88', '99'):
                actualizar_indicador(lbl_estado_com, "Com: OK", COLOR_OK)

            # VOLCADO DE CAJA NEGRA (BB_TH, BB_T10, BB_RAD)
            if codigo == 'BB_TH':
                buffer_descarga_bb['BB_TH'] = linea[6:]
                continue
            elif codigo == 'BB_T10':
                buffer_descarga_bb['BB_T10'] = linea[7:]
                continue
            elif codigo == 'BB_RAD':
                buffer_descarga_bb['BB_RAD'] = linea[7:]
                guardar_caja_negra_txt(buffer_descarga_bb)
                buffer_descarga_bb.clear()
                continue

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

                linea_temp.set_data(eje_x, temperaturas)
                linea_hum.set_data(eje_x, humedad)
                linea_med.set_data(eje_x_med, medias_temp)
                ax.set_xlim(max(0, t_actual - 15), max(20, t_actual + 5))
                ax.set_ylim(0, 100)
                actualizar_etiquetas_th(ax, lbl_th_max, lbl_th_min, lbl_th_ult)
                hubo_cambios_graficas = True

            # CÓDIGO 4: Media enviada desde el Satélite -> "4:media"
            elif codigo == '4' and len(trozos) >= 2 and not sistema_pausado and not th_pausado:
                if calcular_en_satelite:
                    if tiempo_inicio is None:
                        tiempo_inicio = time.time()
                    t_actual = round(time.time() - tiempo_inicio, 1)
                    media_val = float(trozos[1])

                    eje_x_med.append(t_actual)
                    medias_temp.append(media_val)
                    linea_med.set_data(eje_x_med, medias_temp)
                    hubo_cambios_graficas = True

            # CÓDIGO 2: Distancia y Ángulo para el Radar -> "2:dist:angulo[:LOCK]"
            elif codigo == '2' and len(trozos) >= 3 and not sistema_pausado and not radar_pausado:
                dist_val = float(trozos[1])
                ang_grados = float(trozos[2])
                ang_rad = math.radians(ang_grados)

                angulos_radar.append(ang_rad)
                distancias_radar.append(dist_val)
                if len(angulos_radar) > 15:
                    angulos_radar.pop(0)
                    distancias_radar.pop(0)

                if len(trozos) >= 4 and trozos[3] == "LOCK":
                    actualizar_indicador(lbl_estado_radar, "Radar: LOCK", "#8B5CF6")
                else:
                    actualizar_indicador(lbl_estado_radar, "Radar: TRACK" if modo_track_activo else "Radar: OK", COLOR_OK)

                max_r = max(100, max(distancias_radar) + 15)
                puntos_radar.set_data(angulos_radar, distancias_radar)
                linea_barrido.set_data([0, ang_rad], [0, max_r])
                if angulo_guia_manual is not None:
                    linea_guia_radar.set_data([0, math.radians(angulo_guia_manual)], [0, max_r])
                ax_radar.set_ylim(0, max_r)
                actualizar_etiquetas_radar(lbl_rad_min, lbl_rad_ult)
                hubo_cambios_graficas = True

            # CÓDIGO 7: Posición Orbital -> "7:X:Y:Z"
            elif codigo == '7' and len(trozos) >= 4 and not sistema_pausado and not orbita_pausada:
                x_pos = float(trozos[1])
                y_pos = float(trozos[2])

                orbita_x.append(x_pos)
                orbita_y.append(y_pos)
                actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)

                linea_orbita.set_data(orbita_x, orbita_y)
                punto_satelite.set_data([x_pos], [y_pos])
                hubo_cambios_graficas = True

            # ALARMAS DESDE ARDUINO
            elif codigo == '3':
                actualizar_indicador(lbl_estado_th, "T/H: FALLO", COLOR_FALLO)
                activar_parada_por_alarma("ALARMA: Fallo en sensor Temperatura/Humedad")
            elif codigo == '5':
                actualizar_indicador(lbl_estado_radar, "Radar: FALLO", COLOR_FALLO)
                activar_parada_por_alarma("ALARMA: Fallo en sensor de Distancia")
            elif codigo == '6':
                actualizar_indicador(lbl_estado_media, "Media: ALARMA", COLOR_FALLO)
                activar_parada_por_alarma("ALARMA SATÉLITE: 3 medias consecutivas excesivas")
            elif codigo == '12':
                actualizar_indicador(lbl_estado_fan, "Vent: FALLO", COLOR_FALLO)
                registrar_evento("Alarma", "Fallo detectado en el sistema de refrigeración")
                tituloLabel.config(text="ALARMA: Fallo en sistema de refrigeración", fg="#F87171")
                window.bell()
            elif codigo == '120':
                actualizar_indicador(lbl_estado_fan, "Vent: OK", COLOR_OK)
            elif codigo == '88':
                registrar_evento("Alarma", "Arduino Tierra descartó un mensaje corrupto del Satélite")
                tituloLabel.config(text="Aviso: Trama corrupta descartada en Tierra", fg="#FBBF24")
            elif codigo == '99':
                actualizar_indicador(lbl_estado_com, "Com: FALLO", COLOR_FALLO)
                activar_parada_por_alarma("ALARMA: Pérdida de comunicación con el Satélite")

        except Exception as e:
            print(f"Error al procesar la línea '{linea}': {e}")

    if hubo_cambios_graficas:
        canvas.draw_idle()
        refrescar_ventanas_ampliadas()

    window.after(100, procesar_cola_serie)

# ============================================================================
# CONTROLES DE SUBSISTEMAS, RADAR Y REFRIGERACIÓN
# ============================================================================
def actualizar_botones_subsistemas():
    """Actualiza el texto y color de los botones alternables Parar/Reanudar (Mejora 3)."""
    if th_pausado:
        BButtonTH.config(text="Reanudar T/H", bg=COLOR_OK)
    else:
        BButtonTH.config(text="Parar T/H", bg=COLOR_FALLO)

    if radar_pausado:
        BButtonRadar.config(text="Reanudar Radar", bg=COLOR_OK)
    else:
        BButtonRadar.config(text="Parar Radar", bg=COLOR_FALLO)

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

def AClick():
    global temperaturas, humedad, medias_temp, eje_x, eje_x_med
    global angulos_radar, distancias_radar, orbita_x, orbita_y
    global tiempo_inicio, sistema_pausado, th_pausado, radar_pausado, orbita_pausada, alarma_activa
    global indice_cola, total_en_cola, contador_medias_altas_tierra
    global modo_track_activo, angulo_guia_manual, ventilador_encendido_manual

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
    modo_track_activo = False
    angulo_guia_manual = None
    ventilador_encendido_manual = False

    actualizar_botones_subsistemas()
    btn_track.config(bg="#0284C7", text="Track")
    btn_ventilador.config(text="Ventilador: OFF", bg="#475569")

    linea_temp.set_data([], [])
    linea_hum.set_data([], [])
    linea_med.set_data([], [])
    puntos_radar.set_data([], [])
    linea_barrido.set_data([], [])
    linea_guia_radar.set_data([], [])
    linea_orbita.set_data([], [])
    punto_satelite.set_data([], [])

    lbl_th_max.set_visible(False)
    lbl_th_min.set_visible(False)
    lbl_th_ult.set_visible(False)
    lbl_rad_min.set_visible(False)
    lbl_rad_ult.set_visible(False)

    ax.set_xlim(0, 20)
    ax.set_ylim(0, 50)
    canvas.draw_idle()
    refrescar_ventanas_ampliadas()

    if mySerial and mySerial.is_open:
        mySerial.reset_input_buffer()
        enviar_con_checksum("Inicio")
        registrar_evento("Comando", "Inicio / Reseteo del sistema")
        tituloLabel.config(text="Gráfica Iniciada (Reseteada)", fg="white")
        actualizar_indicador(lbl_estado_th, "T/H: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_media, "Media: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_fan, "Vent: AUTO", COLOR_OK)
        actualizar_indicador(lbl_estado_com, "Com: OK", COLOR_OK)
    else:
        registrar_evento("Alarma", "Error: El puerto serie no está abierto al pulsar Iniciar")
        tituloLabel.config(text="Error: El puerto serie no está abierto", fg="#F87171")
        actualizar_indicador(lbl_estado_com, "Com: SIN PUERTO", COLOR_FALLO)

def ToggleTHClick():
    """Botón alternable Parar / Reanudar T/H (Mejora 3)."""
    global th_pausado
    if not th_pausado:
        th_pausado = True
        if enviar_con_checksum("8:0"):
            registrar_evento("Comando", "Parar recepción T/H (8:0)")
            tituloLabel.config(text="Recepción T/H Parada", fg="white")
            actualizar_indicador(lbl_estado_th, "T/H: PAUSA", COLOR_PAUSA)
    else:
        if tiempo_inicio is not None and len(eje_x) > 0:
            t_hueco = round(time.time() - tiempo_inicio, 1)
            eje_x.append(t_hueco)
            temperaturas.append(None)
            humedad.append(None)
            if len(eje_x_med) > 0:
                eje_x_med.append(t_hueco)
                medias_temp.append(None)
        th_pausado = False
        if enviar_con_checksum("8:1"):
            registrar_evento("Comando", "Reanudar recepción T/H (8:1)")
            tituloLabel.config(text="Recepción T/H Reanudada", fg="white")
            actualizar_indicador(lbl_estado_th, "T/H: OK", COLOR_OK)
    actualizar_botones_subsistemas()

def ToggleRadarClick():
    """Botón alternable Parar / Reanudar Radar (Mejora 3)."""
    global radar_pausado
    if not radar_pausado:
        radar_pausado = True
        if enviar_con_checksum("4:0"):
            registrar_evento("Comando", "Parar recepción Radar (4:0)")
            tituloLabel.config(text="Recepción Radar Parada", fg="white")
            actualizar_indicador(lbl_estado_radar, "Radar: PAUSA", COLOR_PAUSA)
    else:
        radar_pausado = False
        if enviar_con_checksum("4:1"):
            registrar_evento("Comando", "Reanudar recepción Radar (4:1)")
            tituloLabel.config(text="Recepción Radar Reanudada", fg="white")
            actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)
    actualizar_botones_subsistemas()

def CClick():
    """Botón Reanudar Todo: reactiva todos los subsistemas y restablece botones a Parar (rojo)."""
    global sistema_pausado, th_pausado, radar_pausado, orbita_pausada, alarma_activa, contador_medias_altas_tierra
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

    sistema_pausado = False
    th_pausado = False
    radar_pausado = False
    orbita_pausada = False
    alarma_activa = False
    contador_medias_altas_tierra = 0

    actualizar_botones_subsistemas()

    ok1 = enviar_con_checksum("3:3")
    ok2 = enviar_con_checksum("8:1")
    ok3 = enviar_con_checksum("4:1")
    ok4 = enviar_con_checksum("6:1")
    if ok1 and ok2 and ok3 and ok4:
        registrar_evento("Comando", "Reanudar Todo (3:3, 8:1, 4:1, 6:1)")
        tituloLabel.config(text="Todos los subsistemas reanudados", fg="white")
        actualizar_indicador(lbl_estado_th, "T/H: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)
        actualizar_indicador(lbl_estado_media, "Media: OK", COLOR_OK)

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

def ordenar_posicion_servo(grados, origen="Manual"):
    """Envía orden directa de ángulo fijo (2:<grados>), desactiva TRACK y dibuja línea guía."""
    global modo_track_activo, angulo_guia_manual
    grados = max(0, min(180, int(grados)))
    modo_track_activo = False
    angulo_guia_manual = grados
    btn_track.config(bg="#0284C7", text="Track")

    max_r = ax_radar.get_ylim()[1]
    linea_guia_radar.set_data([0, math.radians(grados)], [0, max_r])
    canvas.draw_idle()
    refrescar_ventanas_ampliadas()

    if enviar_con_checksum(f"2:{grados}"):
        registrar_evento("Comando", f"Servo fijado a {grados}° ({origen}) (2:{grados})")
        tituloLabel.config(text=f"Radar fijo en {grados}° ({origen})", fg="white")
        actualizar_indicador(lbl_estado_radar, f"Radar: {grados}°", COLOR_OK)

def fijar_angulo_servo():
    grados = leer_entero(entrada_angulo, "Ángulo Servo", 0, 180)
    if grados is not None:
        ordenar_posicion_servo(grados, origen="Entrada")

def activar_barrido_servo():
    global modo_track_activo, angulo_guia_manual
    modo_track_activo = False
    angulo_guia_manual = None
    btn_track.config(bg="#0284C7", text="Track")
    linea_guia_radar.set_data([], [])
    canvas.draw_idle()
    refrescar_ventanas_ampliadas()

    if enviar_con_checksum("2:AUTO"):
        registrar_evento("Comando", "Radar en modo barrido (2:AUTO)")
        tituloLabel.config(text="Radar en modo barrido automático", fg="white")
        actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)

def activar_track_servo():
    """Activa el modo Target Lock (2:TRACK) (Mejora 4)."""
    global modo_track_activo, angulo_guia_manual
    modo_track_activo = True
    angulo_guia_manual = None
    btn_track.config(bg="#8B5CF6", text="Track ON")
    linea_guia_radar.set_data([], [])
    canvas.draw_idle()
    refrescar_ventanas_ampliadas()

    if enviar_con_checksum("2:TRACK"):
        registrar_evento("Comando", "Radar en modo Target Lock (2:TRACK)")
        tituloLabel.config(text="Radar en modo Seguimiento (Target Lock < 10 cm)", fg="#C4B5FD")
        actualizar_indicador(lbl_estado_radar, "Radar: TRACK", "#8B5CF6")

def toggle_ventilador_manual():
    """Enciende o apaga manualmente el ventilador de refrigeración (Mejora 7)."""
    global ventilador_encendido_manual
    ventilador_encendido_manual = not ventilador_encendido_manual
    if ventilador_encendido_manual:
        if enviar_con_checksum("11:1"):
            btn_ventilador.config(text="Ventilador: ON", bg=COLOR_OK)
            actualizar_indicador(lbl_estado_fan, "Vent: ON (MAN)", COLOR_OK)
            registrar_evento("Comando", "Ventilador encendido manualmente (11:1)")
            tituloLabel.config(text="Refrigeración activa encendida manualmente", fg="white")
    else:
        if enviar_con_checksum("11:0"):
            btn_ventilador.config(text="Ventilador: OFF", bg="#475569")
            actualizar_indicador(lbl_estado_fan, "Vent: OFF (MAN)", COLOR_NEUTRO)
            registrar_evento("Comando", "Ventilador apagado manualmente (11:0)")
            tituloLabel.config(text="Refrigeración activa apagada manualmente", fg="white")

def toggle_distancia(estado):
    global radar_pausado
    cmd = f"4:{estado}"
    if enviar_con_checksum(cmd):
        radar_pausado = (estado == 0)
        actualizar_botones_subsistemas()
        txt = "Reanudada" if estado == 1 else "Pausada"
        registrar_evento("Comando", f"Distancia {txt} ({cmd})")
        tituloLabel.config(text=f"Distancia {txt}", fg="white")
        if estado == 0:
            actualizar_indicador(lbl_estado_radar, "Radar: PAUSA", COLOR_PAUSA)
        else:
            actualizar_indicador(lbl_estado_radar, "Radar: OK", COLOR_OK)

def toggle_orbita(estado):
    global orbita_pausada
    cmd = f"6:{estado}"
    if enviar_con_checksum(cmd):
        orbita_pausada = (estado == 0)
        txt = "Reanudada" if estado == 1 else "Pausada"
        registrar_evento("Comando", f"Órbita {txt} ({cmd})")
        tituloLabel.config(text=f"Órbita {txt}", fg="white")
        if estado == 0:
            actualizar_indicador(lbl_estado_orbita, "Órbita: PAUSA", COLOR_PAUSA)
        else:
            actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)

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
    global hilo_serie_activo
    hilo_serie_activo = False
    try:
        if mySerial and mySerial.is_open:
            enviar_con_checksum("3:2")
            time.sleep(0.05)
            mySerial.close()
    except Exception as e:
        print(f"Error al cerrar el puerto serie: {e}")

    registrar_evento("Sesión", f"Cierre de sesión y aplicación por '{usuario_activo}'")
    window.quit()
    window.destroy()

# ============================================================================
# AMPLIACIÓN DE GRÁFICOS EN VENTANA SECUNDARIA (Mejora 9 - NO registra eventos)
# ============================================================================
def abrir_grafico_ampliado(tipo):
    if tipo in ventanas_ampliadas and ventanas_ampliadas[tipo]["win"].winfo_exists():
        ventanas_ampliadas[tipo]["win"].lift()
        return

    win_amp = Toplevel(window)
    win_amp.configure(bg=COLOR_FONDO)
    win_amp.geometry("950x620")

    titulos = {
        "TH": "Vista Ampliada - Evolución Temperatura, Humedad y Media",
        "RADAR": "Vista Ampliada - Radar Ultrasonidos (Clic para apuntar servo)",
        "ORBITA": "Vista Ampliada - Órbita Ecuatorial 2D"
    }
    win_amp.title(titulos.get(tipo, "Gráfico Ampliado"))

    fig_amp = Figure(figsize=(9.2, 5.2), dpi=100, facecolor=COLOR_FONDO)

    info_amp = {"win": win_amp, "fig": fig_amp}

    if tipo == "TH":
        ax_amp = fig_amp.add_subplot(111, facecolor=COLOR_GRAFICA_INTERIOR)
        l_t, = ax_amp.plot(eje_x, temperaturas, color='#F87171', marker='o', label='Temp')
        l_h, = ax_amp.plot(eje_x, humedad, color='#38BDF8', marker='o', label='Hum')
        l_m, = ax_amp.plot(eje_x_med, medias_temp, color='#4ADE80', marker='s', linestyle='--', label='Media (10)')
        ax_amp.set_title("Evolución Tª, Humedad y Media", fontsize=12, color='white')
        ax_amp.set_xlabel("Tiempo (s)", color='white')
        ax_amp.set_ylabel("Valor", color='white')
        ax_amp.tick_params(colors='white')
        for sp in ax_amp.spines.values():
            sp.set_color('#475569')
        ax_amp.legend(loc='upper left', fontsize=9, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
        ax_amp.grid(True, color='#334155', linestyle='--', alpha=0.7)

        lbl_max = ax_amp.text(0, 0, "", fontsize=8, color='white', fontweight='bold', ha='center',
                                bbox=dict(boxstyle='round,pad=0.2', facecolor='#DC2626', alpha=0.75, edgecolor='none'), visible=False)
        lbl_min = ax_amp.text(0, 0, "", fontsize=8, color='white', fontweight='bold', ha='center',
                                bbox=dict(boxstyle='round,pad=0.2', facecolor='#16A34A', alpha=0.75, edgecolor='none'), visible=False)
        lbl_ult = ax_amp.text(0, 0, "", fontsize=8, color='black', fontweight='bold', ha='center',
                                bbox=dict(boxstyle='round,pad=0.2', facecolor='#FACC15', alpha=0.80, edgecolor='none'), visible=False)

        info_amp.update({"ax": ax_amp, "l_temp": l_t, "l_hum": l_h, "l_med": l_m,
                         "lbl_max": lbl_max, "lbl_min": lbl_min, "lbl_ult": lbl_ult})

    elif tipo == "RADAR":
        ax_amp = fig_amp.add_subplot(111, projection='polar', facecolor=COLOR_GRAFICA_INTERIOR)
        ax_amp.set_thetamin(0)
        ax_amp.set_thetamax(180)
        ax_amp.set_title("Radar Ultrasonidos (Clic para apuntar)", fontsize=12, color='white')
        ax_amp.tick_params(colors='white')
        ax_amp.spines['polar'].set_color('#475569')
        ax_amp.grid(True, color='#334155', linestyle='--', alpha=0.7)

        pts, = ax_amp.plot(angulos_radar, distancias_radar, 'ro', markersize=7, label='Objeto')
        bar, = ax_amp.plot([], [], '#4ADE80', linewidth=1.8, label='Haz')
        guia, = ax_amp.plot([], [], '#FACC15', linestyle='--', linewidth=1.8, label='Objetivo Manual')

        lbl_min = ax_amp.text(0, 0, "", fontsize=8, color='white', fontweight='bold', ha='center',
                                bbox=dict(boxstyle='round,pad=0.2', facecolor='#DC2626', alpha=0.75, edgecolor='none'), visible=False)
        lbl_ult = ax_amp.text(0, 0, "", fontsize=8, color='black', fontweight='bold', ha='center',
                                bbox=dict(boxstyle='round,pad=0.2', facecolor='#FACC15', alpha=0.80, edgecolor='none'), visible=False)

        def on_click_radar_amp(event):
            if event.inaxes == ax_amp and event.xdata is not None:
                grados = round(math.degrees(event.xdata))
                if 0 <= grados <= 180:
                    entrada_angulo.delete(0, tk.END)
                    entrada_angulo.insert(0, str(grados))
                    ordenar_posicion_servo(grados, origen="Clic Radar")

        fig_amp.canvas.mpl_connect('button_press_event', on_click_radar_amp)
        info_amp.update({"ax": ax_amp, "puntos": pts, "barrido": bar, "guia": guia,
                         "lbl_min": lbl_min, "lbl_ult": lbl_ult})

    elif tipo == "ORBITA":
        ax_amp = fig_amp.add_subplot(111, facecolor=COLOR_GRAFICA_INTERIOR)
        if ruta_imagen_tierra:
            img_t = plt.imread(ruta_imagen_tierra)
            im_art = ax_amp.imshow(img_t, extent=[-R_EARTH * 1.74, R_EARTH * 1.74, -R_EARTH * 1.42, R_EARTH * 1.42], zorder=1)
            rec = plt.Circle((0, 0), R_EARTH, transform=ax_amp.transData)
            im_art.set_clip_path(rec)
        else:
            ax_amp.add_artist(plt.Circle((0, 0), R_EARTH, color='orange', fill=False, linewidth=2))

        l_orb, = ax_amp.plot(orbita_x, orbita_y, color='#38BDF8', linestyle='--', linewidth=1.5, label='Trayectoria', zorder=2)
        p_sat, = ax_amp.plot([], [], 'ro', markersize=8, label='Satélite', zorder=3)
        ax_amp.set_xlim(-7.5e6, 7.5e6)
        ax_amp.set_ylim(-7.5e6, 7.5e6)
        ax_amp.set_aspect('equal', 'box')
        ax_amp.set_title("Órbita Ecuatorial (Polo Norte)", fontsize=12, color='white')
        ax_amp.set_xlabel("X (m)", color='white')
        ax_amp.set_ylabel("Y (m)", color='white')
        ax_amp.tick_params(colors='white')
        for sp in ax_amp.spines.values():
            sp.set_color('#475569')
        ax_amp.legend(loc='upper right', fontsize=9, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
        ax_amp.grid(True, color='#334155', linestyle=':', alpha=0.7)
        info_amp.update({"ax": ax_amp, "l_orb": l_orb, "p_sat": p_sat})

    fig_amp.tight_layout(pad=2.0)
    canvas_amp = FigureCanvasTkAgg(fig_amp, master=win_amp)
    canvas_amp.get_tk_widget().pack(fill=BOTH, expand=True, padx=10, pady=(10, 5))
    info_amp["canvas"] = canvas_amp

    def minimizar_ventana():
        if tipo in ventanas_ampliadas:
            del ventanas_ampliadas[tipo]
        win_amp.destroy()
        window.lift()

    win_amp.protocol("WM_DELETE_WINDOW", minimizar_ventana)
    Button(win_amp, text="Minimizar", bg="#2563EB", fg="white", font=("Arial", 10, "bold"),
           pady=6, command=minimizar_ventana).pack(fill=X, padx=10, pady=(0, 10))

    ventanas_ampliadas[tipo] = info_amp
    refrescar_ventanas_ampliadas()

# ============================================================================
# PANTALLA DE INICIO DE SESIÓN, REGISTRO Y ADMINISTRADOR (Mejora 8)
# ============================================================================
def ejecutar_pantalla_acceso():
    global usuario_activo
    acceso_exitoso = {"ok": False}

    login_win = Tk()
    login_win.title("Control Satelital - Autenticación de Operadores")
    login_win.geometry("540x430")
    login_win.configure(bg=COLOR_FONDO)
    login_win.resizable(False, False)

    estilo = ttk.Style()
    estilo.theme_use('clam')
    estilo.configure("TNotebook", background=COLOR_FONDO, borderwidth=0)
    estilo.configure("TNotebook.Tab", background="#1E293B", foreground="white", padding=[12, 6], font=("Arial", 9, "bold"))
    estilo.map("TNotebook.Tab", background=[("selected", "#2563EB")])

    Label(login_win, text="ESTACIÓN TERRENA - ACCESO AL SISTEMA", font=("Courier", 12, "bold"),
          bg=COLOR_FONDO, fg="white").pack(pady=(12, 8))

    notebook = ttk.Notebook(login_win)
    notebook.pack(fill=BOTH, expand=True, padx=16, pady=(0, 14))

    # ------------------------------------------------------------------------
    # PESTAÑA 1: INICIO DE SESIÓN (+ CAMBIAR CONTRASEÑA)
    # ------------------------------------------------------------------------
    tab_login = Frame(notebook, bg="#1E293B")
    notebook.add(tab_login, text="Inicio de Sesión")

    frame_form_login = Frame(tab_login, bg="#1E293B")
    frame_form_login.pack(fill=BOTH, expand=True, padx=30, pady=20)

    def mostrar_vista_login():
        for w in frame_form_login.winfo_children():
            w.destroy()

        Label(frame_form_login, text="Iniciar Sesión", font=("Arial", 12, "bold"), bg="#1E293B", fg="white").pack(pady=(0, 15))

        Label(frame_form_login, text="Nombre de usuario:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
        ent_usr = Entry(frame_form_login, font=("Arial", 10))
        ent_usr.pack(fill=X, pady=(2, 10))

        Label(frame_form_login, text="Contraseña:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
        ent_pwd = Entry(frame_form_login, font=("Arial", 10), show="*")
        ent_pwd.pack(fill=X, pady=(2, 14))

        def hacer_login():
            u = ent_usr.get().strip()
            p = ent_pwd.get().strip()
            if not u or not p:
                messagebox.showwarning("Campos vacíos", "Introduce usuario y contraseña.", parent=login_win)
                return

            usuarios = cargar_usuarios()
            if u == "Admin" and p == "Grupo_4":
                usuario_activo = "Admin"
                registrar_evento("Sesión", "Inicio de sesión en panel de control (Admin)", usuario_forzado="Admin")
                acceso_exitoso["ok"] = True
                login_win.destroy()
            elif u in usuarios and usuarios[u]["password"] == p:
                usuario_activo = u
                registrar_evento("Sesión", f"Inicio de sesión del operador '{u}'", usuario_forzado=u)
                acceso_exitoso["ok"] = True
                login_win.destroy()
            else:
                messagebox.showerror("Error de acceso", "Usuario o contraseña incorrectos.", parent=login_win)

        Button(frame_form_login, text="Entrar al Sistema", bg="#16A34A", fg="white", font=("Arial", 10, "bold"),
               pady=6, command=hacer_login).pack(fill=X, pady=(0, 12))

        lbl_cambiar = Label(frame_form_login, text="Cambiar contraseña", font=("Arial", 8, "underline"),
                            bg="#1E293B", fg="#38BDF8", cursor="hand2")
        lbl_cambiar.pack()
        lbl_cambiar.bind("<Button-1>", lambda e: mostrar_vista_cambio_password())

    def mostrar_vista_cambio_password():
        for w in frame_form_login.winfo_children():
            w.destroy()

        Label(frame_form_login, text="Recuperar / Cambiar Contraseña", font=("Arial", 11, "bold"), bg="#1E293B", fg="white").pack(pady=(0, 10))

        Label(frame_form_login, text="Nombre de usuario:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
        ent_u_rec = Entry(frame_form_login, font=("Arial", 10))
        ent_u_rec.pack(fill=X, pady=(2, 6))

        Label(frame_form_login, text="DNI asociado:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
        ent_dni_rec = Entry(frame_form_login, font=("Arial", 10))
        ent_dni_rec.pack(fill=X, pady=(2, 6))

        Label(frame_form_login, text="Nueva contraseña:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
        ent_new_pwd = Entry(frame_form_login, font=("Arial", 10), show="*")
        ent_new_pwd.pack(fill=X, pady=(2, 10))

        def guardar_nueva_pwd():
            u = ent_u_rec.get().strip()
            dni = ent_dni_rec.get().strip().upper()
            npwd = ent_new_pwd.get().strip()
            if not u or not dni or not npwd:
                messagebox.showwarning("Datos incompletos", "Rellena todos los campos.", parent=login_win)
                return

            usuarios = cargar_usuarios()
            if u in usuarios and usuarios[u]["dni"].upper() == dni:
                usuarios[u]["password"] = npwd
                guardar_usuarios(usuarios)
                registrar_evento("Sesión", f"Contraseña actualizada mediante verificación DNI para '{u}'", usuario_forzado=u)
                messagebox.showinfo("Éxito", "Contraseña actualizada correctamente.", parent=login_win)
                mostrar_vista_login()
            else:
                messagebox.showerror("Verificación fallida", "El usuario y el DNI no coinciden.", parent=login_win)

        Button(frame_form_login, text="Actualizar Contraseña", bg="#2563EB", fg="white", font=("Arial", 9, "bold"),
               pady=5, command=guardar_nueva_pwd).pack(fill=X, pady=(0, 8))

        lbl_volver = Label(frame_form_login, text="← Volver a Inicio de Sesión", font=("Arial", 8, "underline"),
                           bg="#1E293B", fg="#94A3B8", cursor="hand2")
        lbl_volver.pack()
        lbl_volver.bind("<Button-1>", lambda e: mostrar_vista_login())

    mostrar_vista_login()

    # ------------------------------------------------------------------------
    # PESTAÑA 2: REGISTRO DE NUEVOS USUARIOS
    # ------------------------------------------------------------------------
    tab_registro = Frame(notebook, bg="#1E293B")
    notebook.add(tab_registro, text="Registro")

    frame_reg = Frame(tab_registro, bg="#1E293B")
    frame_reg.pack(fill=BOTH, expand=True, padx=30, pady=18)

    Label(frame_reg, text="Registro de Nuevo Operador", font=("Arial", 12, "bold"), bg="#1E293B", fg="white").pack(pady=(0, 12))

    Label(frame_reg, text="Nombre de usuario:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
    reg_usr = Entry(frame_reg, font=("Arial", 10))
    reg_usr.pack(fill=X, pady=(2, 8))

    Label(frame_reg, text="Contraseña:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
    reg_pwd = Entry(frame_reg, font=("Arial", 10), show="*")
    reg_pwd.pack(fill=X, pady=(2, 8))

    Label(frame_reg, text="DNI (para recuperación de cuenta):", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w")
    reg_dni = Entry(frame_reg, font=("Arial", 10))
    reg_dni.pack(fill=X, pady=(2, 14))

    def registrar_nuevo_usuario():
        u = reg_usr.get().strip()
        p = reg_pwd.get().strip()
        d = reg_dni.get().strip().upper()
        if not u or not p or not d:
            messagebox.showwarning("Campos requeridos", "Todos los campos son obligatorios.", parent=login_win)
            return
        if u.lower() == "admin":
            messagebox.showerror("No permitido", "El nombre 'Admin' está reservado.", parent=login_win)
            return

        usuarios = cargar_usuarios()
        if u in usuarios:
            messagebox.showerror("Usuario existente", "Ese nombre de usuario ya está registrado.", parent=login_win)
            return

        usuarios[u] = {"password": p, "dni": d}
        guardar_usuarios(usuarios)
        registrar_evento("Sesión", f"Nuevo usuario registrado: '{u}'", usuario_forzado=u)
        messagebox.showinfo("Registro completado", f"Usuario '{u}' registrado correctamente.", parent=login_win)
        reg_usr.delete(0, tk.END)
        reg_pwd.delete(0, tk.END)
        reg_dni.delete(0, tk.END)
        notebook.select(tab_login)

    Button(frame_reg, text="Registrar Usuario", bg="#2563EB", fg="white", font=("Arial", 10, "bold"),
           pady=6, command=registrar_nuevo_usuario).pack(fill=X)

    # ------------------------------------------------------------------------
    # PESTAÑA 3: VISTA DE ADMINISTRADOR (Admin / Grupo_4)
    # ------------------------------------------------------------------------
    tab_admin = Frame(notebook, bg="#1E293B")
    notebook.add(tab_admin, text="Vista de Administrador")

    frame_admin_contenedor = Frame(tab_admin, bg="#1E293B")
    frame_admin_contenedor.pack(fill=BOTH, expand=True, padx=20, pady=14)

    def mostrar_login_admin():
        for w in frame_admin_contenedor.winfo_children():
            w.destroy()

        Label(frame_admin_contenedor, text="Acceso Restringido - Administrador", font=("Arial", 11, "bold"),
              bg="#1E293B", fg="#FBBF24").pack(pady=(15, 12))

        Label(frame_admin_contenedor, text="Usuario Administrador:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w", padx=25)
        adm_u = Entry(frame_admin_contenedor, font=("Arial", 10))
        adm_u.pack(fill=X, padx=25, pady=(2, 8))

        Label(frame_admin_contenedor, text="Contraseña Administrador:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w", padx=25)
        adm_p = Entry(frame_admin_contenedor, font=("Arial", 10), show="*")
        adm_p.pack(fill=X, padx=25, pady=(2, 14))

        def validar_admin():
            if adm_u.get().strip() == "Admin" and adm_p.get().strip() == "Grupo_4":
                registrar_evento_admin("Acceso concedido al panel de administración")
                mostrar_panel_gestion_admin()
            else:
                messagebox.showerror("Acceso denegado", "Credenciales de administrador incorrectas.", parent=login_win)

        Button(frame_admin_contenedor, text="Acceder como Administrador", bg="#D97706", fg="white",
               font=("Arial", 10, "bold"), pady=6, command=validar_admin).pack(fill=X, padx=25)

    def mostrar_panel_gestion_admin():
        for w in frame_admin_contenedor.winfo_children():
            w.destroy()

        Label(frame_admin_contenedor, text="Gestión de Usuarios Registrados", font=("Arial", 11, "bold"),
              bg="#1E293B", fg="white").pack(pady=(0, 6))

        lista_usuarios = Listbox(frame_admin_contenedor, height=7, font=("Courier", 9), bg="#0F172A", fg="white", selectbackground="#2563EB")
        lista_usuarios.pack(fill=X, pady=(0, 8))

        def refrescar_lista_admin():
            lista_usuarios.delete(0, tk.END)
            usrs = cargar_usuarios()
            for nombre, datos in usrs.items():
                lista_usuarios.insert(tk.END, f"{nombre} | DNI: {datos['dni']} | Pass: {datos['password']}")

        refrescar_lista_admin()

        frame_edicion = Frame(frame_admin_contenedor, bg="#1E293B")
        frame_edicion.pack(fill=X, pady=4)

        Label(frame_edicion, text="Nuevo Usuario:", font=("Arial", 8), bg="#1E293B", fg="white").grid(row=0, column=0, padx=2)
        ed_usr = Entry(frame_edicion, width=12, font=("Arial", 8))
        ed_usr.grid(row=0, column=1, padx=2)

        Label(frame_edicion, text="Pass:", font=("Arial", 8), bg="#1E293B", fg="white").grid(row=0, column=2, padx=2)
        ed_pwd = Entry(frame_edicion, width=11, font=("Arial", 8))
        ed_pwd.grid(row=0, column=3, padx=2)

        Label(frame_edicion, text="DNI:", font=("Arial", 8), bg="#1E293B", fg="white").grid(row=0, column=4, padx=2)
        ed_dni = Entry(frame_edicion, width=11, font=("Arial", 8))
        ed_dni.grid(row=0, column=5, padx=2)

        def al_seleccionar_usuario(evt):
            sel = lista_usuarios.curselection()
            if not sel:
                return
            linea = lista_usuarios.get(sel[0])
            nombre_sel = linea.split("|")[0].strip()
            usrs = cargar_usuarios()
            if nombre_sel in usrs:
                ed_usr.delete(0, tk.END)
                ed_usr.insert(0, nombre_sel)
                ed_pwd.delete(0, tk.END)
                ed_pwd.insert(0, usrs[nombre_sel]["password"])
                ed_dni.delete(0, tk.END)
                ed_dni.insert(0, usrs[nombre_sel]["dni"])

        lista_usuarios.bind("<<ListboxSelect>>", al_seleccionar_usuario)

        frame_btns_adm = Frame(frame_admin_contenedor, bg="#1E293B")
        frame_btns_adm.pack(fill=X, pady=(6, 0))

        def editar_usuario_admin():
            sel = lista_usuarios.curselection()
            if not sel:
                messagebox.showwarning("Selección", "Selecciona un usuario de la lista.", parent=login_win)
                return
            nombre_orig = lista_usuarios.get(sel[0]).split("|")[0].strip()
            nuevo_nombre = ed_usr.get().strip()
            nueva_pwd = ed_pwd.get().strip()
            nuevo_dni = ed_dni.get().strip().upper()
            if not nuevo_nombre or not nueva_pwd or not nuevo_dni:
                return

            usrs = cargar_usuarios()
            if nombre_orig in usrs:
                del usrs[nombre_orig]
            usrs[nuevo_nombre] = {"password": nueva_pwd, "dni": nuevo_dni}
            guardar_usuarios(usrs)
            registrar_evento_admin(f"Usuario editado [{nombre_orig} -> {nuevo_nombre}]")
            refrescar_lista_admin()

        def eliminar_usuario_admin():
            sel = lista_usuarios.curselection()
            if not sel:
                messagebox.showwarning("Selección", "Selecciona un usuario para eliminar.", parent=login_win)
                return
            nombre_orig = lista_usuarios.get(sel[0]).split("|")[0].strip()
            usrs = cargar_usuarios()
            if nombre_orig in usrs:
                del usrs[nombre_orig]
                guardar_usuarios(usrs)
                registrar_evento_admin(f"Usuario eliminado [{nombre_orig}]")
                refrescar_lista_admin()

        Button(frame_btns_adm, text="Guardar Cambios", bg="#2563EB", fg="white", font=("Arial", 8, "bold"),
               command=editar_usuario_admin).pack(side=LEFT, expand=True, fill=X, padx=(0, 3))
        Button(frame_btns_adm, text="Eliminar Usuario", bg="#DC2626", fg="white", font=("Arial", 8, "bold"),
               command=eliminar_usuario_admin).pack(side=LEFT, expand=True, fill=X, padx=(3, 3))
        Button(frame_btns_adm, text="Cerrar Admin", bg="#475569", fg="white", font=("Arial", 8, "bold"),
               command=mostrar_login_admin).pack(side=LEFT, expand=True, fill=X, padx=(3, 0))

    mostrar_login_admin()
    login_win.mainloop()
    return acceso_exitoso["ok"]

# ============================================================================
# ARRANQUE: PRIMERO AUTENTICACIÓN, LUEGO INTERFAZ PRINCIPAL
# ============================================================================
if not ejecutar_pantalla_acceso():
    hilo_serie_activo = False
    if mySerial and mySerial.is_open:
        mySerial.close()
    raise SystemExit(0)

if mySerial is None or not mySerial.is_open:
    registrar_evento("Alarma", f"Error: El puerto serie no está abierto ({device})")

# Iniciar hilo de lectura serie en segundo plano
threading.Thread(target=hilo_lector_serie, daemon=True).start()

# ============================================================================
# VENTANA PRINCIPAL DE CONTROL Y TELEMETRÍA
# ============================================================================
window = Tk()
window.title(f"Control y Monitorización Arduino - Operador: {usuario_activo}")
window.geometry("1480x660")
window.configure(bg=COLOR_FONDO)

window.rowconfigure(0, weight=0)
for r in range(1, 14):
    window.rowconfigure(r, weight=1)
window.rowconfigure(14, weight=0)
window.columnconfigure(0, weight=1)
window.columnconfigure(1, weight=4)

# --- FILA 0: LATIDO + TÍTULO + INDICADORES DE ESTADO ---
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

tituloLabel = Label(frame_superior, text=f"[{usuario_activo}] Pulsa Iniciar para empezar", font=("Courier", 11, "bold"), bg=COLOR_FONDO, fg="white", anchor="w")
tituloLabel.pack(side=LEFT, fill=X, expand=True)

frame_estados = Frame(frame_superior, bg=COLOR_FONDO)
frame_estados.pack(side=RIGHT)

lbl_estado_th = Label(frame_estados, text="T/H: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=12, pady=4, relief="ridge", bd=1)
lbl_estado_th.pack(side=LEFT, padx=2)

lbl_estado_radar = Label(frame_estados, text="Radar: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=13, pady=4, relief="ridge", bd=1)
lbl_estado_radar.pack(side=LEFT, padx=2)

lbl_estado_orbita = Label(frame_estados, text="Órbita: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=13, pady=4, relief="ridge", bd=1)
lbl_estado_orbita.pack(side=LEFT, padx=2)

lbl_estado_media = Label(frame_estados, text="Media: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=13, pady=4, relief="ridge", bd=1)
lbl_estado_media.pack(side=LEFT, padx=2)

lbl_estado_fan = Label(frame_estados, text="Vent: ESPERA", font=("Arial", 8, "bold"), bg=COLOR_NEUTRO, fg="white", width=13, pady=4, relief="ridge", bd=1)
lbl_estado_fan.pack(side=LEFT, padx=2)

color_com_inicial = COLOR_NEUTRO if (mySerial and mySerial.is_open) else COLOR_FALLO
texto_com_inicial = "Com: ESPERA" if (mySerial and mySerial.is_open) else "Com: SIN PUERTO"
lbl_estado_com = Label(frame_estados, text=texto_com_inicial, font=("Arial", 8, "bold"), bg=color_com_inicial, fg="white", width=14, pady=4, relief="ridge", bd=1)
lbl_estado_com.pack(side=LEFT, padx=(2, 0))

# --- COLUMNA 0: CONTROLES ---
# Fila 1: Iniciar
AButton = Button(window, text="Iniciar", bg="#0AAE28", fg="white", font=("Arial", 10, "bold"), command=AClick)
AButton.grid(row=1, column=0, padx=10, pady=2, sticky=N + S + E + W)

# Fila 2: Botones alternables Parar / Reanudar por subsistema (Mejora 3)
frame_parar = Frame(window, bg=COLOR_FONDO)
frame_parar.grid(row=2, column=0, padx=10, pady=2, sticky="nsew")
frame_parar.columnconfigure(0, weight=1, uniform="parar_half")
frame_parar.columnconfigure(1, weight=1, uniform="parar_half")
frame_parar.rowconfigure(0, weight=1)

BButtonTH = Button(frame_parar, text="Parar T/H", bg=COLOR_FALLO, fg="white", font=("Arial", 9, "bold"), command=ToggleTHClick)
BButtonTH.grid(row=0, column=0, padx=(0, 2), sticky="nsew")

BButtonRadar = Button(frame_parar, text="Parar Radar", bg=COLOR_FALLO, fg="white", font=("Arial", 9, "bold"), command=ToggleRadarClick)
BButtonRadar.grid(row=0, column=1, padx=(2, 0), sticky="nsew")

# Fila 3: Botón Reanudar Todo
CButton = Button(window, text="Reanudar Todo", bg='#818CF8', fg="white", font=("Arial", 10, "bold"), command=CClick)
CButton.grid(row=3, column=0, padx=10, pady=2, sticky=N + S + E + W)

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

# Fila 7: Ángulo Servo (0-180°) + Barrido + Track (Mejora 4)
frame_ang = Frame(window, bg=COLOR_FONDO)
frame_ang.grid(row=7, column=0, padx=10, pady=1, sticky=N + S + E + W)
Label(frame_ang, text="Ángulo (0-180°):", width=14, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_angulo = Entry(frame_ang, width=4, font=('Arial', 9), justify='center')
entrada_angulo.insert(0, "90")
entrada_angulo.pack(side=LEFT, padx=2)
Button(frame_ang, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_angulo_servo).pack(side=LEFT, padx=1)
Button(frame_ang, text="Barrido", bg="#7C3AED", fg="white", font=('Arial', 8, 'bold'), command=activar_barrido_servo).pack(side=LEFT, padx=1)
btn_track = Button(frame_ang, text="Track", bg="#0284C7", fg="white", font=('Arial', 8, 'bold'), command=activar_track_servo)
btn_track.pack(side=LEFT, padx=1)

# Filas 8 y 9: Dónde se calcula la media
MediaSat = Button(window, text='Media Satélite (10:1)', bg="#FBAE14", fg='white', font=('Arial', 9, 'bold'), command=MediaSateliteClick)
MediaSat.grid(row=8, column=0, padx=10, pady=2, sticky=N + S + E + W)

MediaTie = Button(window, text='Media Tierra (10:0)', bg="#19E4DE", fg='white', font=('Arial', 9, 'bold'), command=MediaTierraClick)
MediaTie.grid(row=9, column=0, padx=10, pady=2, sticky=N + S + E + W)

# Fila 10: Temperatura Máxima Alarma + Control Manual Ventilador (Mejora 7)
frame_max = Frame(window, bg=COLOR_FONDO)
frame_max.grid(row=10, column=0, padx=10, pady=2, sticky=N + S + E + W)
Label(frame_max, text="T. Máx (°C):", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
entrada_max_temp = Entry(frame_max, width=5, font=('Arial', 9), justify='center')
entrada_max_temp.insert(0, "30.0")
entrada_max_temp.pack(side=LEFT, padx=3)
Button(frame_max, text="Fijar", bg="#F59E0B", fg="white", font=('Arial', 8, 'bold'), command=enviar_max_temp).pack(side=LEFT, padx=(0, 4))
btn_ventilador = Button(frame_max, text="Ventilador: OFF", bg="#475569", fg="white", font=('Arial', 8, 'bold'), command=toggle_ventilador_manual)
btn_ventilador.pack(side=LEFT, fill=X, expand=True)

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

# Fila 13: Cerrar
CerrarButton = Button(window, text="Cerrar", bg="#DC2626", fg="white", font=("Arial", 9, "bold"), command=cerrar_programa)
CerrarButton.grid(row=13, column=0, padx=10, pady=(2, 6), sticky=E + W)

# ============================================================================
# COLUMNA 1: FIGURA CON LAS 3 GRÁFICAS + ETIQUETAS + CLICS INTERACTIVOS
# ============================================================================
fig = Figure(figsize=(12.2, 4.5), dpi=90, facecolor=COLOR_FONDO)
ax = fig.add_subplot(131, facecolor=COLOR_GRAFICA_INTERIOR)
ax_radar = fig.add_subplot(132, projection='polar', facecolor=COLOR_GRAFICA_INTERIOR)
ax_orbita = fig.add_subplot(133, facecolor=COLOR_GRAFICA_INTERIOR)

# Subgráfica 1: Temperatura, Humedad y Media
linea_temp, = ax.plot([], [], color='#F87171', marker='o', label='Temp')
linea_hum, = ax.plot([], [], color='#38BDF8', marker='o', label='Hum')
linea_med, = ax.plot([], [], color='#4ADE80', marker='s', linestyle='--', label='Media (10)')
ax.set_title("Evolución Tª, Humedad y Media (Clic ampliar)", fontsize=9, color='white')
ax.set_xlabel("Tiempo (s)", color='white')
ax.set_ylabel("Valor", color='white')
ax.tick_params(colors='white')
for spine in ax.spines.values():
    spine.set_color('#475569')
ax.legend(loc='upper left', fontsize=8, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
ax.grid(True, color='#334155', linestyle='--', alpha=0.7)

# Etiquetas dinámicas translucidas en T/H (Mejora 6)
lbl_th_max = ax.text(0, 0, "", fontsize=7, color='white', fontweight='bold', ha='center',
                     bbox=dict(boxstyle='round,pad=0.18', facecolor='#DC2626', alpha=0.75, edgecolor='none'), visible=False)
lbl_th_min = ax.text(0, 0, "", fontsize=7, color='white', fontweight='bold', ha='center',
                     bbox=dict(boxstyle='round,pad=0.18', facecolor='#16A34A', alpha=0.75, edgecolor='none'), visible=False)
lbl_th_ult = ax.text(0, 0, "", fontsize=7, color='black', fontweight='bold', ha='center',
                     bbox=dict(boxstyle='round,pad=0.18', facecolor='#FACC15', alpha=0.80, edgecolor='none'), visible=False)

# Subgráfica 2: Radar Ultrasonidos (0° a 180°)
ax_radar.set_thetamin(0)
ax_radar.set_thetamax(180)
ax_radar.set_title("Radar (Clic: apuntar | Doble clic: ampliar)", fontsize=9, color='white')
ax_radar.tick_params(colors='white')
ax_radar.spines['polar'].set_color('#475569')
ax_radar.grid(True, color='#334155', linestyle='--', alpha=0.7)
puntos_radar, = ax_radar.plot([], [], 'ro', markersize=6, label='Objeto')
linea_barrido, = ax_radar.plot([], [], '#4ADE80', linewidth=1.5)
linea_guia_radar, = ax_radar.plot([], [], '#FACC15', linestyle='--', linewidth=1.6)

# Etiquetas dinámicas translúcidas en Radar (Mejora 6)
lbl_rad_min = ax_radar.text(0, 0, "", fontsize=7, color='white', fontweight='bold', ha='center',
                            bbox=dict(boxstyle='round,pad=0.18', facecolor='#DC2626', alpha=0.75, edgecolor='none'), visible=False)
lbl_rad_ult = ax_radar.text(0, 0, "", fontsize=7, color='black', fontweight='bold', ha='center',
                            bbox=dict(boxstyle='round,pad=0.18', facecolor='#FACC15', alpha=0.80, edgecolor='none'), visible=False)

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
ax_orbita.set_title("Órbita Ecuatorial (Clic ampliar)", fontsize=9, color='white')
ax_orbita.set_xlabel("X (m)", color='white')
ax_orbita.set_ylabel("Y (m)", color='white')
ax_orbita.tick_params(colors='white')
for spine in ax_orbita.spines.values():
    spine.set_color('#475569')
ax_orbita.legend(loc='upper right', fontsize=8, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
ax_orbita.grid(True, color='#334155', linestyle=':', alpha=0.7)

# ============================================================================
# MANEJADOR DE CLICS EN LAS GRÁFICAS (Mejoras 5 y 9)
# ============================================================================
def al_hacer_clic_en_figura(event):
    if event.inaxes == ax:
        abrir_grafico_ampliado("TH")
    elif event.inaxes == ax_orbita:
        abrir_grafico_ampliado("ORBITA")
    elif event.inaxes == ax_radar:
        if event.dblclick:
            abrir_grafico_ampliado("RADAR")
        elif event.xdata is not None:
            grados = round(math.degrees(event.xdata))
            if 0 <= grados <= 180:
                entrada_angulo.delete(0, tk.END)
                entrada_angulo.insert(0, str(grados))
                ordenar_posicion_servo(grados, origen="Clic Radar")

fig.canvas.mpl_connect('button_press_event', al_hacer_clic_en_figura)
fig.tight_layout(pad=2.2)

canvas = FigureCanvasTkAgg(fig, master=window)
canvas_widget = canvas.get_tk_widget()
canvas_widget.configure(bg=COLOR_FONDO, highlightthickness=0)
canvas_widget.grid(row=1, column=1, rowspan=14, padx=10, pady=10, sticky=N + S + E + W)

window.protocol("WM_DELETE_WINDOW", cerrar_programa)
window.after(100, procesar_cola_serie)
window.mainloop()