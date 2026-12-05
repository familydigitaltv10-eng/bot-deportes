import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
THREAD_ID = 2686  # Tema Agenda Deportiva

ARCHIVO_CONTROL = "ultimo_envio.txt"
ARCHIVO_IDS = "ids_deportes.txt"

ZONA_HORARIA = ZoneInfo("Europe/Madrid")
ahora = datetime.now(ZONA_HORARIA)
hoy_str = ahora.strftime("%Y-%m-%d")
fecha_titulo = ahora.strftime("%d/%m/%Y")

# Evitar duplicados si ya se publicó hoy
if os.path.exists(ARCHIVO_CONTROL):
    with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
        if f.read().strip() == hoy_str:
            print(f"La cartelera de {hoy_str} ya fue enviada.")
            exit(0)

# Competiciones e iconos
COMPETICIONES = {
    "LALIGA EA SPORTS": "⚽️",
    "CHAMPIONS LEAGUE": "🏆",
    "1ª RFEF": "⚽️",
    "BRASILEIRAO": "🇧🇷",
    "LIGA SAUDÍ": "🇸🇦",
    "NBA": "🏀",
    "EUROLIGA": "🏀",
    "LIGA U": "🏀",
    "ATP": "🎾",
    "PREMIER PADEL": "🎾",
    "LIGA ASOBAL": "🤾‍♂️",
    "NFL": "🏈"
}

URL_MARCA = "https://www.marca.com/programacion-tv.html"
headers = {"User-Agent": "Mozilla/5.0"}
resp = requests.get(URL_MARCA, headers=headers, timeout=20)
resp.encoding = "utf-8"
soup = BeautifulSoup(resp.text, "html.parser")

eventos_por_comp = {comp: [] for comp in COMPETICIONES}

# Rastreo de bloques de programación del día en Marca
for item in soup.select("li, tr, .event-item, .programacion-item"):
    texto = " ".join(item.get_text(" ", strip=True).split())
    hora_match = re.search(r"\b([01]?\d|2[0-3]):[0-5]\d\b", texto)
    if not hora_match:
        continue

    texto_upper = texto.upper()
    for comp in COMPETICIONES:
        if comp in texto_upper and len(texto) < 220:
            hora = hora_match.group(0)
            linea = f"🕒 <b>{hora}</b> | {texto}"
            if linea not in eventos_por_comp[comp]:
                eventos_por_comp[comp].append(linea)
            break

# Construir mensaje con formato visual Butaca VIP
encabezado = (
    f"📺 <b>AGENDA DEPORTIVA — {fecha_titulo}</b>\n"
    f"━━━━━━━━━━━━━━━━━━━━\n\n"
)

secciones = []
for comp, icono in COMPETICIONES.items():
    if eventos_por_comp[comp]:
        bloque_comp = f"{icono} <b>{comp}</b>\n" + "\n".join(eventos_por_comp[comp])
        secciones.append(bloque_comp)

if not secciones:
    print("No se encontraron eventos para hoy todavía.")
    exit(0)

pie = "\n\n━━━━━━━━━━━━━━━━━━━━\n⭐ <b>Butaca VIP</b>"
texto_completo = encabezado + "\n\n".join(secciones) + pie

# Dividir en bloques si supera el límite de 4000 caracteres de Telegram
bloques = []
actual = ""
for parte in texto_completo.split("\n\n"):
    if len(actual) + len(parte) + 2 > 3900:
        bloques.append(actual)
        actual = parte
    else:
        actual = f"{actual}\n\n{parte}".strip() if actual else parte
if actual:
    bloques.append(actual)

# 1. Borrar mensajes de la cartelera del día anterior
if os.path.exists(ARCHIVO_IDS):
    with open(ARCHIVO_IDS, "r", encoding="utf-8") as f:
        ids_antiguos = [x.strip() for x in f if x.strip().isdigit()]
    for msg_id in ids_antiguos:
        requests.post(
            f"https://api.telegram.org/bot{TOKEN}/deleteMessage",
            json={"chat_id": CHAT_ID, "message_id": int(msg_id)}
        )

# 2. Enviar la nueva cartelera al tema 2686 y guardar sus IDs
nuevos_ids = []
for bloque in bloques:
    res = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={
            "chat_id": CHAT_ID,
            "message_thread_id": THREAD_ID,
            "text": bloque,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
    ).json()
    if res.get("ok"):
        nuevos_ids.append(str(res["result"]["message_id"]))

# 3. Guardar control de fecha e IDs enviados
if nuevos_ids:
    with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
        f.write(hoy_str)
    with open(ARCHIVO_IDS, "w", encoding="utf-8") as f:
        f.write("\n".join(nuevos_ids))
    print(f"Cartelera enviada ({len(nuevos_ids)} mensajes).")
    
