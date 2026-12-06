import os
import re
import time
import requests
from datetime import datetime
from urllib.parse import quote_plus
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

PLATAFORMAS = {
    "Netflix": [
        "https://www.filmaffinity.com/es/rdcat.php?id=new_netflix_es",
        "https://www.filmaffinity.com/es/cat_new_netflix.html"
    ],
    "Prime Video": [
        "https://www.filmaffinity.com/es/rdcat.php?id=new_amazon_es",
        "https://www.filmaffinity.com/es/cat_new_amazon.html"
    ],
    "Max": [
        "https://www.filmaffinity.com/es/rdcat.php?id=new_hbo_es",
        "https://www.filmaffinity.com/es/cat_new_hbo.html"
    ],
    "Disney+": [
        "https://www.filmaffinity.com/es/rdcat.php?id=new_disney_es",
        "https://www.filmaffinity.com/es/cat_new_disney.html"
    ],
    "Movistar Plus+": [
        "https://www.filmaffinity.com/es/rdcat.php?id=new_movistar_es",
        "https://www.filmaffinity.com/es/cat_new_movistar.html"
    ],
    "Apple TV+": [
        "https://www.filmaffinity.com/es/rdcat.php?id=new_apple_tv_es",
        "https://www.filmaffinity.com/es/cat_new_apple_tv.html"
    ],
    "SkyShowtime": [
        "https://www.filmaffinity.com/es/rdcat.php?id=new_skyshowtime_es",
        "https://www.filmaffinity.com/es/cat_new_skyshowtime.html"
    ]
}

HASHTAGS_PLATAFORMA = {
    "Netflix": "#Netflix",
    "Prime Video": "#PrimeVideo",
    "Max": "#Max",
    "Disney+": "#DisneyPlus",
    "Movistar Plus+": "#MovistarPlus",
    "Apple TV+": "#AppleTVPlus",
    "SkyShowtime": "#SkyShowtime"
}

GENEROS_EXCLUIDOS = {
    "documental", "monólogo", "stand-up", "concierto", "reality",
    "telefilm", "mediometraje", "cortometraje", "religión", "biblia",
    "telenovela", "soap opera"
}

GENEROS_IGNORAR_ETIQUETA = {
    "serie de tv", "miniserie de tv", "película de tv"
}

PAISES_EXCLUIDOS = {
    "india", "china", "corea del sur", "japón", "tailandia",
    "filipinas", "indonesia", "taiwán", "hong kong", "turquía",
    "egipto", "nigeria", "pakistán"
}

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]

MESES_NOMBRES_MIN = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]

MESES_MAP = {
    "enero": 1, "ene": 1,
    "febrero": 2, "feb": 2,
    "marzo": 3, "mar": 3,
    "abril": 4, "abr": 4,
    "mayo": 5, "may": 5,
    "junio": 6, "jun": 6,
    "julio": 7, "jul": 7,
    "agosto": 8, "ago": 8,
    "septiembre": 9, "sept": 9, "sep": 9,
    "octubre": 10, "oct": 10,
    "noviembre": 11, "nov": 11,
    "diciembre": 12, "dic": 12
}

PATRON_MESES = (
    r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|"
    r"ene\.?|feb\.?|mar\.?|abr\.?|may\.?|jun\.?|jul\.?|ago\.?|sept\.?|sep\.?|oct\.?|nov\.?|dic\.?"
)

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


def normalizar_mes(txt):
    return MESES_MAP.get(txt.lower().rstrip("."))


def extraer_fechas_de_texto(texto, anio_defecto=None):
    """Extrae tuplas (mes, anio) encontradas en texto."""
    if not texto:
        return []
    t = texto.lower()
    resultados = []

    for m in re.finditer(rf"\b\d{{1,2}}\s+(?:de\s+)?({PATRON_MESES})(?:\s+(?:de\s+)?(20\d{{2}}))?\b", t):
        mes_num = normalizar_mes(m.group(1))
        anio_num = int(m.group(2)) if m.group(2) else anio_defecto
        if mes_num:
            resultados.append((mes_num, anio_num))

    for m in re.finditer(r"\b\d{1,2}[/-](0?[1-9]|1[0-2])[/-](20\d{2})\b", t):
        resultados.append((int(m.group(1)), int(m.group(2))))

    for m in re.finditer(r"\b(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\s+(?:de\s+)?(20\d{2})\b", t):
        mes_num = normalizar_mes(m.group(1))
        if mes_num:
            resultados.append((mes_num, int(m.group(2))))

    return resultados


