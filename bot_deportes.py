import os
import re
import sys
import json
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Nuevo ID de tu tema Agenda Deportiva (https://t.me/c/3017550533/2686)
ID_TEMA = 2686

URL_MARCA = "https://www.marca.com/programacion-tv.html"
ARCHIVO_CONTROL = "ultimo_envio.txt"
ARCHIVO_IDS_SEMANA = "mensajes_semana.json"

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", 
         "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

ICONOS_DEPORTE = {
    # 1. Específicos primero (para que no los capture "fútbol" o "tenis")
    "fútbol sala": "👟", "futbol sala": "👟", "futsal": "👟",
    "fútbol playa": "🏖️", "futbol playa": "🏖️",
    "tenis de mesa": "🏓", "ping pong": "🏓",
    "pádel": "🎾", "padel": "🎾", "premier padel": "🎾",
    "waterpolo": "🤽",
    "vóley playa": "🏐", "voley playa": "🏐",

    # 2. Deportes acuáticos e invierno
    "natación": "🏊", "natacion": "🏊", "saltos": "🏊", "sincronizada": "🏊",
    "esquí": "⛷️", "esqui": "⛷️", "alpino": "⛷️", "fondo": "⛷️",
    "snowboard": "🏂",
    "patinaje": "⛸️", "hielo": "🏒", "hockey": "🏒", "hockey hierba": "🏑",

    # 3. Deportes principales
    "fútbol": "⚽", "futbol": "⚽", "laliga": "⚽", "champions": "⚽", "premier": "⚽",
    "baloncesto": "🏀", "basket": "🏀", "nba": "🏀", "acb": "🏀", "euroliga": "🏀",
    "tenis": "🎾", "atp": "🎾", "wta": "🎾", "davis": "🎾",
    "balonmano": "🤾", "asobal": "🤾",
    "voleibol": "🏐", "voley": "🏐", "superliga": "🏐",
    "fórmula 1": "🏎️", "formula 1": "🏎️", "f1": "🏎️", "automovilismo": "🏎️", "rally": "🏎️",
    "motogp": "🏍️", "motos": "🏍️", "motociclismo": "🏍️", "superbikes": "🏍️", "motor": "🏎️",
    "ciclismo": "🚴", "vuelta": "🚴", "tour": "🚴", "giro": "🚴",
    "golf": "⛳", "pga": "⛳", "liv": "⛳",
    "boxeo": "🥊", "ufc": "🥊", "mma": "🥊", "artes marciales": "🥋", "judo": "🥋", "karate": "🥋", "taekwondo": "🥋",
    "rugby": "🏉", "seis naciones": "🏉",
    "nfl": "🏈", "fútbol americano": "🏈", "futbol americano": "🏈",
    "béisbol": "⚾", "beisbol": "⚾", "mlb": "⚾",
    "atletismo": "🏃", "maratón": "🏃", "maraton": "🏃",
    "gimnasia": "🤸", "halterofilia": "🏋️", "remo": "🚣", "piragüismo": "🛶", "vela": "⛵",
    "hípica": "🏇", "hipica": "🏇", "esgrima": "🤺", "tiro con arco": "🏹", "bádminton": "🏸", "badminton": "🏸", "billar": "🎱", "dardos": "🎯"
}

def obtener_icono(texto_deporte):
    texto_limpio = texto_deporte.lower()
    for clave, icono in ICONOS_DEPORTE.items():
        if clave in texto_limpio:
            return icono
    return "🏆"

def ya_enviado_hoy(fecha_str):
    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            return f.read().strip() == fecha_str
    return False

def registrar_envio_hoy(fecha_str):
    with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
        f.write(fecha_str)

# --- FUNCIONES PARA GUARDAR Y BORRAR A DIARIO LA CARTELERA ANTERIOR ---
def cargar_ids_anteriores():
    if os.path.exists(ARCHIVO_IDS_SEMANA):
        try:
            with open(ARCHIVO_IDS_SEMANA, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def guardar_ids_anteriores(lista_ids):
    with open(ARCHIVO_IDS_SEMANA, "w", encoding="utf-8") as f:
        json.dump(lista_ids, f)

def apuntar_id_mensaje(nuevo_id):
    ids = cargar_ids_anteriores()
    if nuevo_id not in ids:
        ids.append(nuevo_id)
        guardar_ids_anteriores(ids)

def limpiar_cartelera_anterior():
    ids_a_borrar = cargar_ids_anteriores()
    if not ids_a_borrar:
        print("No hay mensajes anteriores en la lista para borrar.")
        return

    print(f"🧹 Borrando {len(ids_a_borrar)} mensajes de la cartelera anterior...")
    url_delete = f"https://api.telegram.org/bot{TOKEN}/deleteMessages"

    for i in range(0, len(ids_a_borrar), 100):
        bloque = ids_a_borrar[i:i + 100]
        try:
            r = requests.post(url_delete, json={
                "chat_id": CHAT_ID,
                "message_ids": bloque
            }, timeout=10)
            print(f"Resultado de borrado del bloque: {r.text}")
        except Exception as e:
            print(f"⚠️ Error al intentar borrar bloque de mensajes: {e}")

    # Vaciamos la lista para guardar los mensajes nuevos de hoy
    guardar_ids_anteriores([])
# ----------------------------------------------------------------------

def encontrar_fila_completa(nodo_hora):
    fila_lista = nodo_hora.find_parent(["li", "tr", "article"])
    if fila_lista:
        partes = [t.strip() for t in fila_lista.stripped_strings if t.strip()]
        if len(partes) <= 12:
            return partes

    actual = nodo_hora.parent
    mejor = [t.strip() for t in actual.stripped_strings if t.strip()] if actual else []
    
    for _ in range(5):
        if not actual:
            break
        partes = [t.strip() for t in actual.stripped_strings if t.strip()]
        if 3 <= len(partes) <= 10:
            return partes
        if len(partes) > 10:
            break
        mejor = partes
        actual = actual.parent

    return mejor

def extraer_eventos_de_nodo(contenedor):
    eventos = []
    patron_hora = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
    
    for nodo_hora in contenedor.find_all(string=patron_hora):
        hora = nodo_hora.strip()
        partes = encontrar_fila_completa(nodo_hora)
        
        textos = []
        for p in partes:
            if p != hora and p not in textos:
                textos.append(p)
                
        if not textos:
            continue

        deporte = textos[0]
        icono = obtener_icono(" ".join(textos))
        
        if len(textos) >= 4:
            competicion = textos[1]
            partido = " - ".join(textos[2:-1])
            canal = textos[-1]
            formato = (
                f"{icono} {deporte} - {hora}\n"
                f"🏆 {competicion}\n"
                f"🆚 {partido}\n"
                f"🖥 {canal}"
            )
        elif len(textos) == 3:
            partido = textos[1]
            canal = textos[2]
            formato = (
                f"{icono} {deporte} - {hora}\n"
                f"🏆 General\n"
                f"🆚 {partido}\n"
                f"🖥 {canal}"
            )
        elif len(textos) == 2:
            formato = (
                f"{icono} {deporte} - {hora}\n"
                f"🏆 General\n"
                f"🆚 {textos[1]}\n"
                f"🖥 Por confirmar"
            )
        else:
            formato = f"{icono} {deporte} - {hora}"

        if formato not in eventos:
            eventos.append(formato)
            
    return eventos

def obtener_agenda_si_disponible(ahora):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9",
        "Cache-Control": "no-cache"
    }
    respuesta = requests.get(URL_MARCA, headers=headers, timeout=10)
    respuesta.raise_for_status()
    soup = BeautifulSoup(respuesta.text, "html.parser")

    dia_num = str(ahora.day)
    dia_nombre = DIAS_SEMANA[ahora.weekday()].lower()
    
    bloques_dia = soup.select(".auto-items .content-item, .schedule-day, section.day, .dia-programacion")
    
    for bloque in bloques_dia:
        texto_bloque = bloque.get_text(" ", strip=True).lower()
        if dia_nombre in texto_bloque and re.search(rf"\b0?{dia_num}\b", texto_bloque):
            eventos = extraer_eventos_de_nodo(bloque)
            if eventos:
                return eventos

    patron_hoy = re.compile(rf"{dia_nombre}.*\b0?{dia_num}\b", re.I)
    cabecera_hoy = soup.find(["h2", "h3", "h4", "div", "span"], string=patron_hoy)
    if cabecera_hoy:
        contenedor_padre = cabecera_hoy.find_parent(["section", "div", "li"])
        if contenedor_padre:
            eventos = extraer_eventos_de_nodo(contenedor_padre)
            if eventos:
                return eventos

    if bloques_dia:
        return extraer_eventos_de_nodo(bloques_dia[0])

    return extraer_eventos_de_nodo(soup)

def enviar_agenda_telegram(eventos, ahora):
    nombre_dia = DIAS_SEMANA[ahora.weekday()]
    nombre_mes = MESES[ahora.month - 1]
    
    cabecera = (
        f"📺 <b>AGENDA DEPORTIVA</b>\n\n"
        f"📆 {nombre_dia} {ahora.day} de {nombre_mes} de {ahora.year}\n"
        f"🏆 Número total de eventos hoy: {len(eventos)}\n\n"
    )
    pie = "\n\nFuente: MARCA.com"

    bloques = []
    actual = ""
    for ev in eventos:
        bloque_evento = ev + "\n\n"
        if len(actual) + len(bloque_evento) + len(cabecera) + len(pie) > 3800:
            bloques.append(actual.strip())
            actual = bloque_evento
        else:
            actual += bloque_evento
    if actual.strip():
        bloques.append(actual.strip())

    total = len(bloques)
    for i, bloque in enumerate(bloques, start=1):
        subtitulo = f"<i>(Parte {i} de {total})</i>\n\n" if total > 1 else ""
        mensaje_final = cabecera + subtitulo + bloque + pie
        _post_telegram(mensaje_final)

def _post_telegram(texto):
    url_api = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    
    if ID_TEMA and int(ID_TEMA) > 1:
        payload["message_thread_id"] = int(ID_TEMA)

    r = requests.post(url_api, json=payload, timeout=10)
    
    if r.status_code != 200 and "message_thread_id" in payload:
        print(f"⚠️ El ID_TEMA {ID_TEMA} dio error ({r.text}). Enviando al tema General por seguridad...")
        payload.pop("message_thread_id", None)
        r = requests.post(url_api, json=payload, timeout=10)

    if r.status_code != 200:
        print(f"❌ ERROR DE TELEGRAM [Código {r.status_code}]: {r.text}")
    r.raise_for_status()

    # Guardamos el ID del mensaje recién enviado para borrarlo al día siguiente
    datos_respuesta = r.json()
    if datos_respuesta.get("ok"):
        id_enviado = datos_respuesta["result"]["message_id"]
        apuntar_id_mensaje(id_enviado)
        print(f"📝 ID de mensaje registrado para limpieza diaria: {id_enviado}")

if __name__ == "__main__":
    ahora_espana = datetime.now(ZoneInfo("Europe/Madrid"))
    fecha_control = ahora_espana.strftime("%Y-%m-%d")
    fecha_mostrar = ahora_espana.strftime("%d/%m/%Y")

    if ya_enviado_hoy(fecha_control):
        print(f"La programación del {fecha_mostrar} ya fue enviada hoy. Saliendo.")
        sys.exit(0)

    print(f"Rastreando programación para hoy ({fecha_mostrar})...")
    eventos_hoy = obtener_agenda_si_disponible(ahora_espana)

    if eventos_hoy:
        print(f"¡Agenda encontrada con {len(eventos_hoy)} eventos! Preparando envío a Telegram...")
        # 1. Borra todos los mensajes acumulados del día anterior
        limpiar_cartelera_anterior()
        # 2. Envía los nuevos mensajes del día y apunta sus IDs
        enviar_agenda_telegram(eventos_hoy, ahora_espana)
        registrar_envio_hoy(fecha_control)
        print("¡Envío completado con éxito!")
    else:
        print("Todavía no está publicada la agenda del día de hoy.")
         
