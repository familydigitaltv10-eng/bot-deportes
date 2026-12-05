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

URLS_BUSQUEDA = [
    "https://www.espinof.com/tag/estrenos-de-la-semana",
    "https://www.espinof.com/tag/estrenos-en-streaming",
    "https://www.espinof.com/search?q=estrenos+netflix+prime+disney",
    "https://www.espinof.com/categoria/streaming"
]
URL_ESPINOF_RSS = "https://www.espinof.com/feedburner.xml"
ARCHIVO_CONTROL = "ultimo_envio_estrenos.txt"
ARCHIVO_IDS = "mensajes_estrenos.json"

# Máximo de estrenos destacados por plataforma para mantener el canal limpio y visual
MAX_DESTACADOS_POR_APP = 2

COLOR_PLATAFORMA = {
    "netflix": "🟥",
    "disney": "🟦",
    "max": "🟪",
    "prime": "🟦",
    "movistar": "🟩",
    "apple": "⬛",
    "skyshowtime": "🟨",
    "filmin": "🟫",
    "atresplayer": "🟧",
    "rtve": "⬜"
}

ORDEN_PLATAFORMAS = [
    "netflix",
    "disney",
    "max",
    "prime",
    "movistar",
    "apple",
    "skyshowtime",
    "filmin",
    "atresplayer",
    "rtve"
]

def normalizar_nombre(nombre):
    return nombre.lower().replace("hbo", "max").replace("amazon", "prime")

def obtener_color_plataforma(nombre):
    limpio = normalizar_nombre(nombre)
    for clave, color in COLOR_PLATAFORMA.items():
        if clave in limpio:
            return color
    return "▫️"

def obtener_prioridad_plataforma(nombre):
    limpio = normalizar_nombre(nombre)
    for idx, clave in enumerate(ORDEN_PLATAFORMAS):
        if clave in limpio:
            return idx
    return len(ORDEN_PLATAFORMAS)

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

def es_titulo_recopilatorio_streaming(titulo):
    t = normalizar_nombre(titulo)
    if any(excluir in t for excluir in ["estrenos de cine", "podcast", "taquilla"]):
        return False
    if "estrenos" not in t:
        return False
    plataformas_en_titulo = sum(1 for p in ["netflix", "disney", "prime", "max", "movistar", "apple", "skyshowtime", "filmin"] if p in t)
    return plataformas_en_titulo >= 2 or "streaming" in t or "fin de semana" in t

def obtener_articulo_mas_reciente():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9"
    }

    try:
        r_rss = requests.get(URL_ESPINOF_RSS, headers=headers, timeout=15)
        if r_rss.status_code == 200:
            soup_rss = BeautifulSoup(r_rss.text, "html.parser")
            for item in soup_rss.find_all("item"):
                titulo = item.title.get_text(" ", strip=True) if item.title else ""
                link = item.link.next_sibling.strip() if item.link and item.link.next_sibling else ""
                if not link and item.guid:
                    link = item.guid.get_text(strip=True)
                if es_titulo_recopilatorio_streaming(titulo) and link.startswith("http"):
                    return link, titulo
    except Exception as e:
        print(f"Aviso leyendo RSS: {e}")

    for url_pag in URLS_BUSQUEDA:
        try:
            r = requests.get(url_pag, headers=headers, timeout=15)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.select("article a, h2 a, h3 a"):
                href = a.get("href", "").strip()
                titulo = " ".join(a.get_text(" ", strip=True).split())
                if not href.startswith("https://www.espinof.com/"):
                    continue
                if any(x in href for x in ["/categoria/", "/tag/", "/autor/", "/search", "#"]):
                    continue
                if es_titulo_recopilatorio_streaming(titulo):
                    return href, titulo
        except Exception as e:
            print(f"Aviso en {url_pag}: {e}")

    return None, None

def limpiar_titulo_busqueda(titulo):
    # Quita comillas, temporada y paréntesis de fecha para buscar la carátula limpia
    t = re.sub(r"\(.*?\)", "", titulo)
    t = re.sub(r"temporada\s+\d+|t\d+", "", t, flags=re.I)
    t = t.replace("'", "").replace('"', "").replace("«", "").replace("»", "")
    return t.strip()

