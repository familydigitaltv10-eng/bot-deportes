import os
import re
import time
import urllib.parse
import requests
from datetime import datetime
from bs4 import BeautifulSoup

# Configuración de Telegram desde los Secrets de GitHub
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "-1003017550533")
THREAD_ID = 3129

HISTORIAL_FILE = "recomendados_enviados.txt"
MENSAJES_FILE = "mensajes_mejor_mes.txt"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9"
}

FLIXPATROL_SLUGS = {
    "Netflix": "netflix",
    "Prime Video": "amazon-prime",
    "Max": "hbo",
    "Disney+": "disney",
    "Apple TV+": "apple-tv",
    "SkyShowtime": "skyshowtime"
}

EQUIVALENCIAS_ES = {
    "mobland": "Tierra de mafiosos",
    "the lord of the rings the rings of power": "El Señor de los Anillos: Los Anillos de Poder",
    "the rings of power": "El Señor de los Anillos: Los Anillos de Poder",
    "tulsa king": "Tulsa King",
    "the gentlemen": "The Gentlemen: La serie",
    "outlander blood of my blood": "Outlander: Sangre de mi sangre",
    "the devil s hour": "The Devil's Hour",
    "reacher": "Reacher",
    "blade runner 2099": "Blade Runner 2099",
}

GENEROS_EXCLUIDOS = {
    "documental", "falso documental", "mockumentary", "spin-off",
    "monólogo", "stand-up", "concierto", "reality", "telefilm",
    "mediometraje", "cortometraje", "religión", "biblia",
    "telenovela", "soap opera", "variedades", "animación para adultos"
}

GENEROS_IGNORAR_ETIQUETA = {
    "serie de tv", "miniserie de tv", "película de tv"
}

PAISES_EXCLUIDOS = {
    "india", "china", "corea del sur", "japón", "tailandia",
    "filipinas", "indonesia", "taiwán", "hong kong", "turquía",
    "egipto", "nigeria", "pakistán", "argentina",
    "noruega", "suecia", "dinamarca", "finlandia", "islandia",
    "países bajos", "holanda", "bélgica", "polonia", "rumanía",
    "bangladés", "irak", "irán", "israel", "líbano", "marruecos",
    "colombia", "chile", "perú", "venezuela", "brasil"
}

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]

ORDINALES_TEMP = {
    "primera": "1", "segunda": "2", "tercera": "3", "cuarta": "4",
    "quinta": "5", "sexta": "6", "séptima": "7", "octava": "8",
    "novena": "9", "décima": "10", "undécima": "11", "duodécima": "12"
}


def obtener_mes_objetivo():
    """Devuelve (mes, año) del mes recién terminado."""
    hoy = datetime.now()
    if hoy.month == 1:
        return 12, hoy.year - 1
    return hoy.month - 1, hoy.year


def normalizar_titulo_clave(texto):
    """Normaliza un título para cruzar popularidad con candidatos de FilmAffinity."""
    if not texto:
        return ""
    limpio = re.sub(r"\([^)]*\)", "", texto.lower())
    limpio = re.sub(r"[:\-–—·]+", " ", limpio)
    limpio = re.sub(r"[^a-z0-9áéíóúñü\s]", "", limpio)
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio


def cargar_historial():
    if not os.path.exists(HISTORIAL_FILE):
        return set()
    with open(HISTORIAL_FILE, "r", encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def guardar_historial(ids):
    if not ids:
        return
    with open(HISTORIAL_FILE, "a", encoding="utf-8") as f:
        for fid in ids:
            f.write(f"{fid}\n")


def borrar_mensajes_anteriores():
    """Intenta borrar los mensajes del mes anterior sin detenerse si alguno supera el límite de 48h."""
    if not os.path.exists(MENSAJES_FILE):
        return
    with open(MENSAJES_FILE, "r", encoding="utf-8") as f:
        msg_ids = [line.strip() for line in f if line.strip().isdigit()]

    if not msg_ids:
        return

    print(f"Intentando borrar {len(msg_ids)} mensajes del mes anterior...")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/deleteMessage"
    for mid in msg_ids:
        try:
            r = requests.post(url, json={"chat_id": CHAT_ID, "message_id": int(mid)}, timeout=10)
            if r.status_code == 200:
                print(f"  Borrado msg {mid}: OK")
            else:
                print(f"  [OMITIDO] No se pudo borrar msg {mid} (HTTP {r.status_code})")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [AVISO] Error al borrar msg {mid}: {e}")


def guardar_mensajes_enviados(msg_ids):
    if not msg_ids:
        return
    with open(MENSAJES_FILE, "w", encoding="utf-8") as f:
        for mid in msg_ids:
            if mid:
                f.write(f"{mid}\n")


def extraer_temporada(texto):
    if not texto:
        return ""
    m = re.search(r"(?:temporada|temp\.?|season)\s*(\d{1,2})", texto, re.IGNORECASE)
    if m:
        return f"Temporada {m.group(1)}"
    m_ord_num = re.search(r"\b(\d{1,2})[ªºa\.]?\s*temporada\b", texto, re.IGNORECASE)
    if m_ord_num:
        return f"Temporada {m_ord_num.group(1)}"
    m_t = re.search(r"(?:\b|\()T(\d{1,2})(?:\b|\))", texto)
    if m_t:
        return f"Temporada {m_t.group(1)}"
    m_ord = re.search(
        r"\b(primera|segunda|tercera|cuarta|quinta|sexta|séptima|octava|novena|décima|undécima|duodécima)\s+temporada\b",
        texto,
        re.IGNORECASE
    )
    if m_ord:
        num = ORDINALES_TEMP.get(m_ord.group(1).lower(), "")
        if num:
            return f"Temporada {num}"
    if re.search(r"\bminiserie\b", texto, re.IGNORECASE):
        return "Miniserie"
    return ""


def parece_episodio_o_serie(titulo, es_serie, temporada):
    """Detecta inequívocamente episodios, temporadas o series para no colarlos en películas."""
    if es_serie or temporada:
        return True
    if titulo and re.search(
        r"\b(episodio|capítulo|capitulo|temporada|season|miniserie)\b|(?:\b|\()T\d{1,2}(?:\b|\))",
        titulo,
        re.IGNORECASE
    ):
        return True
    return False


def limpiar_titulo(soup):
    h1_tag = soup.find("h1", id="main-title")
    es_serie = False
    temporada = ""

    if h1_tag:
        for span in list(h1_tag.find_all("span")):
            txt_span = span.get_text(strip=True)
            txt_lower = txt_span.lower()
            if (
                txt_lower in {"serie", "miniserie", "serie de tv", "miniserie de tv", "episodio", "capítulo"}
                or (any(w in txt_lower for w in ("serie", "episodio", "temporada", "season", "miniserie")) and len(txt_lower) < 26)
            ):
                es_serie = True
                if "miniserie" in txt_lower and not temporada:
                    temporada = "Miniserie"
                span.decompose()
        titulo = h1_tag.get_text(" ", strip=True)
        titulo = re.sub(r"\s+", " ", titulo).strip()
        if titulo:
            temp_en_titulo = extraer_temporada(titulo)
            if temp_en_titulo:
                temporada = temp_en_titulo
            if parece_episodio_o_serie(titulo, es_serie, temporada):
                es_serie = True
            return titulo, es_serie, temporada

    meta_title = soup.find("meta", property="og:title")
    if meta_title and meta_title.get("content"):
        titulo = meta_title["content"].split("(")[0].strip()
        if titulo:
            temp_en_titulo = extraer_temporada(titulo)
            if temp_en_titulo:
                temporada = temp_en_titulo
            if parece_episodio_o_serie(titulo, es_serie, temporada):
                es_serie = True
            return titulo, es_serie, temporada

    return "Título no disponible", es_serie, temporada


def obtener_votos(soup):
    for selector in [
        "#movie-rat-count",
        '[itemprop="ratingCount"]',
        ".rat-count",
        "#rat-count-box"
    ]:
        tag = soup.select_one(selector)
        if tag:
            raw = tag.get("content") or tag.get_text(" ", strip=True)
            txt = str(raw).replace(".", "").replace(",", "")
            m = re.search(r"(\d+)", txt)
            if m:
                return int(m.group(1))
    return 0


def obtener_popularidad_flixpatrol(mes_obj, anio_obj):
    """
    Consulta los rankings mensuales de FlixPatrol en España para el mes objetivo
    separando las tablas de Películas (Movies) y Series (TV Shows).
    """
    periodo = f"{anio_obj}-{mes_obj:02d}"
    popularidad = {}
    print(f"Consultando rankings de audiencia en España ({periodo})...")

    for plataforma, slug in FLIXPATROL_SLUGS.items():
        url = f"https://flixpatrol.com/top10/{slug}/spain/{periodo}/"
        try:
            r = requests.get(url, headers=HEADERS, timeout=12)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")

            tablas = soup.select("table")
            for idx_tabla, tabla in enumerate(tablas):
                es_serie_tabla = None
                heading = tabla.find_previous(["h2", "h3", "h4"])
                if heading:
                    h_txt = heading.get_text(" ", strip=True).lower()
                    if any(w in h_txt for w in ("tv", "series", "show")):
                        es_serie_tabla = True
                    elif "movie" in h_txt or "película" in h_txt:
                        es_serie_tabla = False
                if es_serie_tabla is None and len(tablas) >= 2:
                    es_serie_tabla = (idx_tabla == 1)

                for fila in tabla.select("tr"):
                    texto_fila = fila.get_text(" ", strip=True)
                    if not texto_fila:
                        continue
                    m_pos = re.match(r"^(\d{1,2})\b", texto_fila)
                    if not m_pos:
                        continue
                    pos = int(m_pos.group(1))
                    if pos < 1 or pos > 10:
                        continue

                    enlace = fila.select_one("a[href*='/title/']")
                    titulo_raw = enlace.get_text(" ", strip=True) if enlace else ""
                    clave = normalizar_titulo_clave(titulo_raw)
                    if not clave or len(clave) < 2:
                        continue

                    entry = popularidad.setdefault(
                        clave,
                        {
                            "titulo_raw": titulo_raw,
                            "mejor_puesto": pos,
                            "plataformas": [],
                            "es_serie": es_serie_tabla,
                            "puntos_fp": 0
                        }
                    )
                    if pos < entry["mejor_puesto"]:
                        entry["mejor_puesto"] = pos
                    entry["puntos_fp"] += (11 - pos)
                    if plataforma not in entry["plataformas"]:
                        entry["plataformas"].append(plataforma)
                    if entry["es_serie"] is None and es_serie_tabla is not None:
                        entry["es_serie"] = es_serie_tabla

            time.sleep(0.25)
        except Exception as e:
            print(f"  [AVISO] FlixPatrol {plataforma}: {e}")

    n_p = sum(1 for v in popularidad.values() if v.get("es_serie") is False)
    n_s = sum(1 for v in popularidad.values() if v.get("es_serie") is True)
    print(f"  Rankings España -> Películas: {n_p} | Series: {n_s} (total: {len(popularidad)})")
    return popularidad


def _buscar_fa_query(url_search, titulo, anio_minimo=2023):
    try:
        r = requests.get(url_search, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None

        m_direct = re.search(r"/es/film(\d+)\.html", r.url)
        if m_direct:
            return m_direct.group(1)

        soup = BeautifulSoup(r.text, "html.parser")
        clave_obj = normalizar_titulo_clave(titulo)
        mejor_id = None
        mejor_puntos = -1

        for tarjeta in soup.select("div.se-it, div.movie-card, div.mc-right")[:10]:
            a = tarjeta.select_one("a[href*='/es/film']")
            if not a:
                continue
            m = re.search(r"/es/film(\d+)\.html", a.get("href", ""))
            if not m:
                continue
            fid = m.group(1)
            txt_card = tarjeta.get_text(" ", strip=True)
            tit_card = normalizar_titulo_clave(txt_card)

            m_anio = re.search(r"\b(19\d{2}|20\d{2})\b", txt_card)
            anio_card = int(m_anio.group(1)) if m_anio else 0

            puntos = 0
            if clave_obj and clave_obj in tit_card:
                puntos += 4
            elif any(p in tit_card for p in clave_obj.split() if len(p) >= 4):
                puntos += 2

            if anio_card >= anio_minimo:
                puntos += 3
            elif anio_card >= anio_minimo - 2:
                puntos += 1

            if puntos > mejor_puntos:
                mejor_puntos = puntos
                mejor_id = fid

        return mejor_id if mejor_puntos >= 4 else None
    except Exception:
        return None


def buscar_ficha_filmaffinity_por_titulo(titulo, anio_minimo=2023):
    """Busca por equivalencia en español, título original y búsqueda general."""
    variantes = []
    clave_norm = normalizar_titulo_clave(titulo)
    if clave_norm in EQUIVALENCIAS_ES:
        variantes.append(EQUIVALENCIAS_ES[clave_norm])
    variantes.append(titulo)
    base = re.split(r"[:\-–—]", titulo)[0].strip()
    if base and base.lower() != titulo.lower() and len(base) >= 3:
        variantes.append(base)

    for consulta in variantes:
        q = urllib.parse.quote_plus(consulta)
        for stype in ("title", "all"):
            url_search = f"https://www.filmaffinity.com/es/search.php?stext={q}&stype={stype}"
            res_id = _buscar_fa_query(url_search, consulta, anio_minimo=anio_minimo)
            if res_id:
                return res_id
    return None


def obtener_detalles_ficha(url_ficha, anio_obj, puesto_fp=None, puntos_fp=0, plats_fp=None, forzar_es_serie=None, min_votos_exigidos=400):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        titulo, es_serie, temporada = limpiar_titulo(soup)
        if parece_episodio_o_serie(titulo, es_serie, temporada):
            es_serie = True
        if forzar_es_serie is True:
            es_serie = True
        elif forzar_es_serie is False and es_serie:
            return None

        for g in soup.select("dd.card-genres a"):
            txt = g.get_text(strip=True)
            if not txt:
                continue
            txt_low = txt.lower()
            if txt_low in GENEROS_EXCLUIDOS or any(ex in txt_low for ex in ("falso documental", "spin-off", "documental")):
                return None
            if txt_low in GENEROS_IGNORAR_ETIQUETA:
                if "miniserie" in txt_low and not temporada:
                    temporada = "Miniserie"
                if "película" not in txt_low:
                    es_serie = True
                continue

        if es_serie and not temporada:
            sinopsis_tag = soup.find("dd", itemprop="description")
            if sinopsis_tag:
                temporada = extraer_temporada(sinopsis_tag.get_text(" ", strip=True))

        # Bloquear series de 7 o más temporadas
        if es_serie and temporada:
            m_t_num = re.search(r"(\d+)", temporada)
            if m_t_num and int(m_t_num.group(1)) >= 7:
                return None

        anio_tag = soup.find("dd", itemprop="datePublished")
        anio_str = anio_tag.get_text(strip=True) if anio_tag else ""
        m_anio = re.search(r"(19\d{2}|20\d{2})", anio_str)
        anio_num = int(m_anio.group(1)) if m_anio else 0

        # Limitar películas y series fuera del top mensual a estrenos recientes (anio_obj - 1 en adelante)
        if anio_num > 0 and anio_num < (anio_obj - 1):
            if not es_serie or not puesto_fp:
                return None

        # Excluir países vetados (incluida Argentina)
        pais_tag = soup.find("span", id="country-img")
        if pais_tag and pais_tag.find("img"):
            pais = pais_tag.find("img").get("alt", "").strip().lower()
            if any(p in pais for p in PAISES_EXCLUIDOS):
                return None

        rating_tag = soup.find("div", id="movie-rat-avg")
        nota_txt = rating_tag.get_text(strip=True).replace(",", ".") if rating_tag else ""
        try:
            nota = float(nota_txt)
        except ValueError:
            nota = 0.0

        votos = obtener_votos(soup)
        if votos < min_votos_exigidos:
            return None

        if nota > 0 and nota < 5.8:
            return None

        poster_url = None
        img_box = soup.find("div", id="movie-main-image-container")
        if img_box:
            a_tag = img_box.find("a", class_="lightbox")
            if a_tag and a_tag.get("href"):
                href_p = a_tag["href"].strip()
                if href_p.startswith("http"):
                    poster_url = href_p
                elif href_p.startswith("//"):
                    poster_url = f"https:{href_p}"
            else:
                img_tag = img_box.find("img")
                if img_tag and img_tag.get("src"):
                    src_p = img_tag["src"].replace("-msmall", "-large").replace("-mmed", "-large").strip()
                    if src_p.startswith("http"):
                        poster_url = src_p
                    elif src_p.startswith("//"):
                        poster_url = f"https:{src_p}"

        if not poster_url:
            return None

        score_popularidad = round(
            (puntos_fp * 1.4)
            + ((11 - min(puesto_fp, 10)) * 2.8 if puesto_fp else 0.0)
            + min(votos / 450.0, 5.0)
            + (2.0 if anio_num == anio_obj else (0.8 if anio_num == anio_obj - 1 else 0.0))
            + (nota * 0.2),
            3
        )

        return {
            "titulo": titulo,
            "es_serie": es_serie,
            "anio": str(anio_num) if anio_num else "",
            "nota": nota,
            "votos": votos,
            "puesto_fp": puesto_fp,
            "puntos_fp": puntos_fp,
            "score": score_popularidad,
            "poster": poster_url,
            "url": url_ficha,
            "plataformas": list(plats_fp) if plats_fp else ["Streaming"]
        }
    except Exception as e:
        print(f"[ERROR] Ficha {url_ficha}: {e}")
        return None


def _rellenar_desde_top_comercial(pelis_candidatas, series_candidatas, enviados, anio_obj, min_votos):
    """Completa hasta 10 películas y 10 series tirando de títulos comerciales populares en España (nunca de catálogos de novedades sin criba)."""
    if len(pelis_candidatas) < 10:
        urls_cine = [
            f"https://www.filmaffinity.com/es/topgen.php?genre=&chv=0&orderby=rc&movietype=movie%7C&country=&fromyear={anio_obj}&toyear={anio_obj}&ratingcount=3&runtimemin=0&runtimemax=4",
            f"https://www.filmaffinity.com/es/topgen.php?genre=&chv=0&orderby=rc&movietype=movie%7C&country=&fromyear={anio_obj - 1}&toyear={anio_obj - 1}&ratingcount=4&runtimemin=0&runtimemax=4"
        ]
        for url_cine in urls_cine:
            if len(pelis_candidatas) >= 10:
                break
            try:
                r = requests.get(url_cine, headers=HEADERS, timeout=15)
                if r.status_code != 200:
                    continue
                soup = BeautifulSoup(r.text, "html.parser")
                for a in soup.select("a[href*='/es/film']"):
                    if len(pelis_candidatas) >= 10:
                        break
                    m = re.search(r"/es/film(\d+)\.html", a.get("href", ""))
                    if not m:
                        continue
                    film_id = m.group(1)
                    if film_id in enviados or film_id in pelis_candidatas or film_id in series_candidatas:
                        continue
                    time.sleep(0.35)
                    url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
                    info = obtener_detalles_ficha(
                        url_ficha,
                        anio_obj=anio_obj,
                        puesto_fp=None,
                        puntos_fp=0,
                        plats_fp=["Streaming"],
                        forzar_es_serie=False,
                        min_votos_exigidos=min_votos
                    )
                    if info and not info["es_serie"]:
                        info["id"] = film_id
                        pelis_candidatas[film_id] = info
            except Exception as e:
                print(f"[ERROR] Top cine comercial: {e}")

    if len(series_candidatas) < 10:
        urls_series = [
            f"https://www.filmaffinity.com/es/topgen.php?genre=&chv=0&orderby=rc&movietype=tv_series%7C&country=&fromyear={anio_obj}&toyear={anio_obj}&ratingcount=2&runtimemin=0&runtimemax=4",
            f"https://www.filmaffinity.com/es/topgen.php?genre=&chv=0&orderby=rc&movietype=tv_series%7C&country=&fromyear={anio_obj - 1}&toyear={anio_obj - 1}&ratingcount=3&runtimemin=0&runtimemax=4"
        ]
        for url_ser in urls_series:
            if len(series_candidatas) >= 10:
                break
            try:
                r = requests.get(url_ser, headers=HEADERS, timeout=15)
                if r.status_code != 200:
                    continue
                soup = BeautifulSoup(r.text, "html.parser")
                for a in soup.select("a[href*='/es/film']"):
                    if len(series_candidatas) >= 10:
                        break
                    m = re.search(r"/es/film(\d+)\.html", a.get("href", ""))
                    if not m:
                        continue
                    film_id = m.group(1)
                    if film_id in enviados or film_id in series_candidatas or film_id in pelis_candidatas:
                        continue
                    time.sleep(0.35)
                    url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
                    info = obtener_detalles_ficha(
                        url_ficha,
                        anio_obj=anio_obj,
                        puesto_fp=None,
                        puntos_fp=0,
                        plats_fp=["Streaming"],
                        forzar_es_serie=True,
                        min_votos_exigidos=min_votos
                    )
                    if info and info["es_serie"]:
                        info["id"] = film_id
                        series_candidatas[film_id] = info
            except Exception as e:
                print(f"[ERROR] Top series comercial: {e}")


def recopilar_top10_pelis_y_top10_series():
    enviados = cargar_historial()
    mes_obj, anio_obj = obtener_mes_objetivo()
    popularidad_map = obtener_popularidad_flixpatrol(mes_obj, anio_obj)

    pelis_candidatas = {}
    series_candidatas = {}

    ordenados_fp = sorted(
        popularidad_map.items(),
        key=lambda kv: (-kv[1].get("puntos_fp", 0), kv[1]["mejor_puesto"])
    )

    # Pasada 1: fuente estricta con exigencia alta de votos en FilmAffinity (calado comercial)
    for clave, datos in ordenados_fp:
        if len(pelis_candidatas) >= 10 and len(series_candidatas) >= 10:
            break
        time.sleep(0.35)
        film_id = buscar_ficha_filmaffinity_por_titulo(datos["titulo_raw"], anio_minimo=anio_obj - 2)
        if not film_id or film_id in enviados:
            continue

        time.sleep(0.35)
        url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
        info = obtener_detalles_ficha(
            url_ficha,
            anio_obj=anio_obj,
            puesto_fp=datos["mejor_puesto"],
            puntos_fp=datos.get("puntos_fp", 0),
            plats_fp=datos.get("plataformas", []),
            forzar_es_serie=datos.get("es_serie"),
            min_votos_exigidos=500
        )
        if not info:
            continue
        info["id"] = film_id
        if info["es_serie"] and len(series_candidatas) < 10 and film_id not in series_candidatas:
            series_candidatas[film_id] = info
        elif not info["es_serie"] and len(pelis_candidatas) < 10 and film_id not in pelis_candidatas:
            pelis_candidatas[film_id] = info

    # Completar hasta 10 de cada con umbral alto de votos (>= 500)
    _rellenar_desde_top_comercial(pelis_candidatas, series_candidatas, enviados, anio_obj, min_votos=500)

    # Pasada de respaldo escalonada si algún mes no llega a 10 con >= 500 votos (sin bajar de 250)
    if len(pelis_candidatas) < 10 or len(series_candidatas) < 10:
        for clave, datos in ordenados_fp:
            if len(pelis_candidatas) >= 10 and len(series_candidatas) >= 10:
                break
            time.sleep(0.35)
            film_id = buscar_ficha_filmaffinity_por_titulo(datos["titulo_raw"], anio_minimo=anio_obj - 2)
            if not film_id or film_id in enviados or film_id in pelis_candidatas or film_id in series_candidatas:
                continue
            time.sleep(0.35)
            url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
            info = obtener_detalles_ficha(
                url_ficha,
                anio_obj=anio_obj,
                puesto_fp=datos["mejor_puesto"],
                puntos_fp=datos.get("puntos_fp", 0),
                plats_fp=datos.get("plataformas", []),
                forzar_es_serie=datos.get("es_serie"),
                min_votos_exigidos=250
            )
            if not info:
                continue
            info["id"] = film_id
            if info["es_serie"] and len(series_candidatas) < 10:
                series_candidatas[film_id] = info
            elif not info["es_serie"] and len(pelis_candidatas) < 10:
                pelis_candidatas[film_id] = info

        _rellenar_desde_top_comercial(pelis_candidatas, series_candidatas, enviados, anio_obj, min_votos=250)

    top_pelis = sorted(pelis_candidatas.values(), key=lambda x: x["score"], reverse=True)[:10]
    top_series = sorted(series_candidatas.values(), key=lambda x: x["score"], reverse=True)[:10]

    print(f"Seleccionadas {len(top_pelis)} películas y {len(top_series)} series.")
    return top_pelis, top_series


def enviar_telegram_mensaje(texto):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    texto_seguro = (texto or "")[:4090]
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": THREAD_ID,
        "text": texto_seguro,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    try:
        r = requests.post(url, json=payload, timeout=15)
        data = r.json() if r.status_code == 200 else {}
        msg_id = data.get("result", {}).get("message_id")
        print("Mensaje Telegram:", r.status_code, "ID:", msg_id)
        return msg_id
    except Exception as e:
        print(f"[ERROR] Excepción en sendMessage: {e}")
        return None


def enviar_album_posters(items, titulo_album):
    """Envía los pósteres juntos como álbum (sendMediaGroup) en el hilo correspondiente."""
    media = []
    for idx, item in enumerate(items):
        poster = item.get("poster")
        if poster and poster.startswith("http"):
            entrada = {
                "type": "photo",
                "media": poster,
                "parse_mode": "HTML"
            }
            if idx == 0:
                entrada["caption"] = titulo_album[:1020]
            media.append(entrada)

    if not media:
        return []

    ids_enviados = []
    for inicio in range(0, len(media), 10):
        lote = media[inicio:inicio + 10]
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMediaGroup"
        payload = {
            "chat_id": CHAT_ID,
            "message_thread_id": THREAD_ID,
            "media": lote
        }
        try:
            r = requests.post(url, json=payload, timeout=25)
            if r.status_code == 200:
                data = r.json()
                for msg in data.get("result", []):
                    mid = msg.get("message_id")
                    if mid:
                        ids_enviados.append(mid)
                print(f"Álbum pósteres enviado ({len(lote)} fotos): {r.status_code}")
            else:
                print(f"[AVISO] Fallo al enviar álbum ({r.status_code}): {r.text[:200]}")
        except Exception as e:
            print(f"[AVISO] Excepción al enviar álbum: {e}")
        time.sleep(1.5)

    return ids_enviados


def construir_bloque_lista(items, encabezado_lista):
    """Construye un bloque limpio con puesto, título y enlace a FilmAffinity debajo de cada uno."""
    lineas = [encabezado_lista, ""]
    for idx, item in enumerate(items, 1):
        lineas.append(f"<b>{idx}.</b> <b>{item['titulo']}</b>")
        lineas.append(f"🔗 <a href=\"{item['url']}\">Ver ficha en FilmAffinity</a>")
        lineas.append("")
    return "\n".join(lineas).strip()


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN")

    top_pelis, top_series = recopilar_top10_pelis_y_top10_series()
    if not top_pelis and not top_series:
        print("No se encontraron películas ni series para publicar.")
        return

    borrar_mensajes_anteriores()

    mes_obj, anio_obj = obtener_mes_objetivo()
    nombre_mes = MESES_ES[mes_obj - 1]
    mensajes_nuevos = []
    nuevos_ids = []

    if top_pelis:
        mid_alb_pelis = enviar_album_posters(
            top_pelis,
            f"🎬 <b>TOP {len(top_pelis)} PELÍCULAS MÁS VISTAS · {nombre_mes} {anio_obj}</b>"
        )
        mensajes_nuevos.extend(mid_alb_pelis)
        time.sleep(1.5)

        texto_pelis = construir_bloque_lista(
            top_pelis,
            f"🎬 <b>TOP {len(top_pelis)} PELÍCULAS MÁS VISTAS EN ESPAÑA ({nombre_mes})</b>"
        )
        mid_txt_pelis = enviar_telegram_mensaje(texto_pelis)
        if mid_txt_pelis:
            mensajes_nuevos.append(mid_txt_pelis)
        nuevos_ids.extend(x["id"] for x in top_pelis if x.get("id"))
        time.sleep(1.5)

    if top_series:
        mid_alb_series = enviar_album_posters(
            top_series,
            f"📺 <b>TOP {len(top_series)} SERIES MÁS VISTAS · {nombre_mes} {anio_obj}</b>"
        )
        mensajes_nuevos.extend(mid_alb_series)
        time.sleep(1.5)

        texto_series = construir_bloque_lista(
            top_series,
            f"📺 <b>TOP {len(top_series)} SERIES MÁS VISTAS EN ESPAÑA ({nombre_mes})</b>"
        )
        mid_txt_series = enviar_telegram_mensaje(texto_series)
        if mid_txt_series:
            mensajes_nuevos.append(mid_txt_series)
        nuevos_ids.extend(x["id"] for x in top_series if x.get("id"))
        time.sleep(1.5)

    guardar_historial(nuevos_ids)
    guardar_mensajes_enviados(mensajes_nuevos)
    print(f"Publicación completada: {len(top_pelis)} películas, {len(top_series)} series y {len(mensajes_nuevos)} mensajes registrados.")


if __name__ == "__main__":
    main()
