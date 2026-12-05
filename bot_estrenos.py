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
ID_TEMA = 2693

ARCHIVO_CONTROL = "ultimo_envio_estrenos.txt"
ARCHIVO_IDS = "mensajes_estrenos.json"

TOPE_MAX_SEMANA = 5
MIN_RESPALDO = 3

URL_BASE_FA = "https://www.filmaffinity.com/es/cat_new_netflix.html"

PLATAFORMAS_CONFIG = [
    {
        "nombre": "NETFLIX",
        "color": "🟥",
        "claves": ["netflix"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_netflix.html"
    },
    {
        "nombre": "DISNEY+",
        "color": "🟦",
        "claves": ["disney"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_disney_plus.html"
    },
    {
        "nombre": "MAX",
        "color": "🟪",
        "claves": ["max", "hbo"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_max.html"
    },
    {
        "nombre": "PRIME VIDEO",
        "color": "🟦",
        "claves": ["amazon", "prime"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_amazon.html"
    },
    {
        "nombre": "MOVISTAR PLUS+",
        "color": "🟩",
        "claves": ["movistar"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_movistar_plus.html"
    },
    {
        "nombre": "APPLE TV+",
        "color": "⬛",
        "claves": ["apple"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_apple_tv_plus.html"
    },
    {
        "nombre": "SKYSHOWTIME",
        "color": "🟨",
        "claves": ["skyshowtime"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_skyshowtime.html"
    },
    {
        "nombre": "FILMIN",
        "color": "🟫",
        "claves": ["filmin"],
        "fallback": "https://www.filmaffinity.com/es/cat_new_filmin.html"
    }
]

MESES_ES = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4,
    "may": 5, "jun": 6, "jul": 7, "ago": 8,
    "sep": 9, "oct": 10, "nov": 11, "dic": 12
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0",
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
        print("No hay mensajes anteriores para borrar.")
        return

    print(f"Borrando {len(ids_a_borrar)} mensajes anteriores...")
    url_del = f"https://api.telegram.org/bot{TOKEN}/deleteMessages"
    for i in range(0, len(ids_a_borrar), 100):
        bloque = ids_a_borrar[i:i + 100]
        try:
            requests.post(
                url_del,
                json={"chat_id": CHAT_ID, "message_ids": bloque},
                timeout=10
            )
        except Exception as e:
            print(f"Error al borrar: {e}")

    guardar_ids_anteriores([])


def descubrir_urls_plataformas():
    urls_detectadas = {}
    try:
        r = requests.get(URL_BASE_FA, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                texto = a.get_text(" ", strip=True).lower()
                if "cat_new_" in href:
                    if href.startswith("http"):
                        full_url = href
                    elif href.startswith("/"):
                        full_url = "https://www.filmaffinity.com" + href
                    else:
                        full_url = "https://www.filmaffinity.com/es/" + href
                    urls_detectadas[texto + " " + full_url.lower()] = full_url
    except Exception as e:
        print(f"Aviso menu FA: {e}")

    resultado = []
    for plat in PLATAFORMAS_CONFIG:
        url_final = plat["fallback"]
        for clave in plat["claves"]:
            for clave_menu, url_menu in urls_detectadas.items():
                if clave in clave_menu:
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


def es_estreno_de_esta_semana(texto_bloque, ahora_espana):
    t = texto_bloque.lower()
    if "hoy" in t or "ayer" in t:
        return True

    m = re.search(
        r"\b(\d{1,2})\s+(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\.?\b",
        t
    )
    if not m:
        return False

    dia = int(m.group(1))
    mes = MESES_ES[m.group(2)]
    anio = ahora_espana.year
    if mes == 12 and ahora_espana.month == 1:
        anio -= 1

    try:
        fecha_estreno = datetime(
            anio, mes, dia, tzinfo=ZoneInfo("Europe/Madrid")
        )
        diferencia = (ahora_espana.date() - fecha_estreno.date()).days
        return -2 <= diferencia <= 7
    except ValueError:
        return False


def es_caratula_valida(url_img):
    if not url_img or not url_img.startswith("http"):
        return False
    if "noimg" in url_img.lower():
        return False
    return True


def buscar_poster_espana(url_ficha):
    m_id = re.search(r"film(\d+)\.html", url_ficha)
    if not m_id:
        return None
    id_film = m_id.group(1)
    url_gal = f"https://www.filmaffinity.com/es/movieimage.php?idfilm={id_film}"

    try:
        r = requests.get(url_gal, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        for bloque in soup.select(".movie-img-wrapper, .poster-item, figure, div"):
            txt = bloque.get_text(" ", strip=True).lower()
            img = bloque.find("img")
            if not img:
                continue
            alt = (img.get("alt", "") + " " + img.get("title", "")).lower()
            if ("españa" in txt or "españa" in alt) and len(txt) < 120:
                link_hd = bloque.find(
                    "a", href=re.compile(r"pics\.filmaffinity\.com")
                )
                if link_hd:
                    url_hd = link_hd.get("href", "").strip()
                    if es_caratula_valida(url_hd):
                        return url_hd
                src = (img.get("src") or img.get("data-src") or "").strip()
                if "pics.filmaffinity.com" in src and es_caratula_valida(src):
                    return re.sub(
                        r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src
                    )
    except Exception:
        pass
    return None


def extraer_generos(soup):
    generos = []
    for a in soup.select('span[itemprop="genre"] a, dd.card-genres a'):
        g = " ".join(a.get_text(" ", strip=True).split())
        if g and g not in generos:
            generos.append(g)
        if len(generos) >= 2:
            break

    if not generos:
        for dt in soup.select("dl.movie-info dt"):
            if "género" in dt.get_text(strip=True).lower():
                dd = dt.find_next_sibling("dd")
                if dd:
                    for a in dd.find_all("a"):
                        g = " ".join(a.get_text(" ", strip=True).split())
                        if g and g not in generos:
                            generos.append(g)
                        if len(generos) >= 2:
                            break
                break

    return " · ".join(generos)


def obtener_detalles_ficha(url_ficha):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return "", None, "", "", "Película", ""
        soup = BeautifulSoup(r.text, "html.parser")

        titulo_raw = ""
        span_nom = soup.select_one('#main-title span[itemprop="name"]')
        if span_nom:
            titulo_raw = " ".join(span_nom.get_text(" ", strip=True).split())
        if not titulo_raw:
            h1_tit = soup.select_one("#main-title")
            if h1_tit:
                t_raw = " ".join(h1_tit.get_text(" ", strip=True).split())
                titulo_raw = re.sub(
                    r"\s*\((19\vert{}20)\d{2}\)\s*$", "", t_raw
                ).strip()

        es_serie = False
        if re.search(r"\((serie de tv\vert{}miniserie\vert{}tv series)\)", titulo_raw, re.I):
            es_serie = True
        else:
            info_txt = soup.select_one("dl.movie-info")
            if info_txt and re.search(
                r"\b(serie de tv|miniserie)\b", info_txt.get_text(), re.I
            ):
                es_serie = True

        titulo_real = re.sub(
            r"\s*\((serie de tv\vert{}miniserie\vert{}tv series)\)\s*",
            "",
            titulo_raw,
            flags=re.I
        ).strip()
        tipo = "Serie" if es_serie else "Película"

        anio = ""
        dd_anio = soup.select_one('dd[itemprop="datePublished"]')
        if dd_anio:
            m = re.search(r"\b(19|20)\d{2}\b", dd_anio.get_text(strip=True))
            if m:
                anio = m.group(0)
        if not anio:
            h1 = soup.select_one("#main-title")
            if h1:
                m = re.search(r"\b(19|20)\d{2}\b", h1.get_text(" ", strip=True))
                if m:
                    anio = m.group(0)

        nota = ""
        nota_el = soup.select_one('#movie-rat-avg, span[itemprop="ratingValue"]')
        if nota_el:
            t_nota = nota_el.get_text(strip=True)
            if re.match(r"^\d+([.,]\d+)?$", t_nota):
                nota = t_nota.replace(".", ",")

        generos = extraer_generos(soup)
        caratula = buscar_poster_espana(url_ficha)

        if not es_caratula_valida(caratula):
            link_p = soup.select_one("#movie-main-image-container a.lightbox")
            if link_p:
                url_p = link_p.get("href", "").strip()
                if es_caratula_valida(url_p):
                    caratula = url_p

        if not es_caratula_valida(caratula):
            img_tag = soup.select_one("#movie-main-image-container img")
            if img_tag:
                src = (
                    img_tag.get("src") or img_tag.get("data-src") or ""
                ).strip()
                if es_caratula_valida(src):
                    caratula = re.sub(
                        r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src
                    )

        if not es_caratula_valida(caratula):
            caratula = None

        return titulo_real, caratula, anio, nota, tipo, generos
    except Exception as e:
        print(f"Error ficha {url_ficha}: {e}")
        return "", None, "", "", "Película", ""


def extraer_destacados_plataforma(url_plataforma, ahora_espana):
    try:
        r = requests.get(url_plataforma, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"Error HTTP {r.status_code} en {url_plataforma}")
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

            titulo_limpio = re.sub(
                r"\s*\((19\vert{}20)\d{2}\)\s*$", "", titulo
            ).strip()

            cont = a.find_parent(["div", "li", "article"])
            texto_cont = cont.get_text(" ", strip=True) if cont else ""
            anio_card = ""
            if texto_cont:
                m_c = re.search(r"\b(19|20)\d{2}\b", texto_cont)
                if m_c:
                    anio_card = m_c.group(0)

            es_semana = es_estreno_de_esta_semana(texto_cont, ahora_espana)

            candidatos.append({
                "titulo": titulo_limpio,
                "url": href,
                "anio_card": anio_card,
                "es_semana": es_semana
            })

            if len(candidatos) >= 15:
                break

        de_esta_semana = [c for c in candidatos if c["es_semana"]]
        pool = de_esta_semana if de_esta_semana else candidatos
        limite_objetivo = TOPE_MAX_SEMANA if de_esta_semana else MIN_RESPALDO

        resultados = []
        for cand in pool:
            if len(resultados) >= limite_objetivo:
                break

            tit_real, car_es, anio_f, nota, tipo, generos = (
                obtener_detalles_ficha(cand["url"])
            )

            # Obviar estrenos sin carátula válida
            if not car_es:
                print(f"Omitido sin caratula: {cand['titulo']}")
                continue

            nombre_pelicula = tit_real or cand["titulo"]
            nombre_pelicula = re.sub(
                r"\s*\((serie de tv\vert{}miniserie\vert{}tv series)\)\s*",
                "",
                nombre_pelicula,
                flags=re.I
            ).strip()
            anio_fin = anio_f or cand["anio_card"]
            tit_anio = (
                f"{nombre_pelicula} ({anio_fin})"
                if anio_fin else nombre_pelicula
            )

            resultados.append({
                "titulo": tit_anio,
                "url": cand["url"],
                "caratula": car_es,
                "nota": nota,
                "tipo":
        
