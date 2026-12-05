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
    # Exigir "estrenos" EN PLURAL (descarta "fecha de estreno" de una sola serie)
    if "estrenos" not in t:
        return False
    plataformas_en_titulo = sum(1 for p in ["netflix", "disney", "prime", "max", "movistar", "apple", "skyshowtime", "filmin"] if p in t)
    return plataformas_en_titulo >= 2 or "streaming" in t or "fin de semana" in t

def obtener_articulo_mas_reciente():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9"
    }

    # 1. Buscar en el RSS oficial de Espinof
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

    # 2. Buscar en etiquetas y buscador de Espinof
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

def extraer_estrenos_articulo(url_articulo):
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

    estrenos_por_app = {}
    app_actual = None

    for el in cuerpo.find_all(["h2", "h3", "h4", "li", "p"]):
        texto = " ".join(el.get_text(" ", strip=True).split())
        if not texto or len(texto) < 3:
            continue

        texto_low = normalizar_nombre(texto)

        # Detectar encabezado de plataforma
        es_cabecera = el.name in ["h2", "h3", "h4"] or (el.name == "p" and len(texto) <= 45 and el.find(["strong", "b"]))
        if es_cabecera and len(texto) <= 55:
            if any(p in texto_low for p in ORDEN_PLATAFORMAS):
                nombre_limpio = re.sub(r"^(todos\s+los\s+)?estrenos\s+(en|de)\s+", "", texto, flags=re.I).strip().upper()
                app_actual = nombre_limpio
                if app_actual not in estrenos_por_app:
                    estrenos_por_app[app_actual] = []
                continue
            elif el.name in ["h2"] and "estreno" not in texto_low and "todos los" not in texto_low:
                app_actual = None

        if not app_actual:
            continue

        # Caso A: Elementos de lista <li>
        if el.name == "li" and len(texto) < 220:
            titulo_limpio = texto.split(":")[0].strip() if ":" in texto and 3 < len(texto.split(":")[0]) <= 75 else texto
            if titulo_limpio not in estrenos_por_app[app_actual]:
                estrenos_por_app[app_actual].append(titulo_limpio)

        # Caso B: Subtítulos h3/h4 de cada título dentro de una plataforma
        elif el.name in ["h3", "h4"] and 2 < len(texto) <= 85:
            if texto not in estrenos_por_app[app_actual]:
                estrenos_por_app[app_actual].append(texto)

        # Caso C: Párrafo con título en negrita al principio
        elif el.name == "p":
            negrita = el.find(["strong", "b"])
            if negrita:
                tit_neg = " ".join(negrita.get_text(" ", strip=True).split()).rstrip(":.-")
                if 2 < len(tit_neg) <= 75 and normalizar_nombre(tit_neg) not in ORDEN_PLATAFORMAS:
                    if tit_neg not in estrenos_por_app[app_actual]:
                        estrenos_por_app[app_actual].append(tit_neg)

    return {k: v for k, v in estrenos_por_app.items() if v}

def _post_telegram(texto):
    url_api = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": int(ID_TEMA),
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    r = requests.post(url_api, json=payload, timeout=10)
    if r.status_code != 200:
        print(f"❌ ERROR TELEGRAM [{r.status_code}]: {r.text}")
    r.raise_for_status()

    datos = r.json()
    if datos.get("ok"):
        apuntar_id_mensaje(datos["result"]["message_id"])

def enviar_estrenos_telegram(estrenos_por_app, url_articulo, ahora):
    fecha_str = ahora.strftime("%d/%m/%Y")
    cabecera = (
        f"🍿 <b>ESTRENOS DEL FIN DE SEMANA</b> 🎬\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📆 Semana del {fecha_str}\n\n"
    )
    pie = (
        f"\n━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <a href='{url_articulo}'>Ver sinopsis y detalles completos</a>\n"
        f"⭐ <b>Butaca VIP</b>"
    )

    apps_ordenadas = sorted(estrenos_por_app.keys(), key=obtener_prioridad_plataforma)

    secciones = []
    for app in apps_ordenadas:
        titulos = estrenos_por_app[app]
        color = obtener_color_plataforma(app)
        lista_txt = "\n".join([f"  • {t}" for t in titulos[:15]])
        secciones.append(f"{color} <b>{app}</b>\n{lista_txt}")

    bloques = []
    actual = ""
    for sec in secciones:
        if len(actual) + len(sec) + len(cabecera) + len(pie) > 3800:
            bloques.append(actual.strip())
            actual = sec + "\n\n"
        else:
            actual += sec + "\n\n"
    if actual.strip():
        bloques.append(actual.strip())

    total = len(bloques)
    for i, bloque in enumerate(bloques, start=1):
        sub = f"<i>(Parte {i} de {total})</i>\n\n" if total > 1 else ""
        _post_telegram(cabecera + sub + bloque + pie)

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

    print(f"Extrayendo estrenos desde: {titulo_art} ({url_art})")
    estrenos = extraer_estrenos_articulo(url_art)

    if estrenos:
        limpiar_estrenos_anteriores()
        enviar_estrenos_telegram(estrenos, url_art, ahora_espana)
        with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
            f.write(url_art)
        print("¡Estrenos publicados con éxito en el tema 2693!")
    else:
        print("No se pudieron extraer plataformas del artículo.")
        