def buscar_caratula_respaldo(titulo):
    limpio = limpiar_titulo_busqueda(titulo)
    if len(limpio) < 2:
        return None

    # 1. Buscar póster en iTunes Search API (películas y series en alta resolución)
    try:
        r = requests.get(
            "https://itunes.apple.com/search",
            params={"term": limpio, "country": "es", "limit": 1},
            timeout=6
        )
        if r.status_code == 200:
            resultados = r.json().get("results", [])
            if resultados and resultados[0].get("artworkUrl100"):
                return resultados[0]["artworkUrl100"].replace("100x100bb", "600x600bb")
    except Exception:
        pass

    # 2. Buscar póster en TVMaze (series)
    try:
        r = requests.get(
            "https://api.tvmaze.com/singlesearch/shows",
            params={"q": limpio},
            timeout=6
        )
        if r.status_code == 200:
            img = r.json().get("image") or {}
            return img.get("original") or img.get("medium")
    except Exception:
        pass

    return None

def extraer_url_imagen_nodo(nodo):
    img = nodo.find("img") if nodo else None
    if not img:
        return None
    for attr in ["data-src", "data-lazy-src", "src"]:
        val = img.get(attr, "").strip()
        if val.startswith("http") and not val.endswith(".svg") and "avatar" not in val.lower():
            return val
    return None

def extraer_destacados_articulo(url_articulo):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9"
    }
    r = requests.get(url_articulo, headers=headers, timeout=15)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    cuerpo = soup.select_one(".article-content, .post-content, .blob, article")
    if not cuerpo:
        return {}

    destacados_por_app = {}
    app_actual = None
    item_actual = None

    for el in cuerpo.find_all(["h2", "h3", "h4", "p", "figure", "picture", "div", "li"]):
        # Ignorar listas de relleno ("Todos los estrenos...") si ya tenemos destacados en esa app
        if el.name == "li":
            if app_actual and len(destacados_por_app.get(app_actual, [])) == 0:
                texto_li = " ".join(el.get_text(" ", strip=True).split())
                if 3 < len(texto_li) < 160:
                    tit = texto_li.split(":")[0].strip() if ":" in texto_li and len(texto_li.split(":")[0]) <= 70 else texto_li
                    destacados_por_app[app_actual].append({"titulo": tit, "sinopsis": "", "imagen": None})
            continue

        # Capturar imagen si estamos dentro de la ficha de un estreno destacado
        if el.name in ["figure", "picture", "div"] and item_actual and not item_actual["imagen"]:
            img_url = extraer_url_imagen_nodo(el)
            if img_url:
                item_actual["imagen"] = img_url
            continue

        texto = " ".join(el.get_text(" ", strip=True).split())
        if not texto or len(texto) < 3:
            continue

        texto_low = normalizar_nombre(texto)

        # 1. Detectar encabezado de PLATAFORMA
        es_cabecera_app = el.name in ["h2", "h3"] and len(texto) <= 45 and any(p in texto_low for p in ORDEN_PLATAFORMAS)
        if es_cabecera_app:
            nombre_limpio = re.sub(r"^(todos\s+los\s+)?estrenos\s+(en|de)\s+", "", texto, flags=re.I).strip().upper()
            app_actual = nombre_limpio
            item_actual = None
            if app_actual not in destacados_por_app:
                destacados_por_app[app_actual] = []
            continue

        if not app_actual:
            continue

        # Si el artículo pasa a una sección general que no es plataforma, cerramos
        if el.name == "h2" and not any(p in texto_low for p in ORDEN_PLATAFORMAS):
            app_actual = None
            item_actual = None
            continue

        # 2. Detectar TÍTULO DESTACADO (subtítulo h3/h4 dentro de la plataforma)
        if el.name in ["h3", "h4"] and 2 < len(texto) <= 95:
            if "todos los estrenos" in texto_low or "más estrenos" in texto_low:
                item_actual = None
                continue
            if len(destacados_por_app[app_actual]) < MAX_DESTACADOS_POR_APP:
                item_actual = {"titulo": texto, "sinopsis": "", "imagen": None}
                destacados_por_app[app_actual].append(item_actual)
            else:
                item_actual = None
            continue

        # 3. Capturar imagen incrustada dentro de un <p>
        if el.name == "p" and item_actual and not item_actual["imagen"]:
            img_url = extraer_url_imagen_nodo(el)
            if img_url:
                item_actual["imagen"] = img_url

        # 4. Capturar el primer párrafo de sinopsis del estreno destacado
        if el.name == "p" and item_actual and not item_actual["sinopsis"] and len(texto) > 35:
            if not texto_low.startswith(("crítica", "ver en", "en espinof")):
                resumen = texto if len(texto) <= 260 else texto[:257].rsplit(" ", 1)[0] + "..."
                item_actual["sinopsis"] = resumen

    return {k: v[:MAX_DESTACADOS_POR_APP] for k, v in destacados_por_app.items() if v}