def extraer_mes_encabezado(texto):
    """Detecta un mes explícito en encabezados de catálogo."""
    if not texto:
        return None
    fechas = extraer_fechas_de_texto(texto)
    if fechas:
        return fechas[0][0]
    m = re.search(
        r"\b(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b",
        texto.lower()
    )
    return normalizar_mes(m.group(1)) if m else None


def cumple_mes_estreno(soup, mes_obj, anio_obj, mes_confirmado_catalogo=False, es_serie_probable=False):
    """
    Revisa fechas de estreno en la ficha de FilmAffinity:
    - En películas o estrenos nuevos, exige coherencia estricta con el mes objetivo.
    - En series en curso con fecha confirmada en el mes objetivo, no descarta
      por tener una fecha de lanzamiento original de temporadas anteriores.
    """
    zonas_fecha = soup.select(
        "dl.movie-info, div.movie-info, dd, .rdate, .release-dates, .streaming-info, #left-column"
    )
    texto_info = " ".join(el.get_text(" ", strip=True) for el in zonas_fecha)
    fechas = extraer_fechas_de_texto(texto_info, anio_defecto=None)

    fechas_anio_obj = [mes for mes, anio in fechas if anio == anio_obj]
    if fechas_anio_obj:
        if mes_obj in fechas_anio_obj:
            return True
        if es_serie_probable and mes_confirmado_catalogo:
            return True
        return False

    return True


