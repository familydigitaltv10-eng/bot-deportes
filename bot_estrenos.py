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

# Máximo de 3 estrenos destacados por plataforma
MAX_POR_PLATAFORMA = 3

URL_BASE_FA = "https://www.filmaffinity.com/es/cat_new_netflix.html"

# Orden exacto + color corporativo + palabras clave para localizar su URL real en FilmAffinity España
PLATAFORMAS_CONFIG = [
    {"nombre": "NETFLIX",        "color": "🟥", "claves": ["netflix"],         "fallback": "https://www.filmaffinity.com/es/cat_new_netflix.html"},
    {"nombre": "DISNEY+",        "color": "🟦", "claves": ["disney"],          "fallback": "https://www.filmaffinity.com/es/cat_new_disney_plus.html"},
    {"nombre": "MAX",            "color": "🟪", "claves": ["max", "hbo"],      "fallback": "https://www.filmaffinity.com/es/cat_new_max.html"},
    {"nombre": "PRIME VIDEO",    "color": "🟦", "claves": ["amazon", "prime"], "fallback": "https://www.filmaffinity.com/es/cat_new_amazon.html"},
    {"nombre": "MOVISTAR PLUS+", "color": "🟩", "claves": ["movistar"],        "fallback": "https://www.filmaffinity.com/es/cat_new_movistar_plus.html"},
    {"nombre": "APPLE TV+",      "color": "⬛", "claves": ["apple"],           "fallback": "https://www.filmaffinity.com/es/cat_new_apple_tv_plus.html"},
    {"nombre": "SKYSHOWTIME",    "color": "🟨", "claves": ["skyshowtime"],     "fallback": "https://www.filmaffinity.com/es/cat_new_skyshowtime.html"},
    {"nombre": "FILMIN",         "color": "🟫", "claves": ["filmin"],          "fallback": "https://www.filmaffinity.com/es/cat_new_filmin.html"},
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9",
    "Referer": "https://www.filmaffinity.com/es/"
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

def descubrir_urls_plataformas():
    """Lee el menú real de FilmAffinity España para obtener las URLs exactas de novedades de cada plataforma."""
    urls_detectadas = {}
    try:
        r = requests.get(URL_BASE_FA, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                texto = a.get_text(" ", strip=True).lower()
                if "cat_new_" in href or "category.php" in href:
                    full_url = href if href.startswith("http") else "https://www.filmaffinity.com" + (href if href.startswith("/") else "/es/" + href)
                    urls_detectadas[texto + " " + full_url.lower()] = full_url
    except Exception as e:
        print(f"Aviso descubriendo menú de FilmAffinity: {e}")

    resultado = []
    for plat in PLATAFORMAS_CONFIG:
        url_final = plat["fallback"]
        for clave in plat["claves"]:
            for clave_menu, url_menu in urls_detectadas.items():
                if clave in clave_menu and "cat_new_" in url_menu:
                    url_final = url_menu
                    break
            if url_final != plat["fallback"]:
                break
        resultado.append({
            "nombre": plat["nombre"],
            "color": plat["color"],
            "url": url_final
        })
    return resultado

def buscar_poster_espana(url_ficha):
    """Busca en la galería de imágenes de FilmAffinity el cartel oficial estrenado en España."""
    m_id = re.search(r"film(\d+)\.html", url_ficha)
    if not m_id:
        return None
    id_film = m_id.group(1)
    url_galeria = f"https://www.filmaffinity.com/es/movieimage.php?idfilm={id_film}"

    try:
        r = requests.get(url_galeria, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        for bloque in soup.select(".movie-img-wrapper, .poster-item, figure, div"):
            texto_bloque = bloque.get_text(" ", strip=True).lower()
            img = bloque.find("img")
            if not img:
                continue
            alt_title = (img.get("alt", "") + " " + img.get("title", "")).lower()
            if ("españa" in texto_bloque or "españa" in alt_title) and len(texto_bloque) < 120:
                link_hd = bloque.find("a", href=re.compile(r"pics\.filmaffinity\.com"))
                if link_hd and link_hd.get("href", "").startswith("http"):
                    return link_hd["href"].strip()
                src = (img.get("src") or img.get("data-src") or "").strip()
                if "pics.filmaffinity.com" in src:
                    return re.sub(r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src)
    except Exception:
        pass

    return None

def obtener_detalles_ficha(url_ficha):
    """Entra en la ficha española de FilmAffinity para obtener año, cartel de España, nota media y votos."""
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return None, "", "", 0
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

        # Calificación media oficial de FilmAffinity (ej. "7,4")
        nota = ""
        nota_el = soup.select_one('#movie-rat-avg, span[itemprop="ratingValue"]')
        if nota_el:
            texto_nota = nota_el.get_text(strip=True)
            if re.match(r"^\d+([.,]\d+)?$", texto_nota):
                nota = texto_nota.replace(".", ",")

        # Votos (relevancia)
        votos = 0
        votos_el = soup.select_one('#movie-count-rat span[itemprop="ratingCount"], #movie-count-rat')
        if votos_el:
            digitos = re.sub(r"\D", "", votos_el.get_text())
            if digitos:
                votos = int(digitos)

        # 1. Intentar primero el cartel específico de España en la galería
        caratula = buscar_poster_espana(url_ficha)

        # 2. Si no existe cartel alternativo de España, coger el cartel principal de la ficha española
        if not caratula:
            link_poster = soup.select_one("#movie-main-image-container a.lightbox, #movie-main-image-container a[href*='pics.filmaffinity.com']")
            if link_poster and link_poster.get("href", "").startswith("http"):
                caratula = link_poster["href"].strip()

        if not caratula:
            img_tag = soup.select_one("#movie-main-image-container img")
            if img_tag:
                src = (img_tag.get("src") or img_tag.get("data-src") or "").strip()
                if src.startswith("http"):
                    caratula = re.sub(r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src)

        return caratula, anio, nota, votos
    except Exception as e:
        print(f"⚠️ Error leyendo ficha {url_ficha}: {e}")
        return None, "", "", 0

def extraer_destacados_plataforma(url_plataforma, anio_actual, limite=3):
    """Extrae los estrenos recientes más destacados buscando enlaces directos de fichas en la página."""
    try:
        r = requests.get(url_plataforma, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"⚠️ No se pudo abrir {url_plataforma} (HTTP {r.status_code})")
            return []
        soup = BeautifulSoup(r.text, "html.parser")

        candidatos = []
        vistos = set()

        for a in soup.select('a[href*="/es/film"]'):
            titulo = " ".join(a.get_text(" ", strip=True).split())
            if not titulo or len(titulo) < 2:
                continue

            href = a.get("href", "").strip()
            if not href.startswith("http"):
                href = "https://www.filmaffinity.com" + href

            if href in vistos:
                continue
            vistos.add(href)

            titulo_limpio = re.sub(r"\s*\((19\vert{}20)\d{2}\)\s*$", "", titulo).strip()

            contenedor = a.find_parent(["div", "li", "article"])
            anio_card = ""
            if contenedor:
                m_card = re.search(r"\b(19|20)\d{2}\b", contenedor.get_text(" ", strip=True))
                if m_card:
                    anio_card = m_card.group(0)

            candidatos.append({
                "titulo": titulo_limpio,
                "url": href,
                "anio_card": anio_card
            })

            if len(candidatos) >= 10:
                break

        if not candidatos:
            print(f"⚠️ 0 enlaces de fichas encontrados en {url_plataforma}")
            return []

        detallados = []
        for idx, cand in enumerate(candidatos):
            caratula_es, anio_ficha, nota, votos = obtener_detalles_ficha(cand["url"])
            anio_final = anio_ficha or cand["anio_card"]
            anio_num = int(anio_final) if anio_final.isdigit() else anio_actual
            es_reciente = anio_num >= (anio_actual - 1)

            titulo_con_anio = f"{cand['titulo']} ({anio_final})" if anio_final else cand["titulo"]
            detallados.append({
                "titulo": titulo_con_anio,
                "url": cand["url"],
                "caratula": caratula_es,
                "nota": nota,
                "es_reciente": es_reciente,
                "votos": votos,
                "pos": idx
            })
            time.sleep(0.4)

        recientes = [d for d in detallados if d["es_reciente"]]
        pool = recientes if recientes else detallados
        pool.sort(key=lambda x: (-x["votos"], x["pos"]))

        return pool[:limite]
    except Exception as e:
        print(f"⚠️ Error extrayendo {url_plataforma}: {e}")
        return []

def enviar_tarjeta_telegram(plataforma, color, item):
    bloque_nota = f"⭐ <b>{item['nota']}</b>
                                 
