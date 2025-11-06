import numpy as np
import time
import json
import os
import cv2
import socket
import threading
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk, ImageSequence
import itertools
from PyQt5.QtWidgets import QApplication, QLabel
from PyQt5.QtGui import QMovie
from PyQt5.QtCore import Qt, QTimer
import sys

bola_detectada = False
tiempo_ultimo_mensaje_procesado = 0
tiempo_ultimo_mensaje_recibido = 0
tiempos_ultimo_tiro_guardado = {}
puntuaciones_data = {}
jugadores_activos = []
turno_actual = 0
tiros_jugador = 0
bolos_iniciales = 10
estado = 'esperando_bola'
tiempo_inicio = None
espera = False
bolos_anteriores = bolos_iniciales
imagen_referencia = None
turno_jugador_actual = 0
esperando_bolos_en_pie = True
posiciones_bolos = []
stop_bolera_logic_thread_flag = False

IP_SERVIDOR = '0.0.0.0'
PUERTO_SERVIDOR = 12345

json_file_path = 'puntuaciones.json'
nombres_jugadores_file_path = 'nombres_jugadores.json'
last_modification_time = 0
jugadores_list_num = ['jugador1', 'jugador2', 'jugador3', 'jugador4', 'jugador5', 'jugador6']
num_jugadores_config = 0
stop_ui_check_thread = False

file_lock = threading.Lock()

puntuaciones_historial = []
MAX_HISTORIAL_SIZE = 10

def add_to_history(data):
    global puntuaciones_historial
    puntuaciones_historial.append(json.loads(json.dumps(data)))
    if len(puntuaciones_historial) > MAX_HISTORIAL_SIZE:
        puntuaciones_historial.pop(0)

def cargar_puntuaciones(ruta='puntuaciones.json', reiniciar=False):
    global jugadores_list_num
    max_players_for_json = len(jugadores_list_num)

    if reiniciar:
        if os.path.exists(ruta):
            try:
                os.remove(ruta)
            except OSError as e:
                time.sleep(0.1)
                try:
                    os.remove(ruta)
                except OSError as e:
                    pass
    if not os.path.exists(ruta):
        data = {f"jugador{i}": {"turnos": [{"tiro1": "", "tiro2": "", "tiro3": ""} for _ in range(10)]} for i in range(1, max_players_for_json + 1)}
        with open(ruta, 'w') as archivo:
            json.dump(data, archivo, indent=4)
        return data
    else:
        with open(ruta, 'r') as archivo:
            return json.load(archivo)

def guardar_puntuaciones(datos, ruta='puntuaciones.json'):
    with file_lock:
        with open(ruta, 'w') as archivo:
            json.dump(datos, archivo, indent=4)
        add_to_history(datos)

def cargar_nombres_jugadores(ruta='nombres_jugadores.json', reiniciar=False, num_players=6):
    if reiniciar:
        if os.path.exists(ruta):
            try:
                os.remove(ruta)
            except OSError as e:
                time.sleep(0.1)
                try:
                    os.remove(ruta)
                except OSError as e:
                    pass
    if not os.path.exists(ruta):
        nombres = {f"jugador{i}": f"JUGADOR {i}" for i in range(1, num_players + 1)}
        with open(ruta, 'w') as archivo:
            json.dump(nombres, archivo, indent=4)
        return nombres
    else:
        with open(ruta, 'r') as archivo:
            return json.load(archivo)

def guardar_nombres_jugadores(nombres, ruta='nombres_jugadores.json'):
    with file_lock:
        with open(ruta, 'w') as archivo:
            json.dump(nombres, archivo, indent=4)

def actualizar_puntuacion(jugador_actual_key, current_turn_idx, scores_dict, bolos_caidos, current_shot_idx):
    global bolos_anteriores, tiempos_ultimo_tiro_guardado
    
    bolos_caidos = max(0, min(bolos_caidos, bolos_anteriores))
    
    turno = scores_dict[jugador_actual_key]["turnos"][current_turn_idx]
    continuar_turno = True

    if current_turn_idx == 9:  # Décimo turno (turno 10)
        if current_shot_idx == 0:  # Primer tiro del décimo turno
            turno["tiro1"] = 'X' if bolos_caidos == 10 else str(bolos_caidos)
            # Si es strike, reiniciar bolos para el segundo tiro
            # Si no es strike, restar los bolos caídos
            bolos_anteriores = bolos_iniciales if turno["tiro1"] == 'X' else (bolos_anteriores - bolos_caidos)
            continuar_turno = True  # Siempre hay un segundo tiro en el décimo turno
            
        elif current_shot_idx == 1:  # Segundo tiro del décimo turno
            tiro1_val = int(turno["tiro1"]) if turno["tiro1"].isdigit() else 0
            
            if turno["tiro1"] == 'X':  # Si el primer tiro fue strike
                # El segundo tiro es con todos los bolos de nuevo
                turno["tiro2"] = 'X' if bolos_caidos == 10 else str(bolos_caidos)
                # Si el segundo tiro también es strike, reiniciar bolos para el tercer tiro
                # Si no es strike, restar los bolos caídos para el tercer tiro
                if turno["tiro2"] == 'X':
                    bolos_anteriores = bolos_iniciales
                else:
                    bolos_anteriores = bolos_iniciales - bolos_caidos
                continuar_turno = True  # Siempre hay tercer tiro después de strike en el primero
                
            else:  # Si el primer tiro NO fue strike
                total_bolos_en_dos_tiros = tiro1_val + bolos_caidos
                turno["tiro2"] = '/' if total_bolos_en_dos_tiros == 10 else str(bolos_caidos)
                
                if turno["tiro2"] == '/':  # Si hizo spare
                    # Reiniciar bolos para el tercer tiro
                    bolos_anteriores = bolos_iniciales
                    continuar_turno = True  # Hay tercer tiro porque hubo spare
                else:  # No hubo spare
                    continuar_turno = False  # NO hay tercer tiro
            
        elif current_shot_idx == 2:  # Tercer tiro del décimo turno
            # Determinar cuántos bolos están disponibles para el tercer tiro
            # Si el segundo tiro fue strike (después de un strike en el primero), todos los bolos están de pie
            # Si el segundo tiro fue spare, todos los bolos están de pie
            # Si el segundo tiro no fue ni strike ni spare después de un strike, quedan bolos_anteriores
            
            if turno["tiro1"] == 'X' and turno["tiro2"] == 'X':
                # Dos strikes consecutivos: todos los bolos disponibles para el tercer tiro
                turno["tiro3"] = 'X' if bolos_caidos == 10 else str(bolos_caidos)
            elif turno["tiro1"] == 'X' and turno["tiro2"] != 'X':
                # Strike en el primero, pero no en el segundo
                # Los bolos disponibles son los que quedaron después del segundo tiro
                tiro2_val = int(turno["tiro2"]) if turno["tiro2"].isdigit() else 0
                bolos_disponibles_tiro3 = bolos_iniciales - tiro2_val
                # El tercer tiro puede derribar como máximo los bolos que quedaron
                turno["tiro3"] = '/' if (tiro2_val + bolos_caidos) == 10 else str(bolos_caidos)
            elif turno["tiro2"] == '/':
                # Spare en el segundo tiro: todos los bolos disponibles para el tercer tiro
                turno["tiro3"] = 'X' if bolos_caidos == 10 else str(bolos_caidos)
            else:
                # No debería llegar aquí, pero por seguridad
                turno["tiro3"] = str(bolos_caidos)
                
            continuar_turno = False  # El décimo turno termina después del tercer tiro
            
    else:  # Turnos 1-9
        if current_shot_idx == 0:
            turno["tiro1"] = 'X' if bolos_caidos == 10 else str(bolos_caidos)
            continuar_turno = False if bolos_caidos == 10 else True
            bolos_anteriores = bolos_iniciales if bolos_caidos == 10 else (bolos_anteriores - bolos_caidos)
        elif current_shot_idx == 1:
            tiro1_val = int(turno["tiro1"]) if turno["tiro1"].isdigit() else 0
            total_bolos_en_dos_tiros = tiro1_val + bolos_caidos
            turno["tiro2"] = '/' if total_bolos_en_dos_tiros == 10 else str(bolos_caidos)
            continuar_turno = False
            bolos_anteriores = bolos_iniciales

    guardar_puntuaciones(scores_dict)
    tiempos_ultimo_tiro_guardado[jugador_actual_key] = time.time()
    
    if not continuar_turno:
        bolos_anteriores = bolos_iniciales

    return continuar_turno

