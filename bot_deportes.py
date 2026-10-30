import os
import re
import sys
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
URL_MARCA = "https://www.marca.com/programacion-tv.html"
ARCHIVO_CONTROL = "ultimo_envio.txt"

DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

ICONOS_DEPORTE = {
    "fútbol": "⚽", "futbol": "⚽", "laliga": "⚽", "champions": "⚽", "premier": "⚽",
    "baloncesto": "🏀", "basket": "🏀", "nba": "🏀", "acb": "🏀", "euroliga": "🏀",
    "tenis": "🎾", "atp": "🎾", "wta": "🎾",
    "motor": "🏎️", "fórmula 1": "🏎️", "formula 1": "🏎️", "f1": "🏎️", "motogp": "🏍️", "motos": "🏍️",
    "ciclismo": "🚴", "balonmano": "🤾", "golf": "⛳", "boxeo": "🥊", "ufc": "🥊", "mma": "🥊",
    "fútbol sala": "⚽", "rugby": "🏉", "pádel": "🎾", "padel": "🎾", "atletismo": "🏃", "nfl": "🏈"
}

def obtener_icono(texto_deporte):
    texto_limpio = texto_deporte.lower()
    for clave, icono in ICONOS_DEPORTE.items():
        if clave in texto_limpio:
            return icono
    return "🏅"

def ya_enviado_hoy(fecha_str):
    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            return f.read().strip() == fecha_str
    return False

def registrar_envio_hoy(fecha_str):
    with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
        f.write(fecha_str)

def extraer_eventos_de_nodo(contenedor):
    eventos = []
    patron_hora = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
    
    for nodo_hora in contenedor.find_all(string=patron_hora):
        hora = nodo_hora.strip()
        fila = nodo_hora.find_parent(["li", "tr", "article", "div"])
        if not fila:
            continue
            
        textos = [t.strip() for t in fila.stripped_strings if t.strip() and t.strip() != hora]
        if not textos:
            continue

        deporte_comp = textos[0]
        icono = obtener_icono(" ".join(textos))
        
        if len(textos) >= 3:
            evento_principal = " - ".join(textos[1:-1])
            canal = textos[-1]
            formato = (
                f"🕒 <b>{hora}</b> | {icono} {deporte_comp}\n"
                f"🔹 <b>{evento_principal}</b>\n"
                f"📺 <i>{canal}</i>"
            )
        elif len(textos) == 2:
            formato = (
                f"🕒 <b>{hora}</b> | {icono} <b>{textos[0]}</b>\n"
                f"📺 <i>{textos[1]}</i>"
            )
        else:
            formato = f"🕒 <b>{hora}</b> | {icono} {textos[0]}"

        if formato not in eventos:
            eventos.append(formato)
            
    return eventos

def obtener_agenda_si_disponible(ahora):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9",
        "Cache-Control": "no-cache"
    }
    respuesta = requests.get(URL_MARCA, headers=headers, timeout=15)
    respuesta.raise_for_status()
    soup = BeautifulSoup(respuesta.text, "html.parser")

    dia_num = str(ahora.day)
    dia_nombre = DIAS_SEMANA[ahora.weekday()]
    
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

    # Respaldo: extraer el primer bloque diario disponible en la web
    if bloques_dia:
        return extraer_eventos_de_nodo(bloques_dia[0])

    return extraer_eventos_de_nodo(soup)

def enviar_agenda_telegram(eventos, fecha_mostrar):
    cabecera_base = f"📅 <b>AGENDA DEPORTIVA DEL DÍA ({fecha_mostrar})</b>\n🌐 <i>Todos los deportes · Marca TV</i>\n"
    separador = "━━━━━━━━━━━━━━━━━━\n\n"

    bloques = []
    actual = ""
    for ev in eventos:
        if len(actual) + len(ev) + 2 > 3700:
            bloques.append(actual)
            actual = ev + "\n\n"
        else:
            actual += ev + "\n\n"
    if actual.strip():
        bloques.append(actual)

    total = len(bloques)
    for i, bloque in enumerate(bloques, start=1):
        subtitulo = f"📄 <i>Parte {i} de {total}</i>\n" if total > 1 else ""
        mensaje_final = cabecera_base + subtitulo + separador + bloque
        _post_telegram(mensaje_final)

def _post_telegram(texto):
    url_api = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    r = requests.post(url_api, json=payload, timeout=15)
    r.raise_for_status()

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
        print(f"¡Agenda encontrada con {len(eventos_hoy)} eventos! Enviando a Telegram...")
        enviar_agenda_telegram(eventos_hoy, fecha_mostrar)
        registrar_envio_hoy(fecha_control)
        print("Envío completado y registrado.")
    else:
        print("Todavía no está publicada la agenda del día de hoy.")
      
