import os
import re
import sys
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# ID exacto de tu tema sacado de tu enlace (https://t.me/c/3017550533/119)
ID_TEMA = 119

URL_MARCA = "https://www.marca.com/programacion-tv.html"
ARCHIVO_CONTROL = "ultimo_envio.txt"

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", 
         "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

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
    return "🏆"

def ya_enviado_hoy(fecha_str):
    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            return f.read().strip() == fecha_str
    return False

def registrar_envio_hoy(fecha_str):
    with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
        f.write(fecha_str)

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
        enviar_agenda_telegram(eventos_hoy, ahora_espana)
        registrar_envio_hoy(fecha_control)
        print("¡Envío completado con éxito!")
    else:
        print("Todavía no está publicada la agenda del día de hoy.")
             