def cargar_numero_jugadores(archivo_jugadores='jugadores.txt'):
    if os.path.exists(archivo_jugadores):
        with open(archivo_jugadores, 'r') as archivo:
            primera_linea = archivo.readline().strip()
            if primera_linea.isdigit():
                return int(primera_linea)
            else:
                raise ValueError("El archivo no contiene un número válido.")
    else:
        with open(archivo_jugadores, 'w') as archivo:
            archivo.write("1\n")
        return 1

def desactivar_audio(captura):
    try:
        captura.set(cv2.CAP_PROP_AUDIO_STREAM, 0)
    except Exception as e:
        pass

def capturar_imagen_referencia(frame):
    global imagen_referencia
    imagen_referencia = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

def ajustar_resolucion(captura, ancho, alto):
    captura.set(cv2.CAP_PROP_FRAME_WIDTH, ancho)
    captura.set(cv2.CAP_PROP_FRAME_HEIGHT, alto)

def ajustar_fps(captura, fps):
    captura.set(cv2.CAP_PROP_FPS, fps)

def hacer_zoom(frame, nivel_zoom):
    alto, ancho, _ = frame.shape
    nuevo_ancho = int(ancho / nivel_zoom)
    nuevo_alto = int(alto / nivel_zoom)
    x1 = int((ancho - nuevo_ancho) / 2)
    y1 = int((alto - nuevo_alto) / 2)
    recorte = frame[y1:y1+nuevo_alto, x1:x1+nuevo_ancho]
    frame_zoom = cv2.resize(recorte, (ancho, alto))
    escala_x = ancho / nuevo_ancho
    escala_y = alto / nuevo_alto
    desplazamiento_x = x1
    desplazamiento_y = y1
    return frame_zoom, escala_x, escala_y, desplazamiento_x, desplazamiento_y

