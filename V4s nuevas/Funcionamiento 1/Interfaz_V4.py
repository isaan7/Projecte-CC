import tkinter as tk
from tkinter import *
from tkinter import messagebox, ttk
import serial
import time
from datetime import datetime
import math
import os
import sys
import subprocess
import json
import csv
import threading
import queue
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    OPENPYXL_DISPONIBLE = True
except ImportError:
    OPENPYXL_DISPONIBLE = False

# ============================================================================
# RUTAS Y FICHEROS PERSISTENTES
# ============================================================================
CARPETA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
FICHERO_EVENTOS = os.path.join(CARPETA_SCRIPT, "eventos_satelite.txt")
FICHERO_EXCEL_EVENTOS = os.path.join(CARPETA_SCRIPT, "eventos_satelite.xlsx")
FICHERO_EXCEL_OPERADOR = os.path.join(CARPETA_SCRIPT, "eventos_satelite_operador.xlsx")
FICHERO_CSV_RESPALDO = os.path.join(CARPETA_SCRIPT, "eventos_satelite.csv")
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
COLOR_OK = "#16A34A"        # Verde: funcionando / Reanudar / Encender
COLOR_PAUSA = "#D97706"     # Amarillo: pausado
COLOR_FALLO = "#DC2626"     # Rojo: alarma / fallo / Parar / Apagar
COLOR_NEUTRO = "#334155"    # Gris pizarra

# ============================================================================
# ESTADO DE SESIÓN Y TELEMETRÍA GLOBAL
# ============================================================================
SESION_ACTUAL = {"usuario": None, "es_admin": False, "es_superadmin": False}

temperaturas = []
humedad = []
medias_temp = []
eje_x = []
eje_x_med = []

R_EARTH = 6371000.0
orbita_x = []
orbita_y = []
orbita_z = []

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

# Estado Radar y Línea Guía Manual
angulos_radar = []
distancias_radar = []
modo_track_activo = False
angulo_guia_manual = None

# Estado Ventilador Unificado
ventilador_encendido = False

# Acumulador temporal para volcado de Caja Negra
buffer_descarga_bb = {}

# Referencias a ventanas ampliadas activas y estado de sesión UI
ventanas_ampliadas = {}
sesion_ui_activa = False
cerrar_app_definitivo = False

# ============================================================================
# PREPARACIÓN DE MALLA Y TEXTURA 3D DE LA TIERRA (Coordinada con R_EARTH)
# ============================================================================
posibles_nombres = ["tierra.jpg", "tierra.png", "tierra.png.jpg"]
ruta_imagen_tierra = next(
    (os.path.join(CARPETA_SCRIPT, nombre) for nombre in posibles_nombres if os.path.exists(os.path.join(CARPETA_SCRIPT, nombre))),
    None
)