def _enviar_tarjeta_estreno(app, item, url_articulo):
    color = obtener_color_plataforma(app)
    titulo = item["titulo"]
    sinopsis = item.get("sinopsis", "")
    imagen = item.get("imagen") or buscar_caratula_respaldo(titulo)

    caption = f"{color} <b>{app}</b>\n🎬 <b>{titulo}</b>\n"
    if sinopsis:
        caption += f"\n📝 <i>{sinopsis}</i>\n"
    caption += f"\n🔗 <a href='{url_articulo}'>Ficha completa</a> · ⭐ <b>Butaca VIP</b>"

    # Si tenemos carátula, enviamos foto con pie de foto (sendPhoto)
    if imagen:
        url_photo = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
        payload = {
            "chat_id": CHAT_ID,
            "message_thread_id": int(ID_TEMA),
            "photo": imagen,
            "caption": caption[:1020],
            "parse_mode": "HTML"
        }
        r = requests.post(url_photo, json=payload, timeout=15)
        if r.status_code == 200 and r.json().get("ok"):
            apuntar_id_mensaje(r.json()["result"]["message_id"])
            return
        else:
            print(f"⚠️ Fallo enviando carátula de '{titulo}' ({r.text}), enviando texto...")

    # Respaldo en texto si no hubiera imagen válida
    url_msg = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload_txt = {
        "chat_id": CHAT_ID,
        "message_thread_id": int(ID_TEMA),
        "text": caption,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    r = requests.post(url_msg, json=payload_txt, timeout=10)
    r.raise_for_status()
    if r.json().get("ok"):
        apuntar_id_mensaje(r.json()["result"]["message_id"])

def publicar_destacados_telegram(destacados_por_app, url_articulo, ahora):
    fecha_str = ahora.strftime("%d/%m/%Y")
    cabecera = (
        f"🍿 <b>ESTRENOS DESTACADOS DEL FIN DE SEMANA</b> 🎬\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📆 Semana del {fecha_str} · Selección <b>Butaca VIP</b>"
    )
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={
        "chat_id": CHAT_ID,
        "message_thread_id": int(ID_TEMA),
        "text": cabecera,
        "parse_mode": "HTML"
    }, timeout=10)
    if r.status_code == 200 and r.json().get("ok"):
        apuntar_id_mensaje(r.json()["result"]["message_id"])

    apps_ordenadas = sorted(destacados_por_app.keys(), key=obtener_prioridad_plataforma)

    for app in apps_ordenadas:
        for item in destacados_por_app[app]:
            _enviar_tarjeta_estreno(app, item, url_articulo)
            time.sleep(1.2)  # Pausa breve para mantener el orden exacto y evitar límites de Telegram

if __name__ == "__main__":
    ahora_espana = datetime.now(ZoneInfo("Europe/Madrid"))
    url_art, titulo_art = obtener_articulo_mas_reciente()

    if not url_art:
        print("No se encontró el artículo semanal de estrenos.")
        sys.exit(0)

    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            if f.read().strip() == url_art:
                print("Este listado semanal de estrenos ya fue publicado.")
                sys.exit(0)

    print(f"Extrayendo estrenos destacados desde: {titulo_art} ({url_art})")
    destacados = extraer_destacados_articulo(url_art)

    if destacados:
        limpiar_estrenos_anteriores()
        publicar_destacados_telegram(destacados, url_art, ahora_espana)
        with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
            f.write(url_art)
        print("¡Estrenos destacados con carátula publicados con éxito en el tema 2693!")
    else:
        print("No se pudieron extraer estrenos destacados del artículo.")
    