def detectar_bolos(frame, posiciones, radio=15, umbral_blanco=150, porcentaje_blanco=0.6):
    gray_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    bolos_en_pie = 0
    mask_base = np.zeros(gray_frame.shape, dtype="uint8")
    for (x, y) in posiciones:
        mask = cv2.circle(mask_base.copy(), (x, y), radio, 255, -1)
        region_actual = cv2.bitwise_and(gray_frame, gray_frame, mask=mask)
        _, binaria_region = cv2.threshold(region_actual, umbral_blanco, 255, cv2.THRESH_BINARY)
        total_pixeles = cv2.countNonZero(mask)
        blancos_pixeles = cv2.countNonZero(binaria_region)
        en_pie = blancos_pixeles >= total_pixeles * porcentaje_blanco
        bolos_en_pie += en_pie
        color = (0, 255, 0) if en_pie else (0, 0, 255)
        cv2.circle(frame, (x, y), radio, color, thickness=2)
    cv2.putText(frame, f'Bolos en pie: {bolos_en_pie}', (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
    return frame, bolos_en_pie

def reabrir_camara(cap_obj, camera_url, retraso_reintento=2):
    if cap_obj is not None:
        cap_obj.release()
    while True:
        if stop_bolera_logic_thread_flag:
            return None
        cap_obj = cv2.VideoCapture(camera_url)
        if cap_obj.isOpened():
            desactivar_audio(cap_obj)
            ajustar_resolucion(cap_obj, 640, 480)
            ajustar_fps(cap_obj, 5)
            for _ in range(5):
                cap_obj.read()
            return cap_obj
        else:
            time.sleep(retraso_reintento)

def verificar_bolos_en_pie(frame, posiciones, radio=15, umbral_blanco=150, porcentaje_blanco=0.6):
    _, bolos_en_pie = detectar_bolos(frame, posiciones, radio, umbral_blanco, porcentaje_blanco)
    return bolos_en_pie == 10

def reiniciar_juego_backend():
    global puntuaciones_data, turno_actual, tiros_jugador, turno_jugador_actual, estado, espera, bola_detectada, bolos_anteriores, esperando_bolos_en_pie, tiempos_ultimo_tiro_guardado, jugadores_activos, puntuaciones_historial, num_jugadores_config
    
    puntuaciones_historial = []
    with file_lock:
        puntuaciones_data = cargar_puntuaciones(reiniciar=True)
        add_to_history(puntuaciones_data)
        # No reiniciar nombres de jugadores aquí, se cargan y guardan por separado
        # nombres_jugadores = cargar_nombres_jugadores(reiniciar=True, num_players=len(jugadores_list_num))
        # guardar_nombres_jugadores(nombres_jugadores)

    jugadores_activos = jugadores_list_num[:num_jugadores_config]
    turno_actual = 0
    tiros_jugador = 0
    turno_jugador_actual = 0
    estado = 'esperando_bola'
    espera = False
    bola_detectada = False
    bolos_anteriores = bolos_iniciales
    esperando_bolos_en_pie = True
    tiempos_ultimo_tiro_guardado = {jugador: 0 for jugador in jugadores_activos}

cap_global = None
camera_window_name = "Deteccion de bolos - Zoom"

def bolera_logic_thread(camera_url, ip_servidor, puerto_servidor, ui_callback_strike=None, ui_callback_spare=None):
    global bola_detectada, tiempo_ultimo_mensaje_procesado, tiempo_ultimo_mensaje_recibido
    global puntuaciones_data, turno_actual, tiros_jugador, turno_jugador_actual, estado, espera, bolos_anteriores, esperando_bolos_en_pie, tiempos_ultimo_tiro_guardado, jugadores_activos, num_jugadores_config, posiciones_bolos, stop_bolera_logic_thread_flag
    global cap_global, camera_window_name

    try:
        with open('posiciones_bolos.json', 'r') as archivo:
            posiciones_bolos = json.load(archivo)
    except FileNotFoundError:
        print("Error: 'posiciones_bolos.json' no encontrado. Por favor, calibra la cámara.")
        stop_bolera_logic_thread_flag = True
        return

    try:
        num_jugadores_config = cargar_numero_jugadores()
    except (FileNotFoundError, ValueError) as e:
        num_jugadores_config = 1

    with file_lock:
        puntuaciones_data.clear()
        puntuaciones_data.update(cargar_puntuaciones())
    jugadores_activos = jugadores_list_num[:num_jugadores_config]
    
    def escuchar_mensajes():
        global bola_detectada, tiempo_ultimo_mensaje_procesado, tiempo_ultimo_mensaje_recibido
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((ip_servidor, puerto_servidor))
        except OSError as e:
            print(f"Error al enlazar el socket: {e}. Reintentando en 1 segundo...")
            time.sleep(1)
            try:
                sock.bind((ip_servidor, puerto_servidor))
            except OSError as e_retry:
                print(f"Error persistente al enlazar el socket: {e_retry}. Cerrando socket.")
                sock.close()
                return

        while not stop_bolera_logic_thread_flag:
            try:
                sock.settimeout(1.0)
                mensaje, direccion = sock.recvfrom(1024)
                tiempo_actual = time.time()
                tiempo_ultimo_mensaje_recibido = tiempo_actual
                if tiempo_actual - tiempo_ultimo_mensaje_procesado >= 7:
                    if "linea2" in mensaje.decode():
                        bola_detectada = True
                        tiempo_ultimo_mensaje_procesado = tiempo_actual
                # else:
                #     print("Mensaje recibido pero ignorado por límite de tiempo.")
            except socket.timeout:
                pass
            except Exception as e:
                print(f"Error en el hilo del sensor: {e}")
                break
        sock.close()
        print("Hilo del sensor detenido.")

    hilo_sensor = threading.Thread(target=escuchar_mensajes, daemon=True)
    hilo_sensor.start()

    if cap_global is None or not cap_global.isOpened():
        cap_global = reabrir_camara(cap_global, camera_url)
        if cap_global is None:
            stop_bolera_logic_thread_flag = True
            print("No se pudo abrir la cámara. Deteniendo lógica de bolera.")
            return

    ret, frame = cap_global.read()
    while not ret and not stop_bolera_logic_thread_flag:
        print("No se pudo leer el frame de la cámara. Reintentando...")
        cap_global = reabrir_camara(cap_global, camera_url)
        if cap_global is None: 
            stop_bolera_logic_thread_flag = True
            print("No se pudo reabrir la cámara. Deteniendo lógica de bolera.")
            return
        ret, frame = cap_global.read()

    if stop_bolera_logic_thread_flag:
        if cap_global is not None:
            cap_global.release()
        cv2.destroyAllWindows()
        print("Lógica de bolera detenida por bandera.")
        return

    height, width, _ = frame.shape
    recorte_inicio = int(width * 0.31)
    recorte_fin = width
    frame = frame[:, recorte_inicio:recorte_fin]

    nuevo_ancho = 1000
    nuevo_alto = 600
    frame = cv2.resize(frame, (nuevo_ancho, nuevo_alto))

    capturar_imagen_referencia(frame)

    desactivar_audio(cap_global)
    ajustar_resolucion(cap_global, 640, 480)
    ajustar_fps(cap_global, 5)

    nivel_zoom = 4

    cv2.namedWindow(camera_window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(camera_window_name, 1, 1) # Make window very small
    cv2.moveWindow(camera_window_name, 0, 0) # Move to top-left corner
    cv2.setWindowProperty(camera_window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_NORMAL) # Ensure it's not fullscreen

    while not stop_bolera_logic_thread_flag:
        ret, frame = cap_global.read()
        if not ret:
            print("Error al leer el frame. Reabriendo cámara...")
            cap_global = reabrir_camara(cap_global, camera_url)
            if cap_global is None: break
            continue

        frame = frame[:, recorte_inicio:recorte_fin]
        frame = cv2.resize(frame, (nuevo_ancho, nuevo_alto))

        frame_zoom, escala_x, escala_y, desplazamiento_x, desplazamiento_y = hacer_zoom(frame.copy(), nivel_zoom)

        posiciones_ajustadas = [
            (int((x - desplazamiento_x) * escala_x), int((y - desplazamiento_y) * escala_y))
            for (x, y) in posiciones_bolos
        ]

        frame_procesada, bolos_en_pie_detectados_display = detectar_bolos(frame_zoom.copy(), posiciones_ajustadas)

        cv2.imshow(camera_window_name, frame_procesada)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            stop_bolera_logic_thread_flag = True
            break

        if not jugadores_activos:
            time.sleep(1)
            continue

        if turno_jugador_actual >= len(jugadores_activos):
            turno_jugador_actual = 0

        jugador_actual_key = jugadores_activos[turno_jugador_actual]

        if esperando_bolos_en_pie:
            if not verificar_bolos_en_pie(frame_zoom, posiciones_ajustadas):
                bola_detectada = False
                continue
            else:
                esperando_bolos_en_pie = False
                bola_detectada = False
                bolos_anteriores = bolos_iniciales
                tiros_jugador = 0
                espera = False

        tiempo_actual = time.time()
        tiempo_desde_ultimo_tiro = tiempos_ultimo_tiro_guardado.get(jugador_actual_key, 0)
        if tiempo_desde_ultimo_tiro != 0 and (tiempo_actual - tiempo_desde_ultimo_tiro < 7):
            bola_detectada = False
            continue

        if bola_detectada and not espera and not esperando_bolos_en_pie:
            tiempo_inicio = time.time()
            espera = True
            tiempo_espera = 2.5

        if espera:
            tiempo_actual = time.time()
            if tiempo_actual - tiempo_inicio >= tiempo_espera:
                frame_procesada, bolos_en_pie_detectados = detectar_bolos(frame_zoom.copy(), posiciones_ajustadas)
                bolos_en_pie = max(0, min(bolos_en_pie_detectados, bolos_anteriores))
                bolos_caidos = bolos_anteriores - bolos_en_pie
                bolos_caidos = max(0, bolos_caidos)

                continuar_turno = actualizar_puntuacion(jugador_actual_key, turno_actual, puntuaciones_data, bolos_caidos, tiros_jugador)

                if tiros_jugador == 0 and bolos_caidos == 10 and ui_callback_strike:
                    ui_callback_strike()
                elif tiros_jugador == 1 and (bolos_anteriores - bolos_en_pie) == bolos_anteriores and ui_callback_spare:
                    ui_callback_spare()

                if not continuar_turno:
                    tiros_jugador = 0
                    bolos_anteriores = bolos_iniciales
                    turno_jugador_actual = (turno_jugador_actual + 1) % len(jugadores_activos)
                    if turno_jugador_actual == 0:
                        turno_actual += 1
                    if turno_actual >= 10:
                        stop_bolera_logic_thread_flag = True
                        break
                    esperando_bolos_en_pie = True
                else:
                    tiros_jugador += 1
                    pass

                espera = False
                bola_detectada = False
                estado = 'esperando_bola'

    if cap_global is not None:
        cap_global.release()
    cv2.destroyAllWindows()
    print("Lógica de bolera finalizada.")

class TransparentGIFWindow(QLabel):
    def __init__(self, gif_path):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.movie = QMovie(gif_path)
        self.setMovie(self.movie)
        self.movie.start()
        self.resize(self.movie.frameRect().size())
        screen = QApplication.primaryScreen()
        rect = screen.availableGeometry()
        self.move(rect.center() - self.rect().center())
        QTimer.singleShot(6000, self.close)

class BowlingScorecard(tk.Tk):
    def __init__(self, player_count, game_minutes):
        super().__init__()
        self.title("DATASOFTCODE")
        self.state("zoomed")
        self.configure(bg="#523498")

        self.turns = 10
        self.max_players = 6
        self.players = min(player_count, self.max_players)
        self.game_time = game_minutes * 60
        self.game_timeer = game_minutes * 60
        self.timer_running = False
        self.timer_id = None

        self.current_player_ui = 0
        self.current_turn_ui = 0
        self.current_shot_ui = 0

        self.nombres_jugadores = cargar_nombres_jugadores(num_players=self.max_players)

        self.create_widgets()
        self.bind("<F11>", self.toggle_fullscreen)
        self.bind("<Escape>", self.exit_fullscreen)
        self.bind("<plus>", self.advance_game_manually)

        self.save_players_to_file()
        time.sleep(1)

        self.bolera_logic_thread_instance = None
        self.start_bolera_logic()

        self.update_ui_from_data()

        self.thread = threading.Thread(target=self.check_for_modifications, daemon=True)
        self.thread.start()
        
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

    def on_closing(self):
        global stop_bolera_logic_thread_flag, stop_ui_check_thread
        print("Cerrando aplicación...")
        stop_bolera_logic_thread_flag = True
        stop_ui_check_thread = True
        if self.bolera_logic_thread_instance and self.bolera_logic_thread_instance.is_alive():
            print("Esperando a que el hilo de lógica de bolera termine...")
            self.bolera_logic_thread_instance.join(timeout=5) # Aumentar el timeout si es necesario
            if self.bolera_logic_thread_instance.is_alive():
                print("Advertencia: El hilo de lógica de bolera no terminó a tiempo.")
        if self.thread and self.thread.is_alive():
            print("Esperando a que el hilo de verificación de UI termine...")
            self.thread.join(timeout=2)
        self.destroy()
        print("Aplicación cerrada.")

    def show_alert(self, message, duration=2):
        alert_window = tk.Toplevel(self)
        alert_window.overrideredirect(True)
        alert_window.attributes("-topmost", True)
        alert_window.config(bg="#333333")

        self.update_idletasks()
        main_x = self.winfo_x()
        main_y = self.winfo_y()
        main_width = self.winfo_width()
        main_height = self.winfo_height()

        alert_width = 600
        alert_height = 150
        alert_x = main_x + (main_width // 2) - (alert_width // 2)
        alert_y = main_y + (main_height // 2) - (alert_height // 2)
        alert_window.geometry(f"{alert_width}x{alert_height}+{alert_x}+{alert_y}")

        label = tk.Label(alert_window, text=message, font=("Arial", 30, "bold"), fg="white", bg="#333333")
        label.pack(expand=True, fill="both")

        self.update() 
        time.sleep(duration)
        if alert_window.winfo_exists(): # Verificar si la ventana aún existe antes de destruirla
            alert_window.destroy()

    def save_players_to_file(self):
        with open("jugadores.txt", "w") as file:
            file.write(f"{self.players}\n")

    def start_bolera_logic(self):
        global num_jugadores_config, stop_bolera_logic_thread_flag
        # Detener el hilo anterior si está corriendo
        if self.bolera_logic_thread_instance and self.bolera_logic_thread_instance.is_alive():
            print("Deteniendo hilo de lógica de bolera existente...")
            stop_bolera_logic_thread_flag = True
            self.bolera_logic_thread_instance.join(timeout=5) # Esperar a que termine
            if self.bolera_logic_thread_instance.is_alive():
                print("Advertencia: El hilo de lógica de bolera anterior no terminó a tiempo.")
            stop_bolera_logic_thread_flag = False # Resetear la bandera para el nuevo hilo
        
        num_jugadores_config = self.players
        self.bolera_logic_thread_instance = threading.Thread(target=bolera_logic_thread, args=('rtsp://admin:admin123@192.168.1.109:554/cam/realmonitor?channel=1&subtype=0', IP_SERVIDOR, PUERTO_SERVIDOR, self.show_strike_gif, self.show_spare_gif), daemon=True)
        self.bolera_logic_thread_instance.start()
        print("Nuevo hilo de lógica de bolera iniciado.")

    def show_strike_gif(self):
        # Asegurarse de que QApplication exista
        app = QApplication.instance()
        if app is None:
            app = QApplication(sys.argv)
        window = TransparentGIFWindow("Strike.gif")
        window.show()
        # No llamar a app.exec_() aquí, ya que bloquearía el hilo principal de Tkinter
        # La ventana se cerrará automáticamente después de 6 segundos debido a QTimer.singleShot

    def show_spare_gif(self):
        # Asegurarse de que QApplication exista
        app = QApplication.instance()
        if app is None:
            app = QApplication(sys.argv)
        window = TransparentGIFWindow("spare.gif")
        window.show()
        # No llamar a app.exec_() aquí

    def reiniciar_Time_Game(self):
        if self.timer_running and self.timer_id is not None:
            self.after_cancel(self.timer_id)  

        self.game_time = self.game_timeer 
        minutes, seconds = divmod(self.game_time, 60)
        time_string = f"{minutes:02d}:{seconds:02d}"
        self.timer_label.config(text=f"Tiempo de juego: {time_string}")
        
        self.timer_running = True  

        self.update_timer() 

        self.focus_set()

    def New_time_entry_game(self):

        time_window = tk.Toplevel(self)
        time_window.title("DATA SOFT CODE </> Nuevo Tiempo")
        
        screen_width = time_window.winfo_screenwidth()
        screen_height = time_window.winfo_screenheight()
        window_width = 350
        window_height = 200
        position_top = int(screen_height / 2 - window_height / 2)
        position_right = int(screen_width / 2 - window_width / 2)
        time_window.geometry(f"{window_width}x{window_height}+{position_right}+{position_top}")

        time_window.config(bg="#f0f0f0")

        time_label = tk.Label(time_window, text="Nuevo tiempo en minutos:", font=("Arial", 12, "bold"), bg="#f0f0f0", fg="#333")
        time_label.pack(pady=10)

        time_entry = tk.Entry(time_window, font=("Arial", 14), bd=2, relief="solid", justify="center")
        time_entry.pack(pady=5)

        def set_time():
            try:
                new_time_minutes = int(time_entry.get()) 
                if new_time_minutes <= 0:
                    raise ValueError("El tiempo debe ser un número positivo.")
                
                new_time_seconds = new_time_minutes * 60

                if self.timer_running and self.timer_id is not None:
                    self.after_cancel(self.timer_id)
                
                self.game_time = new_time_seconds
                self.game_timeer = new_time_seconds # Actualizar el tiempo inicial para reinicios
                minutes, seconds = divmod(self.game_time, 60)
                time_string = f"{minutes:02d}:{seconds:02d}"
                self.timer_label.config(text=f"Tiempo de juego: {time_string}")
                
                self.timer_running = True  
                self.update_timer() 

                self.focus_set() 
                time_window.destroy() 

            except ValueError as e:
                error_label = tk.Label(time_window, text=f"Error: {str(e)}", fg="red", font=("Arial", 10, "bold"), bg="#f0f0f0")
                error_label.pack(pady=5)

        set_button = tk.Button(time_window, text="Establecer", command=set_time, bg="#4CAF50", fg="white", font=("Arial", 12, "bold"), relief="flat")
        set_button.pack(pady=15)

    def create_widgets(self):
        button_frame = tk.Frame(self, bg="#523498")
        button_frame.pack(fill="x", pady=10)

        self.timer_label = tk.Label(button_frame, text="", font=("Arial", 20, "bold"), fg="white", bg="#523498")
        self.timer_label.pack(side=tk.LEFT, padx=20)
        self.timer_running = True
        self.update_timer()

        tk.Button(button_frame, text="Reinicar Tiempo", command=self.reiniciar_Time_Game, bg="#2196F3", fg="white", font=("Arial", 14, "bold"), bd=0, padx=2, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(button_frame, text="Establecer Tiempo", command=self.New_time_entry_game, bg="#FF5722", fg="white", font=("Arial", 14, "bold"), bd=0, padx=2, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(button_frame, text="Reiniciar Juego", command=self.reset_game, bg="#f44336", fg="white", font=("Arial", 14, "bold"), bd=0, padx=2, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(button_frame, text="Deshacer Jugada", command=self.undo_last_shot, bg="#8B4513", fg="white", font=("Arial", 14, "bold"), bd=0, padx=2, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(button_frame, text="Agregar Jugador", command=self.add_player_mid_game, bg="#4CAF50", fg="white", font=("Arial", 14, "bold"), bd=0, padx=2, pady=5).pack(side=tk.LEFT, padx=5)

        self.center_frame = tk.Frame(self, bg=self["bg"])
        self.center_frame.pack(expand=True, fill="both")
        
        self.center_frame.grid_rowconfigure(0, weight=1)
        self.center_frame.grid_columnconfigure(0, weight=1)
        self.center_frame.grid_columnconfigure(2, weight=1)

        self.score_frame = tk.Frame(self.center_frame, bg='#9001f5')
        self.score_frame.grid(row=0, column=1, padx=10, pady=6, sticky="nsew")

        self.entries = []
        self.turn_totals = []
        self.total_labels = []
        self.player_name_entries = []
        self.turn_frames = [] # Para almacenar los frames de los turnos

        self._create_scorecard_grid_elements()

    def _create_scorecard_grid_elements(self):
        for widget in self.score_frame.winfo_children():
            widget.destroy()

        for i in range(self.max_players + 1):
            self.score_frame.grid_rowconfigure(i, weight=1)
        
        self.score_frame.grid_columnconfigure(0, weight=2, minsize=200)
        for i in range(1, self.turns + 1):
            self.score_frame.grid_columnconfigure(i, weight=1, minsize=110)
        self.score_frame.grid_columnconfigure(self.turns + 1, weight=1, minsize=150)

        tk.Label(self.score_frame, text="Jugadores", font=("Arial", 28, "bold"), fg="white", bg="#3c2182", bd=2, relief="raised").grid(row=0, column=0, padx=2, pady=2, sticky="nsew")

        for turn in range(self.turns):
            tk.Label(self.score_frame, text=f"Turno {turn + 1}", font=("Arial", 28, "bold"), fg="white", bg="#3c2182", bd=2, relief="raised").grid(row=0, column=turn + 1, padx=2, pady=2, sticky="nsew")
        
        tk.Label(self.score_frame, text="Total", font=("Arial", 28, "bold"), fg="white", bg="#3c2182", bd=2, relief="raised").grid(row=0, column=self.turns + 1, padx=2, pady=2, sticky="nsew")

        self.entries = []
        self.turn_totals = []
        self.total_labels = []
        self.player_name_entries = []
        self.turn_frames = [] # Reiniciar la lista de frames de turnos

        for player_idx in range(self.max_players): 
            name_entry = tk.Entry(self.score_frame, font=("Arial", 32, "bold"), width=10, fg="white", bg="#7232f2", justify="center", bd=10, highlightthickness=0)
            name_entry.grid(row=player_idx + 1, column=0, padx=5, pady=0, sticky="nsew")
            self.player_name_entries.append(name_entry)

            # Cargar el nombre del jugador al crear el widget
            player_key = jugadores_list_num[player_idx]
            name_entry.insert(0, self.nombres_jugadores.get(player_key, f"JUGADOR {player_idx + 1}"))

            name_entry.bind("<FocusOut>", lambda e, p_idx=player_idx: self.save_player_name(p_idx))
            name_entry.bind("<Return>", lambda e, p_idx=player_idx: self.save_player_name(p_idx))
            name_entry.bind("<KeyRelease>", lambda e, entry=name_entry: self.to_upper(entry))
            name_entry.bind("<KeyRelease>", lambda e, entry=name_entry: self.limit_length(entry, 10))

            row_entries = []
            row_turn_totals = []
            player_turn_frames = [] # Lista para los frames de turnos de este jugador

            for turn in range(self.turns):
                turn_frame = tk.Frame(self.score_frame, bg="#3c2182")
                turn_frame.grid(row=player_idx + 1, column=turn + 1, padx=2, pady=6, sticky="nsew")
                player_turn_frames.append(turn_frame) # Guardar el frame del turno
                
                turn_frame.grid_rowconfigure(0, weight=3)
                turn_frame.grid_rowconfigure(1, weight=1)
                turn_frame.grid_columnconfigure(0, weight=1)

                if turn == 9:
                    tenth_frame_inner = tk.Frame(turn_frame, bg='#666ce8', bd=2, relief="solid")
                    tenth_frame_inner.pack(fill="both", expand=True, padx=2, pady=2)

                    tenth_frame_inner.grid_columnconfigure(0, weight=1)
                    tenth_frame_inner.grid_columnconfigure(1, weight=1)
                    tenth_frame_inner.grid_columnconfigure(2, weight=1)
                    tenth_frame_inner.grid_rowconfigure(0, weight=1)

                    tiro1_label = tk.Label(tenth_frame_inner, text="", font=("Arial", 30, "bold"), bg='#666ce8', fg="white", relief="flat")
                    tiro1_label.grid(row=0, column=0, padx=1, pady=1, sticky="nsew")
                    tiro2_label = tk.Label(tenth_frame_inner, text="", font=("Arial", 30, "bold"), bg='#666ce8', fg="white", relief="flat")
                    tiro2_label.grid(row=0, column=1, padx=1, pady=1, sticky="nsew")
                    tiro3_label = tk.Label(tenth_frame_inner, text="", font=("Arial", 30, "bold"), bg='#666ce8', fg="white", relief="flat")
                    tiro3_label.grid(row=0, column=2, padx=1, pady=1, sticky="nsew")
                    row_entries.append([tiro1_label, tiro2_label, tiro3_label])
                else:
                    entry1 = tk.Label(turn_frame, text="", font=("Arial", 68,"bold"), justify="center", bg='#666ce8', fg="white", bd=0)
                    entry1.pack(fill="both", expand=True)
                    row_entries.append(entry1)

                turn_total_label = tk.Label(turn_frame, text="0", font=("Arial", 26,"bold"), fg="white", bg="#3c2182")
                turn_total_label.pack(fill="x")
                row_turn_totals.append(turn_total_label)

            self.entries.append(row_entries)
            self.turn_totals.append(row_turn_totals)
            self.turn_frames.append(player_turn_frames) # Guardar la lista de frames de turnos para este jugador

            total_label = tk.Label(self.score_frame, text="0", font=("Arial", 60, "bold"), fg="lime", bg='black', width=3, height=1)
            total_label.grid(row=player_idx + 1, column=self.turns + 1, padx=1, pady=0, sticky="nsew")
            self.total_labels.append(total_label)

    def save_player_name(self, player_idx):
        player_key = jugadores_list_num[player_idx]
        new_name = self.player_name_entries[player_idx].get().strip()
        if new_name:
            self.nombres_jugadores[player_key] = new_name
            guardar_nombres_jugadores(self.nombres_jugadores)
            print(f"Nombre guardado para {player_key}: {new_name}")
        else:
            default_name = f"JUGADOR {player_idx + 1}"
            self.player_name_entries[player_idx].delete(0, tk.END)
            self.player_name_entries[player_idx].insert(0, default_name)
            self.nombres_jugadores[player_key] = default_name
            guardar_nombres_jugadores(self.nombres_jugadores)
            print(f"Nombre restablecido y guardado para {player_key}: {default_name}")


    def update_timer(self):
        if self.game_time > 0:
            minutes, seconds = divmod(self.game_time, 60)
            time_string = f"{minutes:02d}:{seconds:02d}"
            self.timer_label.config(text=f"Tiempo de juego: {time_string}")
            self.game_time -= 1
            if self.timer_running:
                self.timer_id = self.after(1000, self.update_timer)
        else:
            self.timer_running = False
            time_up_window = tk.Toplevel(self)
            screen_width = self.winfo_screenwidth()
            screen_height = self.winfo_screenheight()
            time_up_window.geometry(f"{screen_width}x{screen_height}")
            time_up_window.attributes("-topmost", True)
            time_up_window.config(bg="black")
            time_up_label = tk.Label(time_up_window, text="¡Tiempo de juego terminado!", font=("Helvetica", 65,'bold'), fg="white", bg="black")
            time_up_label.pack(expand=True)
            colors = itertools.cycle(["red", "yellow", "green", "blue", "purple", "orange"])
            def change_color():
                if time_up_window.winfo_exists():
                    current_color = next(colors)
                    time_up_label.config(fg=current_color)
                    self.after(500, change_color)
                else:
                    return
            time_up_window.protocol("WM_DELETE_WINDOW", time_up_window.destroy)
            self.timer_label.config(text="¡Tiempo agotado!")
            change_color()

    def reset_game(self):
        self.show_alert("Reiniciando juego...", duration=3)
        global turno_actual, tiros_jugador, turno_jugador_actual, last_modification_time, num_jugadores_config, stop_bolera_logic_thread_flag
        
        # Detener el hilo de lógica de bolera antes de reiniciar el backend
        stop_bolera_logic_thread_flag = True
        if self.bolera_logic_thread_instance and self.bolera_logic_thread_instance.is_alive():
            self.bolera_logic_thread_instance.join(timeout=5) # Esperar a que termine
            if self.bolera_logic_thread_instance.is_alive():
                print("Advertencia: El hilo de lógica de bolera no terminó a tiempo durante el reinicio.")
        stop_bolera_logic_thread_flag = False # Resetear la bandera para el nuevo hilo

        reiniciar_juego_backend()
        
        # Recargar nombres de jugadores (no reiniciar el archivo, solo cargar el estado actual)
        self.nombres_jugadores = cargar_nombres_jugadores(num_players=self.max_players)

        try:
            num_jugadores_config = cargar_numero_jugadores()
        except (FileNotFoundError, ValueError):
            num_jugadores_config = 1
        self.players = num_jugadores_config
        self.save_players_to_file()

        self.start_bolera_logic() # Iniciar un nuevo hilo de lógica de bolera
        
        self.update_ui_from_data() 

        self.current_player_ui = 0
        self.current_turn_ui = 0
        self.current_shot_ui = 0
        self.highlight_current_player()
        print("Juego reiniciado y UI actualizada.")

    def undo_last_shot(self):
        global puntuaciones_historial, puntuaciones_data, last_modification_time, turno_actual, tiros_jugador, turno_jugador_actual, bolos_anteriores, esperando_bolos_en_pie, stop_bolera_logic_thread_flag

        if len(puntuaciones_historial) <= 1:
            messagebox.showinfo("Deshacer", "No hay jugadas anteriores para deshacer.")
            return

        self.show_alert("Deshaciendo jugada...", duration=4)

        # Detener el hilo de lógica de bolera antes de modificar los datos
        stop_bolera_logic_thread_flag = True
        if self.bolera_logic_thread_instance and self.bolera_logic_thread_instance.is_alive():
            self.bolera_logic_thread_instance.join(timeout=5)
            if self.bolera_logic_thread_instance.is_alive():
                print("Advertencia: El hilo de lógica de bolera no terminó a tiempo durante el deshacer.")
        stop_bolera_logic_thread_flag = False

        puntuaciones_historial.pop()
        previous_data = puntuaciones_historial[-1]

        with file_lock:
            puntuaciones_data.clear()
            puntuaciones_data.update(previous_data)
            with open(json_file_path, 'w') as f:
                json.dump(puntuaciones_data, f, indent=4)
            last_modification_time = os.path.getmtime(json_file_path)

        self.update_ui_from_data() 

        self.start_bolera_logic() # Iniciar un nuevo hilo de lógica de bolera
        
        self.after(100, lambda: None)
        print("Jugada deshecha y UI actualizada.")

    def advance_game_manually(self, event=None):
        global turno_actual, tiros_jugador, turno_jugador_actual, puntuaciones_data, bolos_anteriores, esperando_bolos_en_pie, num_jugadores_config, stop_bolera_logic_thread_flag

        if turno_actual >= 10:
            messagebox.showinfo("Juego Terminado", "El juego ha terminado.")
            return

        self.show_alert("Pasando jugada...", duration=2)

        # Detener el hilo de lógica de bolera antes de modificar los datos
        stop_bolera_logic_thread_flag = True
        if self.bolera_logic_thread_instance and self.bolera_logic_thread_instance.is_alive():
            self.bolera_logic_thread_instance.join(timeout=5)
            if self.bolera_logic_thread_instance.is_alive():
                print("Advertencia: El hilo de lógica de bolera no terminó a tiempo durante el avance manual.")
        stop_bolera_logic_thread_flag = False

        global jugadores_activos
        jugadores_activos = jugadores_list_num[:num_jugadores_config]
        if not jugadores_activos:
            messagebox.showerror("Error", "No hay jugadores activos para avanzar.")
            return

        jugador_actual_key = jugadores_activos[turno_jugador_actual]

        bolos_caidos = 0 # Asumimos 0 bolos caídos para un avance manual sin detección

        continuar_turno = actualizar_puntuacion(jugador_actual_key, turno_actual, puntuaciones_data, bolos_caidos, tiros_jugador)

        if not continuar_turno:
            tiros_jugador = 0
            bolos_anteriores = bolos_iniciales
            turno_jugador_actual = (turno_jugador_actual + 1) % len(jugadores_activos)
            if turno_jugador_actual == 0:
                turno_actual += 1
            if turno_actual >= 10:
                messagebox.showinfo("Juego Terminado", "El juego ha terminado.")
                stop_bolera_logic_thread_flag = True # Detener la lógica si el juego termina
            esperando_bolos_en_pie = True
        else:
            tiros_jugador += 1
            pass

        self.update_ui_from_data()
        self.start_bolera_logic() # Iniciar un nuevo hilo de lógica de bolera
        print("Jugada avanzada manualmente y UI actualizada.")


    def add_player_mid_game(self):
        global num_jugadores_config, puntuaciones_data, jugadores_activos, stop_bolera_logic_thread_flag

        if num_jugadores_config >= self.max_players:
            messagebox.showinfo("Límite de Jugadores", f"Ya se ha alcanzado el número máximo de {self.max_players} jugadores.")
            return

        self.show_alert("Agregando jugador...", duration=4)

        # Detener el hilo de lógica de bolera antes de modificar los datos
        stop_bolera_logic_thread_flag = True
        if self.bolera_logic_thread_instance and self.bolera_logic_thread_instance.is_alive():
            self.bolera_logic_thread_instance.join(timeout=5)
            if self.bolera_logic_thread_instance.is_alive():
                print("Advertencia: El hilo de lógica de bolera no terminó a tiempo durante la adición de jugador.")
        stop_bolera_logic_thread_flag = False

        new_player_idx = num_jugadores_config
        new_player_key = jugadores_list_num[new_player_idx]

        # Inicializar puntuaciones para el nuevo jugador
        puntuaciones_data[new_player_key] = {"turnos": [{"tiro1": "", "tiro2": "", "tiro3": ""} for _ in range(10)]}
        
        num_jugadores_config += 1
        self.players = num_jugadores_config
        jugadores_activos = jugadores_list_num[:num_jugadores_config]

        # Asignar nombre por defecto y guardarlo
        self.nombres_jugadores[new_player_key] = f"JUGADOR {new_player_idx + 1}"
        guardar_nombres_jugadores(self.nombres_jugadores)

        guardar_puntuaciones(puntuaciones_data)
        self.save_players_to_file() # Actualizar el archivo de número de jugadores

        self.update_ui_from_data() # Esto recargará los nombres en la UI
        
        self.start_bolera_logic() # Iniciar un nuevo hilo de lógica de bolera

        messagebox.showinfo("Jugador Agregado", f"Se ha agregado el {new_player_idx + 1}º jugador. Comenzará a jugar en el turno actual.")
        print(f"Jugador {new_player_key} agregado y UI actualizada.")


    def to_upper(self, entry):
        entry_value = entry.get().upper()
        entry.delete(0, tk.END)
        entry.insert(0, entry_value)

    def toggle_fullscreen(self, event=None):
        self.attributes("-fullscreen", not self.attributes("-fullscreen"))

    def exit_fullscreen(self, event=None):
        self.attributes("-fullscreen", False)

    def check_time_warning(self):
        if self.game_time <= 300:
            self.show_time_warning()

    def show_time_warning(self):
        if hasattr(self, 'warning_shown') and self.warning_shown:
            return

        self.warning_shown = True
        warning_window = tk.Toplevel(self)
        warning_window.overrideredirect(True)
        warning_window.attributes("-topmost", True)
        warning_window.lift()

        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        width, height = 1500, 150
        x = (screen_width // 2) - (width // 2)
        y = (screen_height // 2) - (height // 2)

        warning_window.geometry(f"{width}x{height}+{x}+{y}")
        warning_window.configure(bg="#d1d7e7")

        message = tk.Label(warning_window, text="Quedan 5 minutos de juego!", font=("Arial", 60, "bold"), fg='black', bg="#d1d7e7")
        message.pack(expand=True)

        warning_window.after(6000, warning_window.destroy)

    def limit_length(self, entry, max_length):
        if len(entry.get()) > max_length:
            entry.delete(max_length, tk.END)

    def highlight_current_player(self):
        for player_idx in range(self.max_players):
            # Solo resetear el color si el jugador está activo
            if player_idx < self.players:
                if self.player_name_entries[player_idx] is not None:
                    self.player_name_entries[player_idx].config(bg="#7232f2", fg="white")
                for turn_idx in range(self.turns):
                    if turn_idx < len(self.entries[player_idx]):
                        if turn_idx == 9:
                            if isinstance(self.entries[player_idx][turn_idx], list):
                                for entry_field in self.entries[player_idx][turn_idx]:
                                    entry_field.config(bg="#666ce8", fg="white")
                        else:
                            entry = self.entries[player_idx][turn_idx]
                            if entry is not None:
                                entry.config(bg="#666ce8", fg="white")
        
        # Resaltar al jugador actual y su turno/tiro
        if self.current_player_ui < self.players: # Asegurarse de que el jugador actual esté dentro del rango de jugadores activos
            if self.player_name_entries[self.current_player_ui] is not None:
                self.player_name_entries[self.current_player_ui].config(bg="#d133c0", fg="white")

            if self.current_turn_ui < self.turns:
                if self.current_turn_ui == 9:
                    if isinstance(self.entries[self.current_player_ui][self.current_turn_ui], list):
                        # Resaltar todos los tiros del décimo turno
                        for entry_field in self.entries[self.current_player_ui][self.current_turn_ui]:
                            entry_field.config(bg="#d133c0", fg="white")
                else:
                    entry = self.entries[self.current_player_ui][self.current_turn_ui]
                    if entry is not None:
                        entry.config(bg="#d133c0", fg="white")


    def check_for_modifications(self):
        global last_modification_time, stop_ui_check_thread
        while not stop_ui_check_thread:
            with file_lock:
                if os.path.exists(json_file_path):
                    current_modification_time = os.path.getmtime(json_file_path)
                    if current_modification_time != last_modification_time:
                        last_modification_time = current_modification_time
                        self.after(0, self.update_ui_from_data) 
            time.sleep(0.5)

    def update_ui_from_data(self):
        global turno_actual, turno_jugador_actual, tiros_jugador, puntuaciones_data, bolos_anteriores, esperando_bolos_en_pie, num_jugadores_config, jugadores_list_num, jugadores_activos

        try:
            with file_lock:
                # Asegurarse de que el archivo de puntuaciones exista
                if not os.path.exists(json_file_path):
                    data = {f"jugador{i}": {"turnos": [{"tiro1": "", "tiro2": "", "tiro3": ""} for _ in range(10)]} for i in range(1, self.max_players + 1)}
                    with open(json_file_path, 'w') as f:
                        json.dump(data, f, indent=4)
                with open(json_file_path, 'r') as f:
                    data = json.load(f)
            
            puntuaciones_data.clear()
            puntuaciones_data.update(data)

            # Recargar nombres de jugadores para asegurar que estén actualizados
            self.nombres_jugadores = cargar_nombres_jugadores(num_players=self.max_players)

            inferred_turno_actual = 0
            inferred_turno_jugador_actual = 0
            inferred_tiros_jugador = 0
            inferred_bolos_anteriores = bolos_iniciales
            inferred_esperando_bolos_en_pie = True
            found_active_state = False

            self.players = num_jugadores_config 
            jugadores_activos = jugadores_list_num[:self.players]

            # Inferir el estado actual del juego (turno, jugador, tiro)
            for t_idx in range(10):
                for p_idx in range(self.players):
                    jugador_key = jugadores_list_num[p_idx]
                    if jugador_key not in data: continue

                    turno_info = data[jugador_key]["turnos"][t_idx]
                    tiro1 = str(turno_info.get("tiro1", ""))
                    tiro2 = str(turno_info.get("tiro2", ""))
                    tiro3 = str(turno_info.get("tiro3", ""))

                    if t_idx < 9: # Turnos 1-9
                        if tiro1 == "":
                            inferred_turno_actual = t_idx
                            inferred_turno_jugador_actual = p_idx
                            inferred_tiros_jugador = 0
                            inferred_bolos_anteriores = bolos_iniciales
                            inferred_esperando_bolos_en_pie = True
                            found_active_state = True
                            break
                        elif tiro2 == "" and tiro1 != 'X': # Si no es strike en el primer tiro, y el segundo está vacío
                            inferred_turno_actual = t_idx
                            inferred_turno_jugador_actual = p_idx
                            inferred_tiros_jugador = 1
                            tiro1_val = int(tiro1) if tiro1.isdigit() else 0
                            inferred_bolos_anteriores = bolos_iniciales - tiro1_val
                            inferred_esperando_bolos_en_pie = False
                            found_active_state = True
                            break
                    else: # Décimo turno
                        if tiro1 == "":
                            inferred_turno_actual = t_idx
                            inferred_turno_jugador_actual = p_idx
                            inferred_tiros_jugador = 0
                            inferred_bolos_anteriores = bolos_iniciales
                            inferred_esperando_bolos_en_pie = True
                            found_active_state = True
                            break
                        elif tiro2 == "":
                            inferred_turno_actual = t_idx
                            inferred_turno_jugador_actual = p_idx
                            inferred_tiros_jugador = 1
                            tiro1_val = 10 if tiro1 == 'X' else (int(tiro1) if tiro1.isdigit() else 0)
                            inferred_bolos_anteriores = bolos_iniciales if tiro1 == 'X' else (bolos_iniciales - tiro1_val)
                            inferred_esperando_bolos_en_pie = False
                            found_active_state = True
                            break
                        elif tiro3 == "" and (tiro1 == 'X' or tiro2 == '/'): # Si hay strike o spare, se permite un tercer tiro
                            inferred_turno_actual = t_idx
                            inferred_turno_jugador_actual = p_idx
                            inferred_tiros_jugador = 2
                            inferred_bolos_anteriores = bolos_iniciales # Siempre se reinician los bolos para el tercer tiro
                            inferred_esperando_bolos_en_pie = False
                            found_active_state = True
                            break
                if found_active_state:
                    break
            
            if not found_active_state: # Si no se encontró ningún estado activo, el juego ha terminado o está al inicio
                inferred_turno_actual = 10 # Indicar que el juego ha terminado
                inferred_turno_jugador_actual = 0
                inferred_tiros_jugador = 0
                inferred_bolos_anteriores = bolos_iniciales
                inferred_esperando_bolos_en_pie = True

            # Actualizar las variables globales de estado del juego
            turno_actual = inferred_turno_actual
            turno_jugador_actual = inferred_turno_jugador_actual
            tiros_jugador = inferred_tiros_jugador
            bolos_anteriores = inferred_bolos_anteriores
            esperando_bolos_en_pie = inferred_esperando_bolos_en_pie

            # Actualizar las variables de UI para el resaltado
            self.current_player_ui = inferred_turno_jugador_actual
            self.current_turn_ui = inferred_turno_actual
            self.current_shot_ui = inferred_tiros_jugador
            
            # Actualizar la interfaz de usuario con los datos cargados
            for player_idx in range(self.max_players):
                player_key = jugadores_list_num[player_idx]
                if player_idx < self.players: # Jugadores activos
                    # Mostrar el nombre del jugador y habilitar la edición
                    if self.player_name_entries[player_idx] is not None:
                        self.player_name_entries[player_idx].grid() # Mostrar el Entry
                        self.player_name_entries[player_idx].config(state="normal", bg="#7232f2", fg="white")
                        self.player_name_entries[player_idx].delete(0, tk.END)
                        self.player_name_entries[player_idx].insert(0, self.nombres_jugadores.get(player_key, f"JUGADOR {player_idx + 1}"))
                    
                    for turn_idx in range(self.turns):
                        # Mostrar el frame del turno
                        if self.turn_frames[player_idx][turn_idx] is not None:
                            self.turn_frames[player_idx][turn_idx].grid()

                        turno_data = data[jugadores_list_num[player_idx]]["turnos"][turn_idx]
                        tiro1 = str(turno_data.get('tiro1', ''))
                        tiro2 = str(turno_data.get('tiro2', ''))
                        tiro3 = str(turno_data.get('tiro3', ''))

                        if turn_idx == 9: # Décimo turno tiene 3 tiros
                            entries_for_turn = self.entries[player_idx][turn_idx]
                            if isinstance(entries_for_turn, list):
                                if entries_for_turn[0] is not None: 
                                    entries_for_turn[0].config(text=tiro1, bg="#666ce8", fg="white")
                                if entries_for_turn[1] is not None: 
                                    entries_for_turn[1].config(text=tiro2, bg="#666ce8", fg="white")
                                if entries_for_turn[2] is not None: 
                                    entries_for_turn[2].config(text=tiro3, bg="#666ce8", fg="white")
                        else: # Turnos 1-9 tienen 2 tiros
                            entry = self.entries[player_idx][turn_idx]
                            if entry is not None:
                                entry_text = f"{tiro1}|{tiro2}" if tiro2 else (f"{tiro1}|" if tiro1 else "")
                                entry.config(text=entry_text, bg="#666ce8", fg="white")
                    
                    # Mostrar el total general
                    if self.total_labels[player_idx] is not None:
                        self.total_labels[player_idx].grid() # Mostrar el Label del total
                        self.total_labels[player_idx].config(text="0", bg='black', fg="lime")
                    if self.turn_totals[player_idx] is not None:
                        for turn_total_label in self.turn_totals[player_idx]:
                            if turn_total_label is not None: turn_total_label.config(text="0", bg="#3c2182", fg="white")

                else: # Jugadores inactivos (más allá del número configurado)
                    # Ocultar el nombre del jugador
                    if self.player_name_entries[player_idx] is not None:
                        self.player_name_entries[player_idx].grid_remove()
                    
                    for turn_idx in range(self.turns):
                        # Ocultar el frame del turno
                        if self.turn_frames[player_idx][turn_idx] is not None:
                            self.turn_frames[player_idx][turn_idx].grid_remove()
                    
                    # Ocultar el total general
                    if self.total_labels[player_idx] is not None:
                        self.total_labels[player_idx].grid_remove()


            for player_idx in range(self.players):
                self.update_total(player_idx)
            
            self.highlight_current_player()

        except json.JSONDecodeError as e:
            print(f"Error al decodificar JSON en update_ui_from_data: {e}")
            pass
        except Exception as e:
            print(f"Error inesperado en update_ui_from_data: {e}")
            pass

    def get_shot_value(self, shot_str, prev_shot_str=""):
        if shot_str == 'X':
            return 10
        elif shot_str == '/':
            if prev_shot_str.isdigit():
                return 10 - int(prev_shot_str)
            return 0
        elif shot_str.isdigit():
            return int(shot_str)
        return 0

    def get_bonus_value(self, shot_str):
        if shot_str == 'X':
            return 10
        elif shot_str == '/':
            return 10
        elif shot_str.isdigit():
            return int(shot_str)
        return 0

    def update_total(self, player_idx):
        cumulative_total = 0
        if jugadores_list_num[player_idx] not in puntuaciones_data:
            return

        player_data = puntuaciones_data[jugadores_list_num[player_idx]]
        
        for turn_idx in range(self.turns):
            frame_score = 0
            tiro1_str = player_data["turnos"][turn_idx].get('tiro1', '')
            tiro2_str = player_data["turnos"][turn_idx].get('tiro2', '')
            tiro3_str = player_data["turnos"][turn_idx].get('tiro3', '')

            t1_val = self.get_shot_value(tiro1_str)
            t2_val = self.get_shot_value(tiro2_str, tiro1_str)
            t3_val = self.get_shot_value(tiro3_str)

            if turn_idx < 9: # Turnos 1-9
                if tiro1_str == 'X': # Strike
                    frame_score = 10
                    bonus_shots = []
                    
                    if turn_idx + 1 < self.turns:
                        next_turn_data = player_data["turnos"][turn_idx + 1]
                        bonus_shots.append(next_turn_data.get('tiro1', ''))
                        
                        if bonus_shots[-1] == 'X': # Si el siguiente es otro strike
                            if turn_idx + 1 == 9: # Si el siguiente es el décimo turno
                                bonus_shots.append(next_turn_data.get('tiro2', ''))
                            elif turn_idx + 2 < self.turns: # Si hay un turno después del siguiente
                                next_next_turn_data = player_data["turnos"][turn_idx + 2]
                                bonus_shots.append(next_next_turn_data.get('tiro1', ''))
                        elif bonus_shots[-1] != '': # Si el siguiente tiro no es strike pero existe
                            bonus_shots.append(next_turn_data.get('tiro2', ''))
                    
                    for shot in bonus_shots[:2]: # Sumar hasta 2 tiros de bonificación
                        frame_score += self.get_bonus_value(shot)

                elif tiro2_str == '/': # Spare
                    frame_score = 10
                    if turn_idx + 1 < self.turns:
                        next_turn_data = player_data["turnos"][turn_idx + 1]
                        frame_score += self.get_bonus_value(next_turn_data.get('tiro1', ''))
                else: # Tiro normal
                    frame_score = t1_val + t2_val
            else: # Décimo turno
                frame_score = t1_val + t2_val + t3_val
            
            # Determinar si el frame está completo para mostrar la puntuación acumulada
            is_frame_complete = False
            if tiro1_str == '' and tiro2_str == '' and tiro3_str == '':
                is_frame_complete = False # Frame vacío
            elif turn_idx < 9: # Turnos 1-9
                if tiro1_str == 'X': # Strike
                    bonus_shots_count = 0
                    if turn_idx + 1 < self.turns:
                        next_turn_data = player_data["turnos"][turn_idx + 1]
                        if next_turn_data.get('tiro1', '') != '':
                            bonus_shots_count += 1
                            if next_turn_data.get('tiro1', '') == 'X':
                                if turn_idx + 1 == 9:
                                    if next_turn_data.get('tiro2', '') != '':
                                        bonus_shots_count += 1
                                elif turn_idx + 2 < self.turns:
                                    next_next_turn_data = player_data["turnos"][turn_idx + 2]
                                    if next_next_turn_data.get('tiro1', '') != '':
                                        bonus_shots_count += 1
                            elif next_turn_data.get('tiro2', '') != '':
                                bonus_shots_count += 1
                    
                    if bonus_shots_count >= 2 or (turno_actual > turn_idx + 1 and turno_jugador_actual == 0) or (turno_actual == 10):
                        is_frame_complete = True
                elif tiro2_str == '/': # Spare
                    bonus_shots_count = 0
                    if turn_idx + 1 < self.turns:
                        next_turn_data = player_data["turnos"][turn_idx + 1]
                        if next_turn_data.get('tiro1', '') != '':
                            bonus_shots_count += 1
                    
                    if bonus_shots_count >= 1 or (turno_actual > turn_idx + 1 and turno_jugador_actual == 0) or (turno_actual == 10):
                        is_frame_complete = True
                elif tiro1_str != '' and tiro2_str != '': # Tiro normal completo
                    is_frame_complete = True
            else: # Décimo turno
                if tiro1_str != '' and tiro2_str != '':
                    if tiro1_str == 'X' or tiro2_str == '/': # Si hay strike o spare, se necesita el tercer tiro para completar
                        if tiro3_str != '':
                            is_frame_complete = True
                    else: # Si no hay strike ni spare, dos tiros completan el frame
                        is_frame_complete = True

            if is_frame_complete:
                cumulative_total += frame_score
            
            # Actualizar la etiqueta del total del turno
            if self.turn_totals and len(self.turn_totals) > player_idx and len(self.turn_totals[player_idx]) > turn_idx:
                if self.turn_totals[player_idx][turn_idx] is not None:
                    self.turn_totals[player_idx][turn_idx].config(text=str(cumulative_total))

        # Actualizar la etiqueta del total general del jugador
        if self.total_labels and len(self.total_labels) > player_idx:
            if self.total_labels[player_idx] is not None:
                self.total_labels[player_idx].config(text=str(cumulative_total))

class PlayerSetup(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("DATASOFTCODE")
        self.configure(bg="#1c4c9c")

        width = 450
        height = 650
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = (screen_width // 2) - (width // 2)
        y = (screen_height // 2) - (height // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

        frame = tk.Frame(self, bg="#1c4c9c", padx=20, pady=20)
        frame.pack(expand=True)

        try:
            image = Image.open("logo.png")
            image = image.resize((400, 150), Image.LANCZOS)
            self.image_tk = ImageTk.PhotoImage(image)
            image_label = tk.Label(frame, image=self.image_tk, bg="#1c4c9c")
            image_label.image = self.image_tk
            image_label.pack(pady=10)
        except Exception as e:
            print(f"Error al cargar el logo: {e}")
            pass

        self.player_count_label = tk.Label(frame, text="Cantidad de Jugadores:", font=("Arial", 16), fg="white", bg="#1c4c9c")
        self.player_count_label.pack(pady=10)

        self.player_count_entry = tk.Entry(frame, font=("Arial", 16), justify="center")
        self.player_count_entry.pack(pady=10)
        self.player_count_entry.insert(0, "1")

        self.game_minutes_label = tk.Label(frame, text="Minutos de Juego:", font=("Arial", 16), fg="white", bg="#1c4c9c")
        self.game_minutes_label.pack(pady=10)

        self.game_minutes_entry = tk.Entry(frame, font=("Arial", 16), justify="center")
        self.game_minutes_entry.pack(pady=10)
        self.game_minutes_entry.insert(0, "60")

        self.start_button = tk.Button(frame, text="Iniciar Juego", command=self.start_game, font=("Arial", 16), bg="#28a745", fg="white", relief="flat")
        self.start_button.pack(pady=20)

        self.calibrate_button = tk.Button(frame, text="Calibrar Cámara", command=self.start_calibration, font=("Arial", 16), bg="#007bff", fg="white", relief="flat")
        self.calibrate_button.pack(pady=10)

    def start_game(self):
        global num_jugadores_config
        try:
            player_count = int(self.player_count_entry.get())
            game_minutes = int(self.game_minutes_entry.get())

            if not (1 <= player_count <= 6):
                messagebox.showerror("Error", "El número de jugadores debe estar entre 1 y 6.")
                return
            if game_minutes <= 0:
                messagebox.showerror("Error", "Los minutos de juego deben ser un número positivo.")
                return
            
            if not os.path.exists('posiciones_bolos.json'):
                messagebox.showerror("Error de Calibración", "No se ha encontrado el archivo de calibración 'posiciones_bolos.json'. Por favor, calibra la cámara antes de iniciar el juego.")
                return

            num_jugadores_config = player_count
            self.master.destroy()
            game_window = BowlingScorecard(player_count, game_minutes)
            game_window.mainloop()
        except ValueError:
            messagebox.showerror("Error", "Por favor, ingresa números válidos para jugadores y minutos.")
        except Exception as e:
            messagebox.showerror("Error", f"Ocurrió un error al iniciar el juego: {e}")
            print(f"Error al iniciar el juego: {e}")

    def start_calibration(self):
        self.withdraw()
        try:
            import subprocess
            # Asegúrate de que 'calibrar.py' esté en el mismo directorio o especifica la ruta completa
            subprocess.run([sys.executable, "calibrar.py"]) # Usa sys.executable para asegurar que se use el mismo intérprete
            messagebox.showinfo("Calibración", "Calibración completada o cerrada.")
        except FileNotFoundError:
            messagebox.showerror("Error", "El script 'calibrar.py' no se encontró. Asegúrate de que está en la misma carpeta.")
            print("Error: 'calibrar.py' no encontrado.")
        except Exception as e:
            messagebox.showerror("Error", f"Ocurrió un error durante la calibración: {e}")
            print(f"Error durante la calibración: {e}")
        finally:
            self.deiconify()


if __name__ == "__main__":
    # Inicializar archivos JSON si no existen
    if not os.path.exists(json_file_path):
        print(f"Creando {json_file_path}...")
        with open(json_file_path, 'w') as f:
            json.dump({f"jugador{i}": {"turnos": [{"tiro1": "", "tiro2": "", "tiro3": ""} for _ in range(10)]} for i in range(1, 7)}, f, indent=4)
    
    if not os.path.exists(nombres_jugadores_file_path):
        print(f"Creando {nombres_jugadores_file_path}...")
        cargar_nombres_jugadores(reiniciar=True, num_players=6)

    root = tk.Tk()
    root.withdraw() # Ocultar la ventana principal de Tkinter
    app = PlayerSetup(root)
    root.mainloop()