def generar_esfera_tierra_3d(n_lon=120, n_lat=60):
    """Genera coordenadas (X, Y, Z) de radio R_EARTH y mapea exactamente la textura equirectangular."""
    u = np.linspace(0, 2 * np.pi, n_lon)
    v = np.linspace(0, np.pi, n_lat)
    U, V = np.meshgrid(u, v)

    X = R_EARTH * np.cos(U) * np.sin(V)
    Y = R_EARTH * np.sin(U) * np.sin(V)
    Z = R_EARTH * np.cos(V)

    # Centros de cada celda (n_lat - 1, n_lon - 1) para encajar exactamente con facecolors de plot_surface
    u_centros = 0.5 * (u[:-1] + u[1:])
    v_centros = 0.5 * (v[:-1] + v[1:])

    facecolors = None
    if ruta_imagen_tierra:
        try:
            img = plt.imread(ruta_imagen_tierra)
            if img.dtype == np.uint8:
                img = img.astype(np.float32) / 255.0
            if img.ndim == 3 and img.shape[2] >= 3:
                h_img, w_img = img.shape[0], img.shape[1]

                # Desplazamiento de +w_img//2 para alinear el meridiano 0° (centro de la imagen) con u = 0 (+X)
                idx_x = (np.round(u_centros / (2 * np.pi) * (w_img - 1)).astype(int) + (w_img // 2)) % w_img
                idx_y = np.clip(np.round(v_centros / np.pi * (h_img - 1)).astype(int), 0, h_img - 1)

                IX, IY = np.meshgrid(idx_x, idx_y)
                facecolors = img[IY, IX, :3]
        except Exception as e:
            print(f"No se pudo cargar textura 3D de la Tierra: {e}")

    if facecolors is None:
        U_c, V_c = np.meshgrid(u_centros, v_centros)
        facecolors = np.zeros((n_lat - 1, n_lon - 1, 3), dtype=np.float32)
        facecolors[:, :] = [0.10, 0.38, 0.72]
        continente = (np.sin(2 * U_c) * np.sin(V_c) > 0.25)
        facecolors[continente] = [0.18, 0.58, 0.28]

    return X, Y, Z, facecolors

ESFERA_X, ESFERA_Y, ESFERA_Z, ESFERA_COLORES = generar_esfera_tierra_3d()

# ============================================================================
# GESTIÓN DE USUARIOS Y ROLES
# ============================================================================
def cargar_usuarios():
    if not os.path.exists(FICHERO_USUARIOS):
        return {}
    try:
        with open(FICHERO_USUARIOS, "r", encoding="utf-8") as f:
            data = json.load(f)
            for k, v in data.items():
                if "is_admin" not in v:
                    v["is_admin"] = False
            return data
    except Exception:
        return {}

def guardar_usuarios(usuarios):
    try:
        with open(FICHERO_USUARIOS, "w", encoding="utf-8") as f:
            json.dump(usuarios, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"Error guardando usuarios: {e}")

def obtener_usuario_actual():
    usr = SESION_ACTUAL.get("usuario")
    return usr if usr else "Desconocido"

def usuario_actual_tiene_permisos_admin():
    return bool(SESION_ACTUAL.get("es_admin", False) or SESION_ACTUAL.get("es_superadmin", False))

# ============================================================================
# GESTIÓN INTEGRADA DE EXCEL (.xlsx): ESCRITURA, LECTURA Y APERTURA EXTERNA
# ============================================================================
def inicializar_libro_excel(ruta_xlsx):
    """Crea un libro Excel con cabeceras formateadas y anchos de columna adecuados."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Registro_Eventos"
    cabeceras = ["Fecha y Hora", "Usuario", "Tipo de Evento", "Descripción", "Confidencial Admin"]
    ws.append(cabeceras)

    estilo_cabecera = Font(bold=True, color="FFFFFF")
    relleno_cabecera = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    for col_idx in range(1, 6):
        celda = ws.cell(row=1, column=col_idx)
        celda.font = estilo_cabecera
        celda.fill = relleno_cabecera

    ws.column_dimensions["A"].width = 21
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 58
    ws.column_dimensions["E"].width = 19
    return wb, ws

def guardar_evento_en_excel(fecha_hora, usuario, tipo_evento, descripcion, es_admin_event=False):
    """Añade una fila persistente al libro Excel de eventos (o CSV si openpyxl no está instalado)."""
    if OPENPYXL_DISPONIBLE:
        try:
            if os.path.exists(FICHERO_EXCEL_EVENTOS):
                wb = openpyxl.load_workbook(FICHERO_EXCEL_EVENTOS)
                ws = wb.active
            else:
                wb, ws = inicializar_libro_excel(FICHERO_EXCEL_EVENTOS)
            ws.append([fecha_hora, usuario, tipo_evento, descripcion, "SÍ" if es_admin_event else "NO"])
            wb.save(FICHERO_EXCEL_EVENTOS)
        except PermissionError:
            print(f"Aviso: '{FICHERO_EXCEL_EVENTOS}' está abierto en Excel; el evento se respaldó en TXT.")
        except Exception as e:
            print(f"Error al guardar en Excel ({FICHERO_EXCEL_EVENTOS}): {e}")
    else:
        try:
            existe = os.path.exists(FICHERO_CSV_RESPALDO)
            with open(FICHERO_CSV_RESPALDO, "a", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                if not existe:
                    writer.writerow(["Fecha y Hora", "Usuario", "Tipo de Evento", "Descripción", "Confidencial Admin"])
                writer.writerow([fecha_hora, usuario, tipo_evento, descripcion, "SÍ" if es_admin_event else "NO"])
        except Exception as e:
            print(f"Error al guardar en CSV de respaldo: {e}")

def leer_eventos_desde_excel(incluir_admin=False):
    """Lee las filas desde el Excel principal (o respaldo TXT/CSV) filtrando eventos confidenciales según el rol."""
    registros = []
    if OPENPYXL_DISPONIBLE and os.path.exists(FICHERO_EXCEL_EVENTOS):
        try:
            wb = openpyxl.load_workbook(FICHERO_EXCEL_EVENTOS, read_only=True)
            ws = wb.active
            for fila in ws.iter_rows(min_row=2, values_only=True):
                if not fila or not fila[0]:
                    continue
                fecha_ev = str(fila[0])
                usr_ev = str(fila[1]) if len(fila) > 1 and fila[1] is not None else ""
                tipo_ev = str(fila[2]) if len(fila) > 2 and fila[2] is not None else ""
                desc_ev = str(fila[3]) if len(fila) > 3 and fila[3] is not None else ""
                conf_adm = str(fila[4]).upper() if len(fila) > 4 and fila[4] is not None else "NO"

                es_confidencial = (conf_adm == "SÍ" or tipo_ev == "Administrador")
                if es_confidencial and not incluir_admin:
                    continue
                registros.append((fecha_ev, usr_ev, tipo_ev, desc_ev, es_confidencial))
            wb.close()
            return registros
        except Exception as e:
            print(f"Error leyendo Excel, usando respaldo TXT: {e}")

    # Respaldo desde fichero de texto si openpyxl no está instalado o aún no existe el .xlsx
    if os.path.exists(FICHERO_EVENTOS):
        with open(FICHERO_EVENTOS, "r", encoding="utf-8") as f:
            for linea in f:
                linea_limpia = linea.strip()
                if not linea_limpia:
                    continue
                if "--> (Administrador)" in linea_limpia:
                    if not incluir_admin:
                        continue
                    registros.append(("", "Admin", "Administrador", linea_limpia, True))
                else:
                    partes = [p.strip() for p in linea_limpia.split("|")]
                    if len(partes) == 4:
                        registros.append((partes[0], partes[1], partes[2], partes[3], False))
    return registros

def abrir_archivo_excel_externo(parent_win=None):
    """Abre el archivo Excel directamente desde la interfaz respetando la privacidad de eventos de administrador."""
    es_admin = usuario_actual_tiene_permisos_admin()

    if OPENPYXL_DISPONIBLE:
        if not os.path.exists(FICHERO_EXCEL_EVENTOS):
            wb, _ = inicializar_libro_excel(FICHERO_EXCEL_EVENTOS)
            wb.save(FICHERO_EXCEL_EVENTOS)

        if es_admin:
            ruta_a_abrir = FICHERO_EXCEL_EVENTOS
        else:
            # Generar copia sin eventos confidenciales de administración para usuarios estándar
            try:
                wb_op, ws_op = inicializar_libro_excel(FICHERO_EXCEL_OPERADOR)
                filas_publicas = leer_eventos_desde_excel(incluir_admin=False)
                for f_ev, u_ev, t_ev, d_ev, _ in filas_publicas:
                    ws_op.append([f_ev, u_ev, t_ev, d_ev, "NO"])
                wb_op.save(FICHERO_EXCEL_OPERADOR)
                ruta_a_abrir = FICHERO_EXCEL_OPERADOR
            except PermissionError:
                messagebox.showwarning(
                    "Excel en uso",
                    f"Cierra '{os.path.basename(FICHERO_EXCEL_OPERADOR)}' en Excel antes de volver a abrirlo.",
                    parent=parent_win
                )
                return
    else:
        ruta_a_abrir = FICHERO_CSV_RESPALDO if os.path.exists(FICHERO_CSV_RESPALDO) else FICHERO_EVENTOS

    if not os.path.exists(ruta_a_abrir):
        messagebox.showinfo("Sin datos", "Todavía no se ha generado ningún archivo de eventos.", parent=parent_win)
        return

    try:
        if sys.platform.startswith("win"):
            os.startfile(ruta_a_abrir)
        elif sys.platform.startswith("darwin"):
            subprocess.Popen(["open", ruta_a_abrir])
        else:
            subprocess.Popen(["xdg-open", ruta_a_abrir])

        if 'tituloLabel' in globals() and sesion_ui_activa:
            tituloLabel.config(text=f"Abriendo registro en Excel: {os.path.basename(ruta_a_abrir)}", fg="#38BDF8")
    except Exception as e:
        messagebox.showerror("Error al abrir Excel", f"No se pudo abrir el archivo:\n{e}", parent=parent_win)

def registrar_evento(tipo_evento, descripcion, usuario_forzado=None):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    usr = usuario_forzado if usuario_forzado is not None else obtener_usuario_actual()
    linea_log = f"{fecha_hora} | {usr} | {tipo_evento} | {descripcion}\n"
    try:
        with open(FICHERO_EVENTOS, "a", encoding="utf-8") as f:
            f.write(linea_log)
    except Exception as e:
        print(f"Error al guardar evento: {e}")
    guardar_evento_en_excel(fecha_hora, usr, tipo_evento, descripcion, es_admin_event=False)

def registrar_evento_admin(accion_detalle, actor="Admin"):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linea_log = f"[{fecha_hora}] --> (Administrador) [{actor}] {accion_detalle}\n"
    try:
        with open(FICHERO_EVENTOS, "a", encoding="utf-8") as f:
            f.write(linea_log)
    except Exception as e:
        print(f"Error al guardar evento admin: {e}")
    guardar_evento_en_excel(fecha_hora, actor, "Administrador", accion_detalle, es_admin_event=True)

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
        if 'tituloLabel' in globals() and sesion_ui_activa:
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
                    if raw_linea and sesion_ui_activa:
                        cola_recepcion_serie.put(raw_linea)
                else:
                    time.sleep(0.02)
            except Exception as e:
                print(f"Error en hilo serie: {e}")
                time.sleep(0.2)
        else:
            time.sleep(0.2)

# ============================================================================
# VENTANA DE EVENTOS CON LECTURA/APERTURA EN EXCEL Y LIMPIEZA DE CONSOLA
# ============================================================================
def guardar_observacion():
    texto = entrada_observacion.get().strip()
    if texto:
        registrar_evento("Observación", texto)
        entrada_observacion.delete(0, tk.END)
        tituloLabel.config(text="Observación registrada en historial y Excel", fg="white")

def abrir_ventana_eventos():
    """Muestra eventos leídos desde Excel, permite limpiar la consola y abrir el Excel directamente."""
    es_admin = usuario_actual_tiene_permisos_admin()

    ventana_log = Toplevel(window)
    ventana_log.title("Registro de Eventos del Sistema (Vinculado a Excel)")
    ventana_log.geometry("960x500")
    ventana_log.configure(bg=COLOR_FONDO)

    frame_filtros = Frame(ventana_log, bg=COLOR_FONDO)
    frame_filtros.pack(fill=X, padx=10, pady=10)

    Label(frame_filtros, text="Tipo:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=4)
    opciones_filtro = ["Todos", "Comando", "Alarma", "Observación", "Sesión"]
    if es_admin:
        opciones_filtro.append("Administrador")

    combo_tipo = ttk.Combobox(frame_filtros, values=opciones_filtro, state="readonly", width=14)
    combo_tipo.set("Todos")
    combo_tipo.pack(side=LEFT, padx=4)

    Label(frame_filtros, text="Fecha/Hora:", font=("Arial", 9, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT, padx=4)
    entrada_fecha = Entry(frame_filtros, width=15)
    entrada_fecha.pack(side=LEFT, padx=4)

    texto_eventos = Text(ventana_log, wrap=WORD, font=("Courier", 9), bg="#1E293B", fg="white")
    texto_eventos.pack(fill=BOTH, expand=True, padx=10, pady=(0, 6))

    nombre_archivo_visible = (
        os.path.basename(FICHERO_EXCEL_EVENTOS if es_admin else FICHERO_EXCEL_OPERADOR)
        if OPENPYXL_DISPONIBLE else os.path.basename(FICHERO_CSV_RESPALDO)
    )
    lbl_pie_excel = Label(
        ventana_log,
        text=f"Vinculado a Excel: {nombre_archivo_visible} (Limpiar consola vacía esta vista sin borrar el Excel)",
        font=("Arial", 8, "italic"),
        bg=COLOR_FONDO,
        fg="#94A3B8"
    )
    lbl_pie_excel.pack(anchor="w", padx=12, pady=(0, 8))

    def actualizar_lista():
        texto_eventos.delete("1.0", tk.END)
        tipo_sel = combo_tipo.get()
        fecha_sel = entrada_fecha.get().strip()

        registros = leer_eventos_desde_excel(incluir_admin=es_admin)
        if not registros:
            texto_eventos.insert(tk.END, "Todavía no hay eventos registrados.\n")
            return

        for fecha_ev, usr_ev, tipo_ev, desc_ev, es_conf in registros:
            coincide_tipo = (tipo_sel == "Todos" or tipo_ev == tipo_sel)
            coincide_fecha = (fecha_sel == "" or fecha_sel in fecha_ev or fecha_sel in desc_ev)
            if not (coincide_tipo and coincide_fecha):
                continue

            if es_conf:
                if fecha_ev:
                    texto_eventos.insert(tk.END, f"[{fecha_ev}] --> (Administrador) [{usr_ev}] {desc_ev}\n")
                else:
                    texto_eventos.insert(tk.END, f"{desc_ev}\n")
            else:
                texto_eventos.insert(tk.END, f"[{fecha_ev}] [Usuario: {usr_ev}] ({tipo_ev.upper()}) -> {desc_ev}\n")

    def limpiar_consola_visual():
        """Vacía la vista de la consola para evitar saturación visual manteniendo intacto el archivo Excel."""
        texto_eventos.delete("1.0", tk.END)
        texto_eventos.insert(
            tk.END,
            f"--- Consola visual limpiada. Todos los registros siguen guardados en '{nombre_archivo_visible}' ---\n"
        )

    Button(frame_filtros, text="Filtrar / Recargar", bg="#3B82F6", fg="white", font=("Arial", 9, "bold"),
           command=actualizar_lista).pack(side=LEFT, padx=3)
    Button(frame_filtros, text="Limpiar Consola", bg="#D97706", fg="white", font=("Arial", 9, "bold"),
           command=limpiar_consola_visual).pack(side=LEFT, padx=3)
    Button(frame_filtros, text="Abrir en Excel", bg="#15803D", fg="white", font=("Arial", 9, "bold"),
           command=lambda: abrir_archivo_excel_externo(ventana_log)).pack(side=LEFT, padx=3)

    if es_admin:
        Label(frame_filtros, text="[Vista Admin]", font=("Arial", 8, "bold"),
              bg=COLOR_FONDO, fg="#FBBF24").pack(side=RIGHT, padx=5)

    actualizar_lista()

# ============================================================================
# PERSISTENCIA DE CAJA NEGRA
# ============================================================================
def guardar_caja_negra_txt(datos_bb):
    fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    usr = obtener_usuario_actual()
    try:
        with open(FICHERO_CAJA_NEGRA, "a", encoding="utf-8") as f:
            f.write("====================================================================\n")
            f.write(f"VOLCADO DE CAJA NEGRA RECIBIDO: {fecha_hora} (Operador: {usr})\n")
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
    if not sesion_ui_activa:
        return
    lbl_heartbeat.config(text="♥ LATIDO", bg="#22C55E", fg="#052E16")
    window.after(220, lambda: lbl_heartbeat.config(text="♡ LATIDO", bg="#1E293B", fg="#94A3B8") if sesion_ui_activa else None)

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
# ACTUALIZACIÓN DE ETIQUETAS, ÓRBITA 3D Y VENTANAS AMPLIADAS
# ============================================================================
def actualizar_etiquetas_th(ax_obj, lbl_max, lbl_min, lbl_ult):
    datos_validos = [(x, t, h) for x, t, h in zip(eje_x, temperaturas, humedad) if t is not None and h is not None]
    if not datos_validos:
        lbl_max.set_visible(False)
        lbl_min.set_visible(False)
        lbl_ult.set_visible(False)
        return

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

def calcular_angulos_camara_satelite():
    """Calcula (elev, azim) en grados para mantener la cámara 3D siempre centrada sobre el satélite."""
    if not orbita_x or not orbita_y:
        return 25.0, 45.0
    x = orbita_x[-1]
    y = orbita_y[-1]
    z = orbita_z[-1] if orbita_z else 0.0
    azim = math.degrees(math.atan2(y, x))
    r_xy = math.hypot(x, y)
    elev = math.degrees(math.atan2(z, r_xy)) + 20.0
    return elev, azim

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
            info["l_orb"].set_data_3d(orbita_x, orbita_y, orbita_z)
            if orbita_x and orbita_y:
                info["p_sat"].set_data_3d([orbita_x[-1]], [orbita_y[-1]], [orbita_z[-1]])
            else:
                info["p_sat"].set_data_3d([], [], [])
            info["canvas"].draw_idle()

# ============================================================================
# PROCESAMIENTO DE COLA SERIE EN HILO PRINCIPAL DE TKINTER
# ============================================================================
def procesar_cola_serie():
    global tiempo_inicio, modo_track_activo

    if not sesion_ui_activa:
        return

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

            # CÓDIGO 7: Posición Orbital 3D -> "7:X:Y:Z"
            elif codigo == '7' and len(trozos) >= 4 and not sistema_pausado and not orbita_pausada:
                x_pos = float(trozos[1])
                y_pos = float(trozos[2])
                z_pos = float(trozos[3])

                orbita_x.append(x_pos)
                orbita_y.append(y_pos)
                orbita_z.append(z_pos)
                actualizar_indicador(lbl_estado_orbita, "Órbita: OK", COLOR_OK)

                linea_orbita.set_data_3d(orbita_x, orbita_y, orbita_z)
                punto_satelite.set_data_3d([x_pos], [y_pos], [z_pos])

                # En la interfaz principal, el modelo 3D permanece siempre centrado en el satélite
                elev_seg, azim_seg = calcular_angulos_camara_satelite()
                ax_orbita.view_init(elev=elev_seg, azim=azim_seg)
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

    if sesion_ui_activa:
        window.after(100, procesar_cola_serie)

# ============================================================================
# CONTROLES DE SUBSISTEMAS, RADAR, REFRIGERACIÓN Y CIERRE DE SESIÓN
# ============================================================================
def limpiar_estado_telemetria_local():
    """Restablece todas las listas, buffers y banderas locales a estado inicial."""
    global tiempo_inicio, sistema_pausado, th_pausado, radar_pausado, orbita_pausada, alarma_activa
    global indice_cola, total_en_cola, contador_medias_altas_tierra
    global modo_track_activo, angulo_guia_manual, ventilador_encendido

    temperaturas.clear()
    humedad.clear()
    medias_temp.clear()
    eje_x.clear()
    eje_x_med.clear()
    angulos_radar.clear()
    distancias_radar.clear()
    orbita_x.clear()
    orbita_y.clear()
    orbita_z.clear()
    buffer_descarga_bb.clear()

    indice_cola = 0
    total_en_cola = 0
    contador_medias_altas_tierra = 0
    tiempo_inicio = None
    sistema_pausado = False
    th_pausado = False
    radar_pausado = False
    orbita_pausada = False
    alarma_activa = False
    modo_track_activo = False
    angulo_guia_manual = None
    ventilador_encendido = False

    while not cola_recepcion_serie.empty():
        try:
            cola_recepcion_serie.get_nowait()
        except Exception:
            break

def actualizar_botones_subsistemas():
    """Actualiza el texto y color de los botones alternables Parar/Reanudar."""
    if th_pausado:
        BButtonTH.config(text="Reanudar T/H", bg=COLOR_OK)
    else:
        BButtonTH.config(text="Parar T/H", bg=COLOR_FALLO)

    if radar_pausado:
        BButtonRadar.config(text="Reanudar Radar", bg=COLOR_OK)
    else:
        BButtonRadar.config(text="Parar Radar", bg=COLOR_FALLO)

def actualizar_boton_ventilador():
    """Actualiza el botón unificado Encender/Apagar Ventilador."""
    if ventilador_encendido:
        btn_ventilador.config(text="Apagar Vent.", bg=COLOR_FALLO)
    else:
        btn_ventilador.config(text="Encender Vent.", bg=COLOR_OK)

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
    global tiempo_inicio
    limpiar_estado_telemetria_local()
    tiempo_inicio = time.time()

    actualizar_botones_subsistemas()
    actualizar_boton_ventilador()
    btn_track.config(bg="#0284C7", text="Track")

    linea_temp.set_data([], [])
    linea_hum.set_data([], [])
    linea_med.set_data([], [])
    puntos_radar.set_data([], [])
    linea_barrido.set_data([], [])
    linea_guia_radar.set_data([], [])
    linea_orbita.set_data_3d([], [], [])
    punto_satelite.set_data_3d([], [], [])
    ax_orbita.view_init(elev=25, azim=45)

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
    """Botón alternable Parar / Reanudar T/H."""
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
    """Botón alternable Parar / Reanudar Radar."""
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

def ToggleVentiladorClick():
    """Botón unificado alternable Encender Vent. / Apagar Vent."""
    global ventilador_encendido
    if not ventilador_encendido:
        if enviar_con_checksum("11:1"):
            ventilador_encendido = True
            actualizar_boton_ventilador()
            actualizar_indicador(lbl_estado_fan, "Vent: ON (MAN)", COLOR_OK)
            registrar_evento("Comando", "Ventilador encendido manualmente (11:1)")
            tituloLabel.config(text="Ventilador encendido manualmente (11:1)", fg="white")
    else:
        if enviar_con_checksum("11:0"):
            ventilador_encendido = False
            actualizar_boton_ventilador()
            actualizar_indicador(lbl_estado_fan, "Vent: OFF (MAN)", COLOR_NEUTRO)
            registrar_evento("Comando", "Ventilador apagado manualmente (11:0)")
            tituloLabel.config(text="Ventilador apagado manualmente (11:0)", fg="white")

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

def cerrar_sesion_usuario():
    """Devuelve el satélite al estado inicial (3:2 / reposo), limpia la telemetría y regresa al inicio de sesión."""
    global sesion_ui_activa
    usr = obtener_usuario_actual()

    if mySerial and mySerial.is_open:
        enviar_con_checksum("3:2")
        enviar_con_checksum("2:AUTO")
        enviar_con_checksum("11:0")

    registrar_evento("Sesión", f"Cierre de sesión por '{usr}' (satélite devuelto a estado inicial)", usuario_forzado=usr)

    for tipo, info in list(ventanas_ampliadas.items()):
        try:
            if info["win"].winfo_exists():
                info["win"].destroy()
        except Exception:
            pass
    ventanas_ampliadas.clear()

    limpiar_estado_telemetria_local()
    SESION_ACTUAL["usuario"] = None
    SESION_ACTUAL["es_admin"] = False
    SESION_ACTUAL["es_superadmin"] = False

    sesion_ui_activa = False
    window.quit()
    window.destroy()

def salir_aplicacion_completa():
    """Cierra completamente el programa al pulsar la 'X' de la ventana."""
    global hilo_serie_activo, sesion_ui_activa, cerrar_app_definitivo
    cerrar_app_definitivo = True
    sesion_ui_activa = False
    hilo_serie_activo = False
    usr = obtener_usuario_actual()

    try:
        if mySerial and mySerial.is_open:
            enviar_con_checksum("3:2")
            time.sleep(0.05)
            mySerial.close()
    except Exception as e:
        print(f"Error al cerrar el puerto serie: {e}")

    if usr != "Desconocido":
        registrar_evento("Sesión", f"Cierre total de la aplicación por '{usr}'", usuario_forzado=usr)
    window.quit()
    window.destroy()

# ============================================================================
# AMPLIACIÓN DE GRÁFICOS EN VENTANA SECUNDARIA (NO registra eventos)
# ============================================================================
def abrir_grafico_ampliado(tipo):
    if tipo in ventanas_ampliadas and ventanas_ampliadas[tipo]["win"].winfo_exists():
        ventanas_ampliadas[tipo]["win"].lift()
        return

    win_amp = Toplevel(window)
    win_amp.configure(bg=COLOR_FONDO)
    win_amp.geometry("960x640")

    titulos = {
        "TH": "Vista Ampliada - Evolución Temperatura, Humedad y Media",
        "RADAR": "Vista Ampliada - Radar Ultrasonidos (Clic para apuntar servo)",
        "ORBITA": "Vista Ampliada 3D - Órbita Ecuatorial (Arrastra con clic para rotar)"
    }
    win_amp.title(titulos.get(tipo, "Gráfico Ampliado"))

    frame_top_amp = Frame(win_amp, bg=COLOR_FONDO)
    frame_top_amp.pack(fill=X, padx=10, pady=(8, 0))
    Label(frame_top_amp, text=titulos.get(tipo, ""), font=("Arial", 10, "bold"), bg=COLOR_FONDO, fg="white").pack(side=LEFT)

    fig_amp = Figure(figsize=(9.2, 5.1), dpi=100, facecolor=COLOR_FONDO)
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
        ax_amp.set_title("Radar Ultrasonidos (Clic en el semicírculo para apuntar)", fontsize=12, color='white')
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
                    ordenar_posicion_servo(grados, origen="Clic Radar Ampliado")

        fig_amp.canvas.mpl_connect('button_press_event', on_click_radar_amp)
        info_amp.update({"ax": ax_amp, "puntos": pts, "barrido": bar, "guia": guia,
                         "lbl_min": lbl_min, "lbl_ult": lbl_ult})

    elif tipo == "ORBITA":
        ax_amp = fig_amp.add_subplot(111, projection='3d', facecolor=COLOR_GRAFICA_INTERIOR)
        ax_amp.plot_surface(
            ESFERA_X, ESFERA_Y, ESFERA_Z,
            facecolors=ESFERA_COLORES,
            rstride=1, cstride=1,
            linewidth=0, antialiased=False, shade=False, zorder=1
        )
        l_orb, = ax_amp.plot(orbita_x, orbita_y, orbita_z, color='#38BDF8', linestyle='--', linewidth=1.6, label='Trayectoria', zorder=2)
        p_sat, = ax_amp.plot([], [], [], 'ro', markersize=8, label='Satélite', zorder=3)

        lim = 7.5e6
        ax_amp.set_xlim(-lim, lim)
        ax_amp.set_ylim(-lim, lim)
        ax_amp.set_zlim(-lim, lim)
        ax_amp.set_box_aspect([1, 1, 1])
        ax_amp.set_xlabel("X (m)", color='white', fontsize=8)
        ax_amp.set_ylabel("Y (m)", color='white', fontsize=8)
        ax_amp.set_zlabel("Z (m)", color='white', fontsize=8)
        ax_amp.tick_params(colors='white', labelsize=7)
        ax_amp.xaxis.pane.fill = False
        ax_amp.yaxis.pane.fill = False
        ax_amp.zaxis.pane.fill = False
        ax_amp.legend(loc='upper left', fontsize=9, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')

        elev_init, azim_init = calcular_angulos_camara_satelite()
        ax_amp.view_init(elev=elev_init, azim=azim_init)

        def centrar_vista_3d():
            el, az = calcular_angulos_camara_satelite()
            ax_amp.view_init(elev=el, azim=az)
            canvas_amp.draw_idle()

        Button(frame_top_amp, text="Centrar Vista", bg="#0284C7", fg="white", font=("Arial", 9, "bold"),
               padx=10, pady=2, command=centrar_vista_3d).pack(side=RIGHT)

        info_amp.update({"ax": ax_amp, "l_orb": l_orb, "p_sat": p_sat})

    fig_amp.tight_layout(pad=1.5)
    canvas_amp = FigureCanvasTkAgg(fig_amp, master=win_amp)
    canvas_amp.get_tk_widget().pack(fill=BOTH, expand=True, padx=10, pady=(6, 5))
    info_amp["canvas"] = canvas_amp

    # Solo en el gráfico ampliado se permite rotar arrastrando con el clic
    if tipo == "ORBITA":
        ax_amp.mouse_init()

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
# PANTALLA DE INICIO DE SESIÓN, REGISTRO Y ADMINISTRADOR
# ============================================================================
def ejecutar_pantalla_acceso():
    acceso_exitoso = {"ok": False}

    login_win = Tk()
    login_win.title("Control Satelital - Autenticación de Operadores")
    login_win.geometry("580x450")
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
                SESION_ACTUAL["usuario"] = "Admin"
                SESION_ACTUAL["es_admin"] = True
                SESION_ACTUAL["es_superadmin"] = True
                registrar_evento("Sesión", "Inicio de sesión en panel de control (Admin)", usuario_forzado="Admin")
                acceso_exitoso["ok"] = True
                login_win.destroy()
            elif u in usuarios and usuarios[u]["password"] == p:
                es_adm_designado = bool(usuarios[u].get("is_admin", False))
                SESION_ACTUAL["usuario"] = u
                SESION_ACTUAL["es_admin"] = es_adm_designado
                SESION_ACTUAL["es_superadmin"] = False
                rol_txt = " (Administrador)" if es_adm_designado else ""
                registrar_evento("Sesión", f"Inicio de sesión del operador '{u}'{rol_txt}", usuario_forzado=u)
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

        usuarios[u] = {"password": p, "dni": d, "is_admin": False}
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
    # PESTAÑA 3: VISTA DE ADMINISTRADOR (Admin + Administradores Designados)
    # ------------------------------------------------------------------------
    tab_admin = Frame(notebook, bg="#1E293B")
    notebook.add(tab_admin, text="Vista de Administrador")

    frame_admin_contenedor = Frame(tab_admin, bg="#1E293B")
    frame_admin_contenedor.pack(fill=BOTH, expand=True, padx=18, pady=12)

    def mostrar_login_admin():
        for w in frame_admin_contenedor.winfo_children():
            w.destroy()

        Label(frame_admin_contenedor, text="Acceso Restringido - Panel de Administración", font=("Arial", 11, "bold"),
              bg="#1E293B", fg="#FBBF24").pack(pady=(15, 12))

        Label(frame_admin_contenedor, text="Usuario Administrador:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w", padx=25)
        adm_u = Entry(frame_admin_contenedor, font=("Arial", 10))
        adm_u.pack(fill=X, padx=25, pady=(2, 8))

        Label(frame_admin_contenedor, text="Contraseña Administrador:", font=("Arial", 9, "bold"), bg="#1E293B", fg="#CBD5E1").pack(anchor="w", padx=25)
        adm_p = Entry(frame_admin_contenedor, font=("Arial", 10), show="*")
        adm_p.pack(fill=X, padx=25, pady=(2, 14))

        def validar_admin():
            u_in = adm_u.get().strip()
            p_in = adm_p.get().strip()
            usrs = cargar_usuarios()

            if u_in == "Admin" and p_in == "Grupo_4":
                registrar_evento_admin("Acceso concedido al panel de administración", actor="Admin")
                mostrar_panel_gestion_admin(actor_admin="Admin", es_superadmin=True)
            elif u_in in usrs and usrs[u_in]["password"] == p_in and usrs[u_in].get("is_admin", False):
                registrar_evento_admin("Acceso concedido al panel de administración", actor=u_in)
                mostrar_panel_gestion_admin(actor_admin=u_in, es_superadmin=False)
            else:
                messagebox.showerror("Acceso denegado", "El usuario no tiene permisos de administrador o contraseña incorrecta.", parent=login_win)

        Button(frame_admin_contenedor, text="Acceder como Administrador", bg="#D97706", fg="white",
               font=("Arial", 10, "bold"), pady=6, command=validar_admin).pack(fill=X, padx=25)

    def mostrar_panel_gestion_admin(actor_admin, es_superadmin):
        for w in frame_admin_contenedor.winfo_children():
            w.destroy()

        titulo_rol = "Super-Administrador (Admin)" if es_superadmin else f"Administrador Delegado ({actor_admin})"
        Label(frame_admin_contenedor, text=f"Gestión de Usuarios - {titulo_rol}", font=("Arial", 10, "bold"),
              bg="#1E293B", fg="#FBBF24").pack(pady=(0, 6))

        lista_usuarios = Listbox(frame_admin_contenedor, height=7, font=("Courier", 9), bg="#0F172A", fg="white", selectbackground="#2563EB")
        lista_usuarios.pack(fill=X, pady=(0, 8))

        def refrescar_lista_admin():
            lista_usuarios.delete(0, tk.END)
            usrs = cargar_usuarios()
            for nombre, datos in usrs.items():
                etiqueta_rol = "[ADMIN]" if datos.get("is_admin", False) else "[USER] "
                lista_usuarios.insert(tk.END, f"{etiqueta_rol} {nombre} | DNI: {datos['dni']} | Pass: {datos['password']}")

        refrescar_lista_admin()

        frame_edicion = Frame(frame_admin_contenedor, bg="#1E293B")
        frame_edicion.pack(fill=X, pady=4)

        Label(frame_edicion, text="Usuario:", font=("Arial", 8), bg="#1E293B", fg="white").grid(row=0, column=0, padx=2)
        ed_usr = Entry(frame_edicion, width=13, font=("Arial", 8))
        ed_usr.grid(row=0, column=1, padx=2)

        Label(frame_edicion, text="Pass:", font=("Arial", 8), bg="#1E293B", fg="white").grid(row=0, column=2, padx=2)
        ed_pwd = Entry(frame_edicion, width=12, font=("Arial", 8))
        ed_pwd.grid(row=0, column=3, padx=2)

        Label(frame_edicion, text="DNI:", font=("Arial", 8), bg="#1E293B", fg="white").grid(row=0, column=4, padx=2)
        ed_dni = Entry(frame_edicion, width=12, font=("Arial", 8))
        ed_dni.grid(row=0, column=5, padx=2)

        def extraer_nombre_seleccionado():
            sel = lista_usuarios.curselection()
            if not sel:
                return None
            linea = lista_usuarios.get(sel[0])
            parte_izq = linea.split("|")[0].strip()
            return parte_izq.split("]", 1)[1].strip()

        def al_seleccionar_usuario(evt):
            nombre_sel = extraer_nombre_seleccionado()
            if not nombre_sel:
                return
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
            nombre_orig = extraer_nombre_seleccionado()
            if not nombre_orig:
                messagebox.showwarning("Selección", "Selecciona un usuario de la lista.", parent=login_win)
                return

            usrs = cargar_usuarios()
            if nombre_orig not in usrs:
                return

            if not es_superadmin and usrs[nombre_orig].get("is_admin", False):
                messagebox.showerror("Permiso denegado", "Solo el usuario Admin puede modificar cuentas con privilegios de administrador.", parent=login_win)
                return

            nuevo_nombre = ed_usr.get().strip()
            nueva_pwd = ed_pwd.get().strip()
            nuevo_dni = ed_dni.get().strip().upper()
            if not nuevo_nombre or not nueva_pwd or not nuevo_dni:
                return
            if nuevo_nombre.lower() == "admin":
                messagebox.showerror("No permitido", "El nombre 'Admin' está reservado.", parent=login_win)
                return

            era_admin = usrs[nombre_orig].get("is_admin", False)
            del usrs[nombre_orig]
            usrs[nuevo_nombre] = {"password": nueva_pwd, "dni": nuevo_dni, "is_admin": era_admin}
            guardar_usuarios(usrs)
            registrar_evento_admin(f"Usuario editado [{nombre_orig} -> {nuevo_nombre}]", actor=actor_admin)
            refrescar_lista_admin()

        def eliminar_usuario_admin():
            nombre_orig = extraer_nombre_seleccionado()
            if not nombre_orig:
                messagebox.showwarning("Selección", "Selecciona un usuario para eliminar.", parent=login_win)
                return

            usrs = cargar_usuarios()
            if nombre_orig not in usrs:
                return

            if not es_superadmin and usrs[nombre_orig].get("is_admin", False):
                messagebox.showerror("Permiso denegado", "Solo el usuario Admin puede eliminar a otro administrador.", parent=login_win)
                return

            del usrs[nombre_orig]
            guardar_usuarios(usrs)
            registrar_evento_admin(f"Usuario eliminado [{nombre_orig}]", actor=actor_admin)
            refrescar_lista_admin()

        def otorgar_admin():
            nombre_orig = extraer_nombre_seleccionado()
            if not nombre_orig:
                messagebox.showwarning("Selección", "Selecciona un usuario de la lista.", parent=login_win)
                return
            usrs = cargar_usuarios()
            if nombre_orig in usrs and not usrs[nombre_orig].get("is_admin", False):
                usrs[nombre_orig]["is_admin"] = True
                guardar_usuarios(usrs)
                registrar_evento_admin(f"Permisos de administrador otorgados a [{nombre_orig}]", actor=actor_admin)
                refrescar_lista_admin()

        def revocar_admin():
            if not es_superadmin:
                messagebox.showerror("Permiso denegado", "Solo el usuario Admin puede revocar permisos de administrador.", parent=login_win)
                return
            nombre_orig = extraer_nombre_seleccionado()
            if not nombre_orig:
                messagebox.showwarning("Selección", "Selecciona un administrador de la lista.", parent=login_win)
                return
            usrs = cargar_usuarios()
            if nombre_orig in usrs and usrs[nombre_orig].get("is_admin", False):
                usrs[nombre_orig]["is_admin"] = False
                guardar_usuarios(usrs)
                registrar_evento_admin(f"Permisos de administrador revocados a [{nombre_orig}]", actor="Admin")
                refrescar_lista_admin()

        Button(frame_btns_adm, text="Guardar Cambios", bg="#2563EB", fg="white", font=("Arial", 8, "bold"),
               command=editar_usuario_admin).pack(side=LEFT, expand=True, fill=X, padx=2)
        Button(frame_btns_adm, text="Hacer Admin", bg="#16A34A", fg="white", font=("Arial", 8, "bold"),
               command=otorgar_admin).pack(side=LEFT, expand=True, fill=X, padx=2)
        if es_superadmin:
            Button(frame_btns_adm, text="Revocar Admin", bg="#D97706", fg="white", font=("Arial", 8, "bold"),
                   command=revocar_admin).pack(side=LEFT, expand=True, fill=X, padx=2)
        Button(frame_btns_adm, text="Eliminar", bg="#DC2626", fg="white", font=("Arial", 8, "bold"),
               command=eliminar_usuario_admin).pack(side=LEFT, expand=True, fill=X, padx=2)
        Button(frame_btns_adm, text="Salir Admin", bg="#475569", fg="white", font=("Arial", 8, "bold"),
               command=mostrar_login_admin).pack(side=LEFT, expand=True, fill=X, padx=2)

    mostrar_login_admin()
    login_win.mainloop()
    return acceso_exitoso["ok"]

# ============================================================================
# BUCLE DE SESIÓN: PERMITE CERRAR SESIÓN Y VOLVER AL LOGIN SIN CERRAR EL PROGRAMA
# ============================================================================
threading.Thread(target=hilo_lector_serie, daemon=True).start()

while not cerrar_app_definitivo:
    if not ejecutar_pantalla_acceso():
        hilo_serie_activo = False
        if mySerial and mySerial.is_open:
            mySerial.close()
        break

    usuario_logado = obtener_usuario_actual()
    etiqueta_rol_header = " [ADMIN]" if usuario_actual_tiene_permisos_admin() else ""

    if mySerial is None or not mySerial.is_open:
        registrar_evento("Alarma", f"Error: El puerto serie no está abierto ({device})")

    # Construir ventana principal de telemetría para la sesión activa
    window = Tk()
    window.title(f"Control y Monitorización Arduino - Operador: {usuario_logado}{etiqueta_rol_header}")
    window.geometry("1520x670")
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

    tituloLabel = Label(frame_superior, text=f"[{usuario_logado}{etiqueta_rol_header}] Pulsa Iniciar para empezar",
                        font=("Courier", 11, "bold"), bg=COLOR_FONDO, fg="white", anchor="w")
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
    AButton = Button(window, text="Iniciar", bg="#0AAE28", fg="white", font=("Arial", 10, "bold"), command=AClick)
    AButton.grid(row=1, column=0, padx=10, pady=2, sticky=N + S + E + W)

    frame_parar = Frame(window, bg=COLOR_FONDO)
    frame_parar.grid(row=2, column=0, padx=10, pady=2, sticky="nsew")
    frame_parar.columnconfigure(0, weight=1, uniform="parar_half")
    frame_parar.columnconfigure(1, weight=1, uniform="parar_half")
    frame_parar.rowconfigure(0, weight=1)

    BButtonTH = Button(frame_parar, text="Parar T/H", bg=COLOR_FALLO, fg="white", font=("Arial", 9, "bold"), command=ToggleTHClick)
    BButtonTH.grid(row=0, column=0, padx=(0, 2), sticky="nsew")

    BButtonRadar = Button(frame_parar, text="Parar Radar", bg=COLOR_FALLO, fg="white", font=("Arial", 9, "bold"), command=ToggleRadarClick)
    BButtonRadar.grid(row=0, column=1, padx=(2, 0), sticky="nsew")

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
    Button(frame_pdist, text="Off", bg="#B91C1C", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_distancia(0)).pack(side=LEFT, padx=1)
    Button(frame_pdist, text="On", bg="#15803D", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_distancia(1)).pack(side=LEFT, padx=1)

    frame_porb = Frame(window, bg=COLOR_FONDO)
    frame_porb.grid(row=6, column=0, padx=10, pady=1, sticky=N + S + E + W)
    Label(frame_porb, text="Periodo Órb (ms):", width=16, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
    entrada_periodo_orbita = Entry(frame_porb, width=6, font=('Arial', 9), justify='center')
    entrada_periodo_orbita.insert(0, "1000")
    entrada_periodo_orbita.pack(side=LEFT, padx=3)
    Button(frame_porb, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_periodo_orbita).pack(side=LEFT, padx=(0, 2))
    Button(frame_porb, text="Off", bg="#B91C1C", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_orbita(0)).pack(side=LEFT, padx=1)
    Button(frame_porb, text="On", bg="#15803D", fg="white", font=('Arial', 7, 'bold'), command=lambda: toggle_orbita(1)).pack(side=LEFT, padx=1)

    frame_ang = Frame(window, bg=COLOR_FONDO)
    frame_ang.grid(row=7, column=0, padx=10, pady=1, sticky=N + S + E + W)
    Label(frame_ang, text="Áng (0-180°):", width=11, anchor="w", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
    entrada_angulo = Entry(frame_ang, width=4, font=('Arial', 9), justify='center')
    entrada_angulo.insert(0, "90")
    entrada_angulo.pack(side=LEFT, padx=2)
    Button(frame_ang, text="Fijar", bg="#2563EB", fg="white", font=('Arial', 8, 'bold'), command=fijar_angulo_servo).pack(side=LEFT, padx=1)
    Button(frame_ang, text="Barrido", bg="#7C3AED", fg="white", font=('Arial', 8, 'bold'), command=activar_barrido_servo).pack(side=LEFT, padx=1)
    btn_track = Button(frame_ang, text="Track", bg="#0284C7", fg="white", font=('Arial', 8, 'bold'), command=activar_track_servo)
    btn_track.pack(side=LEFT, padx=1)
    Button(frame_ang, text="Ampliar", bg="#0D9488", fg="white", font=('Arial', 8, 'bold'), command=lambda: abrir_grafico_ampliado("RADAR")).pack(side=LEFT, padx=(2, 0))

    MediaSat = Button(window, text='Media Satélite (10:1)', bg="#FBAE14", fg='white', font=('Arial', 9, 'bold'), command=MediaSateliteClick)
    MediaSat.grid(row=8, column=0, padx=10, pady=2, sticky=N + S + E + W)

    MediaTie = Button(window, text='Media Tierra (10:0)', bg="#19E4DE", fg='white', font=('Arial', 9, 'bold'), command=MediaTierraClick)
    MediaTie.grid(row=9, column=0, padx=10, pady=2, sticky=N + S + E + W)

    frame_max = Frame(window, bg=COLOR_FONDO)
    frame_max.grid(row=10, column=0, padx=10, pady=2, sticky=N + S + E + W)
    Label(frame_max, text="T.Máx (°C):", font=('Arial', 8, 'bold'), bg=COLOR_FONDO, fg="white").pack(side=LEFT)
    entrada_max_temp = Entry(frame_max, width=5, font=('Arial', 9), justify='center')
    entrada_max_temp.insert(0, "30.0")
    entrada_max_temp.pack(side=LEFT, padx=3)
    Button(frame_max, text="Fijar", bg="#F59E0B", fg="white", font=('Arial', 8, 'bold'), command=enviar_max_temp).pack(side=LEFT, padx=(0, 5))
    btn_ventilador = Button(frame_max, text="Encender Vent.", bg=COLOR_OK, fg="white", font=('Arial', 8, 'bold'), command=ToggleVentiladorClick)
    btn_ventilador.pack(side=LEFT, expand=True, fill=X)

    frame_obs = Frame(window, bg=COLOR_FONDO)
    frame_obs.grid(row=11, column=0, padx=10, pady=2, sticky=N + S + E + W)
    entrada_observacion = Entry(frame_obs, font=('Arial', 9))
    entrada_observacion.pack(side=LEFT, fill=X, expand=True, padx=(0, 4))
    Button(frame_obs, text="Anotar Obs.", bg="#4B5563", fg="white", font=('Arial', 8, 'bold'), command=guardar_observacion).pack(side=LEFT)

    # Fila 12: Eventos (Log) + Abrir Excel directamente + Simular Error CS
    frame_logs = Frame(window, bg=COLOR_FONDO)
    frame_logs.grid(row=12, column=0, padx=10, pady=2, sticky=N + S + E + W)
    Button(frame_logs, text="Eventos (Log)", bg="#1F2937", fg="white", font=('Arial', 8, 'bold'), command=abrir_ventana_eventos).pack(side=LEFT, fill=X, expand=True, padx=(0, 2))
    Button(frame_logs, text="Abrir Excel", bg="#15803D", fg="white", font=('Arial', 8, 'bold'), command=lambda: abrir_archivo_excel_externo(window)).pack(side=LEFT, padx=2)
    Button(frame_logs, text="Error CS", bg="#B45309", fg="white", font=('Arial', 8, 'bold'), command=simular_error_cs).pack(side=LEFT, padx=(2, 0))

    # Fila 13: Botón Cerrar Sesión (reinicia satélite y vuelve al sistema de inicio de sesión)
    CerrarSesionButton = Button(window, text="Cerrar Sesión", bg="#DC2626", fg="white", font=("Arial", 9, "bold"), command=cerrar_sesion_usuario)
    CerrarSesionButton.grid(row=13, column=0, padx=10, pady=(2, 6), sticky=E + W)

    # --- COLUMNA 1: FIGURA CON LAS 3 GRÁFICAS (T/H, RADAR 2D, ÓRBITA 3D BLOQUEADA EN SATÉLITE) ---
    fig = Figure(figsize=(12.2, 4.5), dpi=90, facecolor=COLOR_FONDO)
    ax = fig.add_subplot(131, facecolor=COLOR_GRAFICA_INTERIOR)
    ax_radar = fig.add_subplot(132, projection='polar', facecolor=COLOR_GRAFICA_INTERIOR)
    ax_orbita = fig.add_subplot(133, projection='3d', facecolor=COLOR_GRAFICA_INTERIOR)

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

    lbl_th_max = ax.text(0, 0, "", fontsize=7, color='white', fontweight='bold', ha='center',
                         bbox=dict(boxstyle='round,pad=0.18', facecolor='#DC2626', alpha=0.75, edgecolor='none'), visible=False)
    lbl_th_min = ax.text(0, 0, "", fontsize=7, color='white', fontweight='bold', ha='center',
                         bbox=dict(boxstyle='round,pad=0.18', facecolor='#16A34A', alpha=0.75, edgecolor='none'), visible=False)
    lbl_th_ult = ax.text(0, 0, "", fontsize=7, color='black', fontweight='bold', ha='center',
                         bbox=dict(boxstyle='round,pad=0.18', facecolor='#FACC15', alpha=0.80, edgecolor='none'), visible=False)

    ax_radar.set_thetamin(0)
    ax_radar.set_thetamax(180)
    ax_radar.set_title("Radar (Clic: fijar ángulo)", fontsize=9, color='white')
    ax_radar.tick_params(colors='white')
    ax_radar.spines['polar'].set_color('#475569')
    ax_radar.grid(True, color='#334155', linestyle='--', alpha=0.7)
    puntos_radar, = ax_radar.plot([], [], 'ro', markersize=6, label='Objeto')
    linea_barrido, = ax_radar.plot([], [], '#4ADE80', linewidth=1.5)
    linea_guia_radar, = ax_radar.plot([], [], '#FACC15', linestyle='--', linewidth=1.6)

    lbl_rad_min = ax_radar.text(0, 0, "", fontsize=7, color='white', fontweight='bold', ha='center',
                                bbox=dict(boxstyle='round,pad=0.18', facecolor='#DC2626', alpha=0.75, edgecolor='none'), visible=False)
    lbl_rad_ult = ax_radar.text(0, 0, "", fontsize=7, color='black', fontweight='bold', ha='center',
                                bbox=dict(boxstyle='round,pad=0.18', facecolor='#FACC15', alpha=0.80, edgecolor='none'), visible=False)

    ax_orbita.plot_surface(
        ESFERA_X, ESFERA_Y, ESFERA_Z,
        facecolors=ESFERA_COLORES,
        rstride=1, cstride=1,
        linewidth=0, antialiased=False, shade=False, zorder=1
    )
    linea_orbita, = ax_orbita.plot([], [], [], color='#38BDF8', linestyle='--', linewidth=1.4, label='Trayectoria', zorder=2)
    punto_satelite, = ax_orbita.plot([], [], [], 'ro', markersize=7, label='Satélite', zorder=3)

    lim_orb = 7.5e6
    ax_orbita.set_xlim(-lim_orb, lim_orb)
    ax_orbita.set_ylim(-lim_orb, lim_orb)
    ax_orbita.set_zlim(-lim_orb, lim_orb)
    ax_orbita.set_box_aspect([1, 1, 1])
    ax_orbita.set_title("Órbita 3D (Clic ampliar)", fontsize=9, color='white')
    ax_orbita.set_xlabel("X (m)", color='white', fontsize=7)
    ax_orbita.set_ylabel("Y (m)", color='white', fontsize=7)
    ax_orbita.set_zlabel("Z (m)", color='white', fontsize=7)
    ax_orbita.tick_params(colors='white', labelsize=6)
    ax_orbita.xaxis.pane.fill = False
    ax_orbita.yaxis.pane.fill = False
    ax_orbita.zaxis.pane.fill = False
    ax_orbita.legend(loc='upper right', fontsize=7, facecolor=COLOR_FONDO, edgecolor='#475569', labelcolor='white')
    ax_orbita.view_init(elev=25, azim=45)

    # Deshabilitar rotación manual con el ratón en la vista principal (siempre centrada en el satélite)
    ax_orbita.disable_mouse_rotation()

    def al_hacer_clic_en_figura(event):
        if event.inaxes == ax:
            abrir_grafico_ampliado("TH")
        elif event.inaxes == ax_orbita:
            abrir_grafico_ampliado("ORBITA")
        elif event.inaxes == ax_radar and event.xdata is not None:
            grados = round(math.degrees(event.xdata))
            if 0 <= grados <= 180:
                entrada_angulo.delete(0, tk.END)
                entrada_angulo.insert(0, str(grados))
                ordenar_posicion_servo(grados, origen="Clic Radar")

    fig.canvas.mpl_connect('button_press_event', al_hacer_clic_en_figura)
    fig.tight_layout(pad=2.0)

    canvas = FigureCanvasTkAgg(fig, master=window)
    canvas_widget = canvas.get_tk_widget()
    canvas_widget.configure(bg=COLOR_FONDO, highlightthickness=0)
    canvas_widget.grid(row=1, column=1, rowspan=14, padx=10, pady=10, sticky=N + S + E + W)

    window.protocol("WM_DELETE_WINDOW", salir_aplicacion_completa)
    sesion_ui_activa = True
    window.after(100, procesar_cola_serie)
    window.mainloop()