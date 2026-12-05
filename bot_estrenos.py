import os
import re
import sys
import json
import time
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Tema Estrenos Fin de Semana (https://t.me/c/3017550533/2693)
ID_TEMA = 2693

ARCHIVO_CONTROL = "ultimo_envio_estrenos.txt"
ARCHIVO_IDS = "mensajes_estrenos.json"

# Número de estrenos más destacados por plataforma (con su carátula oficial)
MAX_POR_PLATAFORMA = 2

# Orden exacto + color corporativo + URL oficial de novedades en FilmAffinity España
PLATAFORMAS_FA = [
    {"nombre": "NETFLIX",        "color": "🟥", "url": "https://www.filmaffinity.com/es/cat_new_netflix.html"},
    {"nombre": "DISNEY+",        "color": "🟦", "url": "https://www.filmaffinity.com/es/cat_new_disney.html"},
    {"nombre": "MAX",            "color": "🟪", "url": "https://www.filmaffinity.com/es/cat_new_hbo.html"},
    {"nombre": "PRIME VIDEO",    "color": "🟦", "url": "https://www.filmaffinity.com/es/cat_new_amazon.html"},
    {"nombre": "MOVISTAR PLUS+", "color": "🟩", "url": "https://www.filmaffinity.com/es/cat_new_movistar.html"},
    {"nombre": "APPLE TV+",      "color": "⬛", "url": "https://www.filmaffinity.com/es/cat_new_apple_tv.html"},
    {"nombre": "SKYSHOWTIME",    "color": "🟨", "url": "https://www.filmaffinity.com/es/cat_new_skyshowtime.html"},
    {"nombre": "FILMIN",         "color": "🟫", "url": "https://www.filmaffinity.com/es/cat_new_filmin.html"},
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9"
}

def cargar_ids_anteriores():
    if os.path.exists(ARCHIVO_IDS):
        try:
            with open(ARCHIVO_IDS, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def guardar_ids_anteriores(lista_ids):
    with open(ARCHIVO_IDS, "w", encoding="utf-8") as f:
        json.dump(lista_ids, f)

def apuntar_id_mensaje(nuevo_id):
    ids = cargar_ids_anteriores()
    if nuevo_id not in ids:
        ids.append(nuevo_id)
        guardar_ids_anteriores(ids)

def limpiar_estrenos_anteriores():
    ids_a_borrar = cargar_ids_anteriores()
    if not ids_a_borrar:
        print("No hay mensajes anteriores de estrenos para borrar.")
        return

    print(f"🧹 Borrando {len(ids_a_borrar)} mensajes de estrenos de la semana anterior...")
    url_delete = f"https://api.telegram.org/bot{TOKEN}/deleteMessages"
    for i in range(0, len(ids_a_borrar), 100):
        bloque = ids_a_borrar[i:i + 100]
        try:
            r = requests.post(url_delete, json={
                "chat_id": CHAT_ID,
                "message_ids": bloque
            }, timeout=10)
            print("Resultado borrado:", r.text)
        except Exception as e:
            print(f"⚠️ Error al borrar mensajes anteriores: {e}")

    guardar_ids_anteriores([])

def obtener_detalles_ficha(url_ficha):
    """Entra en la ficha de FilmAffinity para obtener año, carátula HD y sinopsis."""
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return None, "", ""
        soup = BeautifulSoup(r.text, "html.parser")

        # Año oficial
        anio = ""
        dd_anio = soup.select_one('dd[itemprop="datePublished"]')
        if dd_anio:
            m_anio = re.search(r"\b(19|20)\d{2}\b", dd_anio.get_text(strip=True))
            if m_anio:
                anio = m_anio.group(0)
        if not anio:
            h1 = soup.select_one("#main-title")
            if h1:
                m_anio = re.search(r"\b(19|20)\d{2}\b", h1.get_text(" ", strip=True))
                if m_anio:
                    anio = m_anio.group(0)

        # Carátula grande oficial
        caratula = None
        og_img = soup.find("meta", property="og:image")
        if og_img and og_img.get("content", "").startswith("http"):
            caratula = og_img["content"].strip()
        else:
            img_tag = soup.select_one("#movie-main-image-container img")
            if img_tag:
                caratula = img_tag.get("src") or img_tag.get("data-src")

        # Sinopsis oficial
        sinopsis = ""
        dd_sinopsis = soup.select_one('dd[itemprop="description"]')
        if dd_sinopsis:
            texto = " ".join(dd_sinopsis.get_text(" ", strip=True).split())
            texto = re.sub(r"\(FILMAFFINITY\)\s*$", "", texto, flags=re.I).strip()
            sinopsis = texto if len(texto) <= 280 else texto[:277].rsplit(" ", 1)[0] + "..."

        return caratula, sinopsis, anio
    except Exception as e:
        print(f"⚠️ Error leyendo ficha {url_ficha}: {e}")
        return None, "", ""

def extraer_destacados_plataforma(url_plataforma, limite=2):
    """Extrae los títulos más destacados de la página de novedades de esa plataforma en FilmAffinity."""
    try:
        r = requests.get(url_plataforma, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"⚠️ No se pudo abrir {url_plataforma} (HTTP {r.status_code})")
            return []
        soup = BeautifulSoup(r.text, "html.parser")

        estrenos = []
        vistos = set()

        tarjetas = soup.select(".movie-card, .top-movie, .fa-card")
        for card in tarjetas:
            enlace = card.select_one(".mc-title a, .movie-title a, a[href*='/es/film']")
            if not enlace:
                continue

            titulo = " ".join(enlace.get_text(" ", strip=True).split())
            # Limpiar si el enlace ya traía el año pegado para formatearlo uniforme
            titulo = re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", titulo).strip()

            href = enlace.get("href", "").strip()
            if not href.startswith("http"):
                href = "https://www.filmaffinity.com" + href

            if not titulo or href in vistos:
                continue
            vistos.add(href)

            # Año de respaldo desde la tarjeta por si falla la ficha
            anio_card = ""
            m_card = re.search(r"\b(19|20)\d{2}\b", card.get_text(" ", strip=True))
            if m_card:
                anio_card = m_card.group(0)

            img_mini = card.select_one("img")
            caratula_mini = None
            if img_mini:
                src = img_mini.get("data-src") or img_mini.get("src") or ""
                if src.startswith("http"):
                    caratula_mini = src.replace("-msmall", "-mmed").replace("-mtiny", "-mmed")

            caratula_hd, sinopsis, anio_ficha = obtener_detalles_ficha(href)
            anio_final = anio_ficha or anio_card
            titulo_con_anio = f"{titulo} ({anio_final})" if anio_final else titulo

            estrenos.append({
                "titulo": titulo_con_anio,
                "url": href,
                "caratula": caratula_hd or caratula_mini,
                "sinopsis": sinopsis
            })

            if len(estrenos) >= limite:
                break
            time.sleep(0.5)

        return estrenos
    except Exception as e:
        print(f"⚠️ Error extrayendo {url_plataforma}: {e}")
        return []

def enviar_tarjeta_telegram(plataforma, color, item):
    caption = f"{color} <b>{plataforma}</b>\n🎬 <b>{item['titulo']}</b>\n"
    if item["sinopsis"]:
        caption += f"\n📝 <i>{item['sinopsis']}</i>\n"
    caption += f"\n🔗 <a href='{item['url']}'>Ver ficha en FilmAffinity</a> · ⭐ <b>Butaca VIP</b>"

    if item["caratula"]:
        url_photo = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
        payload = {
            "chat_id": CHAT_ID,
            "message_thread_id": int(ID_TEMA),
            "photo": item["caratula"],
            "caption": caption[:1020],
            "parse_mode": "HTML"
        }
        r = requests.post(url_photo, json=payload, timeout=15)
        if r.status_code == 200 and r.json().get("ok"):
            apuntar_id_mensaje(r.json()["result"]["message_id"])
            return
        else:
            print(f"⚠️ No se pudo enviar carátula de {item['titulo']} ({r.text}), enviando enlace...")

    url_msg = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload_txt = {
        "chat_id": CHAT_ID,
        "message_thread_id": int(ID_TEMA),
        "text": caption,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    r = requests.post(url_msg, json=payload_txt, timeout=10)
    r.raise_for_status()
    if r.json().get("ok"):
        apuntar_id_mensaje(r.json()["result"]["message_id"])

if __name__ == "__main__":
    ahora_espana = datetime.now(ZoneInfo("Europe/Madrid"))
    semana_control = ahora_espana.strftime("%Y-W%W")
    fecha_mostrar = ahora_espana.strftime("%d/%m/%Y")

    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            if f.read().strip() == semana_control:
                print(f"Los estrenos de esta semana ({semana_control}) ya fueron publicados.")
                sys.exit(0)

    print("Consultando estrenos destacados en FilmAffinity España...")
    resultados_totales = []
    for plat in PLATAFORMAS_FA:
        print(f"Buscando en {plat['nombre']}...")
        items = extraer_destacados_plataforma(plat["url"], limite=MAX_POR_PLATAFORMA)
        if items:
            resultados_totales.append((plat["nombre"], plat["color"], items))

    if not resultados_totales:
        print("No se pudieron obtener estrenos de FilmAffinity.")
        sys.exit(0)

    # 1. Borrar todos los mensajes/carátulas de la semana anterior
    limpiar_estrenos_anteriores()

    # 2. Enviar cabecera semanal
    cabecera = (
        f"🍿 <b>ESTRENOS DESTACADOS DE LA SEMANA</b> 🎬\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📆 {fecha_mostrar} · Selección <b>Butaca VIP</b>"
    )
    r_cab = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={
        "chat_id": CHAT_ID,
        "message_thread_id": int(ID_TEMA),
        "text": cabecera,
        "parse_mode": "HTML"
    }, timeout=10)
    if r_cab.status_code == 200 and r_cab.json().get("ok"):
        apuntar_id_mensaje(r_cab.json()["result"]["message_id"])

    # 3. Enviar cada estreno destacado con su carátula, sinopsis y enlace a FilmAffinity
    for nombre_app, color_app, items in resultados_totales:
        for item in items:
            enviar_tarjeta_telegram(nombre_app, color_app, item)
            time.sleep(1.2)

    with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
        f.write(semana_control)

    print("¡Estrenos de FilmAffinity publicados con éxito en el tema 2693!")
    