def cargar_historial():
    if not os.path.exists(HISTORIAL_FILE):
        return set()
    with open(HISTORIAL_FILE, "r", encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def guardar_historial(ids):
    with open(HISTORIAL_FILE, "a", encoding="utf-8") as f:
        for fid in ids:
            f.write(f"{fid}\n")


def borrar_mensajes_anteriores():
    if not os.path.exists(MENSAJES_FILE):
        return
    with open(MENSAJES_FILE, "r", encoding="utf-8") as f:
        msg_ids = [line.strip() for line in f if line.strip()]

    if not msg_ids:
        return

    print(f"Borrando {len(msg_ids)} mensajes del mes anterior...")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/deleteMessage"
    for mid in msg_ids:
        try:
            r = requests.post(url, json={"chat_id": CHAT_ID, "message_id": int(mid)}, timeout=10)
            print(f"  Borrado msg {mid}: {r.status_code}")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [AVISO] No se pudo borrar msg {mid}: {e}")


def guardar_mensajes_enviados(msg_ids):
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


def obtener_contexto_tarjeta(enlace_a):
    """Lee el bloque completo de la tarjeta de esa película/serie en el listado de novedades."""
    tarjeta = enlace_a.find_parent(
        lambda tag: tag.name in ("div", "li", "tr") and any(
            c in " ".join(tag.get("class", []))
            for c in ("movie-card", "mc-right", "mc-info-container", "fa-shadow", "item-wrapper", "cat-item", "rdcat-item")
        )
    )
    if tarjeta:
        return tarjeta.get_text(" ", strip=True)
    return enlace_a.get_text(" ", strip=True)


def limpiar_titulo(soup):
    h1_tag = soup.find("h1", id="main-title")
    es_serie = False
    temporada = ""

    if h1_tag:
        for span in list(h1_tag.find_all("span")):
            txt_span = span.get_text(strip=True)
            txt_lower = txt_span.lower()
            if txt_lower in {"serie", "miniserie", "serie de tv", "miniserie de tv"} or ("serie" in txt_lower and len(txt_lower) < 18):
                es_serie = True
                if "miniserie" in txt_lower:
                    temporada = "Miniserie"
                span.decompose()
        titulo = h1_tag.get_text(" ", strip=True)
        titulo = re.sub(r"\s+", " ", titulo).strip()
        if titulo:
            temp_en_titulo = extraer_temporada(titulo)
            if temp_en_titulo:
                temporada = temp_en_titulo
            return titulo, es_serie, temporada

    meta_title = soup.find("meta", property="og:title")
    if meta_title and meta_title.get("content"):
        titulo = meta_title["content"].split("(")[0].strip()
        if titulo:
            return titulo, es_serie, temporada

    return "Título no disponible", es_serie, temporada


def obtener_votos(soup):
    """Extrae los votos reales en FilmAffinity desde #movie-rat-count o schema ratingCount."""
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


def obtener_detalles_ficha(
    url_ficha,
    anio_minimo_peli,
    posicion_cat,
    mes_obj,
    anio_obj,
    contexto_catalogo="",
    mes_confirmado_catalogo=False,
    es_calendario_radar=False
):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        titulo, es_serie, temporada = limpiar_titulo(soup)

        if contexto_catalogo:
            temp_cat = extraer_temporada(contexto_catalogo)
            if temp_cat and not temporada:
                temporada = temp_cat
            if temp_cat or re.search(r"\bserie\b|\bminiserie\b", contexto_catalogo, re.IGNORECASE):
                es_serie = True

        generos = []
        for g in soup.select("dd.card-genres a"):
            txt = g.get_text(strip=True)
            if not txt:
                continue
            if txt.lower() in GENEROS_EXCLUIDOS:
                return None
            if txt.lower() in GENEROS_IGNORAR_ETIQUETA:
                es_serie = True
                if "miniserie" in txt.lower() and not temporada:
                    temporada = "Miniserie"
                continue
            generos.append(txt)

        if not cumple_mes_estreno(soup, mes_obj, anio_obj, mes_confirmado_catalogo or es_calendario_radar, es_serie):
            return None

        if es_serie and not temporada:
            sinopsis_tag = soup.find("dd", itemprop="description")
            if sinopsis_tag:
                temporada = extraer_temporada(sinopsis_tag.get_text(" ", strip=True))

        anio_tag = soup.find("dd", itemprop="datePublished")
        anio_str = anio_tag.get_text(strip=True) if anio_tag else ""
        m_anio = re.search(r"(19\d{2}|20\d{2})", anio_str)
        anio_num = int(m_anio.group(1)) if m_anio else 0

        if not es_serie and anio_num < anio_minimo_peli and not es_calendario_radar:
            return None

        rating_tag = soup.find("div", id="movie-rat-avg")
        if not rating_tag:
            return None
        nota_txt = rating_tag.get_text(strip=True).replace(",", ".")
        try:
            nota = float(nota_txt)
        except ValueError:
            return None

        # Umbral equilibrado:
        # - 5.2 si viene confirmado como estreno/temporada del mes en calendario o tiene >= 1.000 votos
        # - 5.5 si tiene >= 400 votos o temporada confirmada del mes
        # - 5.8 en el resto
        votos = obtener_votos(soup)
        if es_calendario_radar or votos >= 1000:
            nota_minima = 5.2
        elif (votos >= 400) or (es_serie and bool(temporada) and mes_confirmado_catalogo):
            nota_minima = 5.5
        else:
            nota_minima = 5.8

        if nota < nota_minima:
            return None

        if votos > 0 and votos < 50 and not es_calendario_radar:
            return None

        pais_tag = soup.find("span", id="country-img")
        if pais_tag and pais_tag.find("img"):
            pais = pais_tag.find("img").get("alt", "").strip().lower()
            if any(p in pais for p in PAISES_EXCLUIDOS):
                return None

        poster_url = None
        img_box = soup.find("div", id="movie-main-image-container")
        if img_box:
            a_tag = img_box.find("a", class_="lightbox")
            if a_tag and a_tag.get("href"):
                poster_url = a_tag["href"]
            else:
                img_tag = img_box.find("img")
                if img_tag and img_tag.get("src"):
                    poster_url = img_tag["src"].replace("-msmall", "-large").replace("-mmed", "-large")

        bonus_votos = min(votos / 650.0, 2.0) if votos > 0 else 0.0
        bonus_portada = max(0.0, (25 - posicion_cat) * 0.03)
        bonus_renombre = 0.0
        if es_calendario_radar:
            bonus_renombre += 0.65
        elif es_serie and temporada and mes_confirmado_catalogo:
            bonus_renombre += 0.45

        score_ranking = round(nota + bonus_votos + bonus_portada + bonus_renombre, 3)

        return {
            "titulo": titulo,
            "es_serie": es_serie,
            "temporada": temporada,
            "anio": str(anio_num) if anio_num else "",
            "nota": nota,
            "votos": votos,
            "score": score_ranking,
            "nota_str": nota_txt.replace(".", ","),
            "generos": " · ".join(generos[:3]) if generos else ("Serie" if es_serie else "Cine"),
            "poster": poster_url,
            "url": url_ficha
        }
    except Exception as e:
        print(f"[ERROR] Ficha {url_ficha}: {e}")
        return None


def buscar_ficha_filmaffinity(titulo_consulta, mes_obj, anio_obj, anio_minimo_peli, contexto_radar="", plataforma_radar=""):
    """Busca una ficha en FilmAffinity a partir de un título detectado en el radar de estrenos del mes."""
    consulta_limpia = re.sub(r"\([^)]*\)", "", titulo_consulta)
    consulta_limpia = re.sub(r"\b(temporada|temp\.?|season)\s*\d{1,2}\b", "", consulta_limpia, flags=re.IGNORECASE)
    consulta_limpia = re.sub(r"\s+", " ", consulta_limpia).strip(" :-–— ")
    if len(consulta_limpia) < 2:
        return None, None

    url_busqueda = f"https://www.filmaffinity.com/es/search.php?stext={quote_plus(consulta_limpia)}"
    try:
        r = requests.get(url_busqueda, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None, None
        soup = BeautifulSoup(r.text, "html.parser")

        m_directo = re.search(r"/es/film(\d+)\.html", r.url)
        if m_directo:
            film_id = m_directo.group(1)
            info = obtener_detalles_ficha(
                r.url, anio_minimo_peli, 6, mes_obj, anio_obj,
                contexto_catalogo=contexto_radar,
                mes_confirmado_catalogo=True,
                es_calendario_radar=True
            )
            return film_id, info

        for a in soup.select("a[href*='/es/film']"):
            href = a.get("href", "")
            m = re.search(r"/es/film(\d+)\.html", href)
            if not m:
                continue
            film_id = m.group(1)
            url_ficha = href if href.startswith("http") else f"https://www.filmaffinity.com{href}"
            info = obtener_detalles_ficha(
                url_ficha, anio_minimo_peli, 6, mes_obj, anio_obj,
                contexto_catalogo=contexto_radar,
                mes_confirmado_catalogo=True,
                es_calendario_radar=True
            )
            if info:
                return film_id, info
            time.sleep(0.25)

    except Exception as e:
        print(f"[AVISO] Radar búsqueda '{consulta_limpia}': {e}")

    return None, None


def radar_calendario_estrenos(mes_obj, anio_obj, enviados, candidatos, anio_minimo_peli):
    """
    Radar equilibrado de estrenos y temporadas nuevas del mes objetivo:
    1) Calendario mensual de series de FilmAffinity (calendar-tv.php?date=YYYY-MM)
    2) Calendarios de novedades del mes en portales españoles (Espinof / SeriesManiac)
    """
    nombre_mes = MESES_NOMBRES_MIN[mes_obj - 1]
    urls_radar = [
        f"https://www.filmaffinity.com/es/calendar-tv.php?date={anio_obj}-{mes_obj:02d}",
        f"https://www.espinof.com/categoria/series/estrenos-{nombre_mes}-{anio_obj}",
        f"https://www.espinof.com/categoria/cine/estrenos-{nombre_mes}-{anio_obj}",
        f"https://seriesmaniac.com/estrenos-{nombre_mes}-{anio_obj}/"
    ]

    titulos_radar = []
    vistos_radar = set()

    for url in urls_radar:
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")

            if "filmaffinity.com" in url:
                for a in soup.select("a[href*='/es/film']"):
                    href = a.get("href", "")
                    m = re.search(r"/es/film(\d+)\.html", href)
                    if not m:
                        continue
                    fid = m.group(1)
                    if fid in enviados or fid in candidatos or fid in vistos_radar:
                        continue
                    vistos_radar.add(fid)
                    ctx = obtener_contexto_tarjeta(a)
                    time.sleep(0.35)
                    url_ficha = f"https://www.filmaffinity.com/es/film{fid}.html"
                    info = obtener_detalles_ficha(
                        url_ficha, anio_minimo_peli, 5, mes_obj, anio_obj,
                        contexto_catalogo=ctx,
                        mes_confirmado_catalogo=True,
                        es_calendario_radar=True
                    )
                    if info:
                        info["id"] = fid
                        info["plataformas"] = [
                            p for p in PLATAFORMAS
                            if p.lower() in ctx.lower()
                        ] or ["Streaming"]
                        candidatos[fid] = info
                        tipo_lbl = "SERIE" if info["es_serie"] else "PELI"
                        temp_log = f" [{info['temporada']}]" if info["temporada"] else ""
                        print(f"  [RADAR-FA][{tipo_lbl}] {info['titulo']}{temp_log} ({info['anio']}) - Nota: {info['nota_str']} ({info['votos']} votos, score {info['score']})")
            else:
                for h_tag in soup.select("h2, h3"):
                    txt = h_tag.get_text(" ", strip=True)
                    txt_limpio = re.sub(r"\s+", " ", txt).strip()
                    if not txt_limpio or len(txt_limpio) < 3 or len(txt_limpio) > 120:
                        continue
                    if any(k in txt_limpio.lower() for k in ("estrenos", "netflix", "prime video", "disney+", "hbo", "max", "movistar", "apple tv", "skyshowtime", "mejores", "calendario", "novedades")):
                        continue
                    clave = txt_limpio.lower()
                    if clave in vistos_radar:
                        continue
                    vistos_radar.add(clave)

                    plat_detectada = None
                    for p in PLATAFORMAS:
                        if p.lower() in txt_limpio.lower():
                            plat_detectada = p
                            break

                    titulos_radar.append((txt_limpio, plat_detectada))
                    if len(titulos_radar) >= 35:
                        break

        except Exception as e:
            print(f"[AVISO] Radar {url}: {e}")

    for titulo_raw, plat_radar in titulos_radar:
        time.sleep(0.35)
        fid, info = buscar_ficha_filmaffinity(
            titulo_raw, mes_obj, anio_obj, anio_minimo_peli,
            contexto_radar=titulo_raw, plataforma_radar=plat_radar or ""
        )
        if info and fid and fid not in enviados:
            if fid in candidatos:
                if plat_radar and plat_radar not in candidatos[fid]["plataformas"]:
                    candidatos[fid]["plataformas"].append(plat_radar)
                if not candidatos[fid]["temporada"] and info["temporada"]:
                    candidatos[fid]["temporada"] = info["temporada"]
                    candidatos[fid]["es_serie"] = True
            else:
                info["id"] = fid
                info["plataformas"] = [plat_radar] if plat_radar else ["Streaming"]
                candidatos[fid] = info
                tipo_lbl = "SERIE" if info["es_serie"] else "PELI"
                temp_log = f" [{info['temporada']}]" if info["temporada"] else ""
                print(f"  [RADAR-WEB][{tipo_lbl}] {info['titulo']}{temp_log} ({info['anio']}) - Nota: {info['nota_str']} ({info['votos']} votos, score {info['score']})")


def recopilar_candidatos():
    enviados = cargar_historial()
    candidatos = {}
    mes_obj, anio_obj = obtener_mes_objetivo()
    anio_minimo_peli = anio_obj - 1

    for plataforma, urls_cat in PLATAFORMAS.items():
        print(f"Analizando {plataforma}...")
        vistos_plat = set()
        posicion_global = 0

        for url_cat in urls_cat:
            try:
                r = requests.get(url_cat, headers=HEADERS, timeout=15)
                if r.status_code != 200:
                    continue
                soup = BeautifulSoup(r.text, "html.parser")
                mes_bloque_actual = None

                for nodo in soup.select("h2, h3, h4, div.date, span.date, div.rdate-cat, div.cat-date, a[href*='/es/film']"):
                    if nodo.name != "a":
                        mes_detectado = extraer_mes_encabezado(nodo.get_text(" ", strip=True))
                        if mes_detectado:
                            mes_bloque_actual = mes_detectado
                            if mes_obj > 1 and mes_bloque_actual < mes_obj:
                                break
                        continue

                    if mes_bloque_actual and mes_bloque_actual != mes_obj:
                        continue

                    href = nodo.get("href", "")
                    m = re.search(r"/es/film(\d+)\.html", href)
                    if not m:
                        continue
                    film_id = m.group(1)
                    if film_id in enviados or film_id in vistos_plat:
                        continue
                    vistos_plat.add(film_id)
                    posicion_global += 1

                    if posicion_global > 75:
                        break

                    contexto_cat = obtener_contexto_tarjeta(nodo)
                    fechas_tarjeta = extraer_fechas_de_texto(contexto_cat, anio_defecto=anio_obj)
                    meses_tarjeta = [mes for mes, anio in fechas_tarjeta if anio == anio_obj]

                    if meses_tarjeta and (mes_obj not in meses_tarjeta):
                        continue

                    mes_confirmado = (mes_bloque_actual == mes_obj) or (mes_obj in meses_tarjeta)

                    url_completa = f"https://www.filmaffinity.com/es/film{film_id}.html"
                    if film_id in candidatos:
                        if plataforma not in candidatos[film_id]["plataformas"]:
                            candidatos[film_id]["plataformas"].append(plataforma)
                        if not candidatos[film_id]["temporada"]:
                            temp_nueva = extraer_temporada(contexto_cat)
                            if temp_nueva:
                                candidatos[film_id]["temporada"] = temp_nueva
                                candidatos[film_id]["es_serie"] = True
                        continue

                    time.sleep(0.35)
                    info = obtener_detalles_ficha(
                        url_completa, anio_minimo_peli, posicion_global,
                        mes_obj, anio_obj, contexto_cat, mes_confirmado
                    )
                    if info:
                        info["id"] = film_id
                        info["plataformas"] = [plataforma]
                        candidatos[film_id] = info
                        tipo_lbl = "SERIE" if info["es_serie"] else "PELI"
                        temp_log = f" [{info['temporada']}]" if info["temporada"] else ""
                        print(f"  [OK][{tipo_lbl}] {info['titulo']}{temp_log} ({info['anio']}) - Nota: {info['nota_str']} ({info['votos']} votos, score {info['score']}) - {plataforma}")

            except Exception as e:
                print(f"[ERROR] Fuente {url_cat} ({plataforma}): {e}")

    print("\nEjecutando radar equilibrado de calendarios y estrenos del mes...")
    radar_calendario_estrenos(mes_obj, anio_obj, enviados, candidatos, anio_minimo_peli)

    pelis = sorted([x for x in candidatos.values() if not x["es_serie"]], key=lambda x: x["score"], reverse=True)
    series = sorted([x for x in candidatos.values() if x["es_serie"]], key=lambda x: x["score"], reverse=True)

    print(f"\nResumen de candidatos válidos -> Películas: {len(pelis)} | Series: {len(series)}")

    seleccion = pelis[:5] + series[:5]
    if len(seleccion) < 10:
        usados = {x["id"] for x in seleccion}
        resto = sorted([x for x in candidatos.values() if x["id"] not in usados], key=lambda x: x["score"], reverse=True)
        seleccion.extend(resto[: 10 - len(seleccion)])

    seleccion = sorted(seleccion, key=lambda x: x["score"], reverse=True)
    return seleccion[:10]


def enviar_telegram_mensaje(texto):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": THREAD_ID,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    r = requests.post(url, json=payload, timeout=15)
    data = r.json() if r.status_code == 200 else {}
    msg_id = data.get("result", {}).get("message_id")
    print("Mensaje Telegram:", r.status_code, "ID:", msg_id)
    return msg_id


def enviar_telegram_foto(poster_url, caption):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": THREAD_ID,
        "photo": poster_url,
        "caption": caption,
        "parse_mode": "HTML"
    }
    r = requests.post(url, json=payload, timeout=20)
    if r.status_code == 200:
        data = r.json()
        msg_id = data.get("result", {}).get("message_id")
        print("Foto Telegram:", r.status_code, "ID:", msg_id)
        return msg_id
    else:
        print(f"[AVISO] Fallo con foto ({r.status_code}), enviando texto...")
        return enviar_telegram_mensaje(caption)


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN")

    top_mes = recopilar_candidatos()
    if not top_mes:
        print("No se encontraron candidatos suficientes.")
        return

    borrar_mensajes_anteriores()

    mes_obj, _ = obtener_mes_objetivo()
    nombre_mes = MESES_ES[mes_obj - 1]
    total = len(top_mes)

    mensajes_nuevos = []

    cabecera = (
        f"🏆 <b>TOP {total} · LO MEJOR DE {nombre_mes}</b>\n"
        f"🎬 <i>Selección imprescindible en streaming</i>\n\n"
        f"✨ <b>Las {total} joyas mejor valoradas</b> del mes (5 películas y 5 series) entre todas las plataformas.\n\n"
        f"Tu dosis mensual de cine y series que sí merecen la pena. 💉🍿"
    )
    mid_cab = enviar_telegram_mensaje(cabecera)
    if mid_cab:
        mensajes_nuevos.append(mid_cab)
    time.sleep(1.5)

    puestos = [
        "1️⃣ PUESTO #1", "2️⃣ PUESTO #2", "3️⃣ PUESTO #3", "4️⃣ PUESTO #4", "5️⃣ PUESTO #5",
        "6️⃣ PUESTO #6", "7️⃣ PUESTO #7", "8️⃣ PUESTO #8", "9️⃣ PUESTO #9", "🔟 PUESTO #10"
    ]
    nuevos_ids = []

    for idx, item in enumerate(top_mes):
        etiqueta = puestos[idx] if idx < len(puestos) else f"🏅 PUESTO #{idx + 1}"
        anio_txt = f" ({item['anio']})" if item["anio"] and item["anio"] not in item["titulo"] else ""

        if item["es_serie"]:
            if item["temporada"] == "Miniserie":
                tipo_txt = "Miniserie"
            elif item["temporada"]:
                tipo_txt = f"Serie · {item['temporada']}"
            else:
                tipo_txt = "Serie"
        else:
            tipo_txt = "Película"

        hashtags = " ".join(HASHTAGS_PLATAFORMA.get(p, f"#{p.replace(' ', '')}") for p in item["plataformas"])

        ficha = (
            f"<b>{etiqueta}</b>\n"
            f"📺 {hashtags}\n"
            f"🎬 <b>{item['titulo']}</b>{anio_txt}\n"
            f"🎞️ <b>Tipo:</b> {tipo_txt}\n"
            f"🎭 <b>Género:</b> {item['generos']}\n"
            f"⭐ <b>Calificación:</b> {item['nota_str']}\n"
            f"🔗 <a href=\"{item['url']}\">Ver ficha en FilmAffinity</a>"
        )

        if item["poster"]:
            mid = enviar_telegram_foto(item["poster"], ficha)
        else:
            mid = enviar_telegram_mensaje(ficha)

        if mid:
            mensajes_nuevos.append(mid)

        nuevos_ids.append(item["id"])
        time.sleep(1.5)

    guardar_historial(nuevos_ids)
    guardar_mensajes_enviados(mensajes_nuevos)
    print(f"Publicación completada con {len(nuevos_ids)} recomendaciones y {len(mensajes_nuevos)} mensajes registrados.")


if __name__ == "__main__":
    main()
