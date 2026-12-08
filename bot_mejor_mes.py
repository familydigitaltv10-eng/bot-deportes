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

PLATAFORMAS = {
    "Netflix": "https://www.filmaffinity.com/es/cat_new_netflix.html",
    "Prime Video": "https://www.filmaffinity.com/es/cat_new_amazon.html",
    "Max": "https://www.filmaffinity.com/es/cat_new_hbo.html",
    "Disney+": "https://www.filmaffinity.com/es/cat_new_disney.html",
    "Movistar Plus+": "https://www.filmaffinity.com/es/cat_new_movistar.html",
    "Apple TV+": "https://www.filmaffinity.com/es/cat_new_apple_tv.html",
    "SkyShowtime": "https://www.filmaffinity.com/es/cat_new_skyshowtime.html"
}

# Catálogos adicionales de FilmAffinity donde aparecen grandes estrenos comerciales y éxitos recientes
CATALOGOS_COMERCIALES_EXTRA = [
    ("Streaming", "https://www.filmaffinity.com/es/cat_new_th_es.html"),
    ("Streaming", "https://www.filmaffinity.com/es/topgen.php?genre=&chv=0&orderby=avg&movietype=movie%7C&country=&fromyear=2026&toyear=2026&ratingcount=2&runtimemin=0&runtimemax=4"),
]

HASHTAGS_PLATAFORMA = {
    "Netflix": "#Netflix",
    "Prime Video": "#PrimeVideo",
    "Max": "#Max",
    "Disney+": "#DisneyPlus",
    "Movistar Plus+": "#MovistarPlus",
    "Apple TV+": "#AppleTVPlus",
    "SkyShowtime": "#SkyShowtime"
}

ALIASES_PLATAFORMA = {
    "Netflix": ["netflix"],
    "Prime Video": ["prime video", "amazon prime", "amazon"],
    "Max": ["hbo max", "max", "hbo"],
    "Disney+": ["disney+", "disney plus", "disney"],
    "Movistar Plus+": ["movistar plus+", "movistar+", "movistar plus", "movistar"],
    "Apple TV+": ["apple tv+", "apple tv plus", "apple tv"],
    "SkyShowtime": ["skyshowtime", "sky showtime"]
}

FLIXPATROL_SLUGS = {
    "Netflix": "netflix",
    "Prime Video": "amazon-prime",
    "Max": "hbo",
    "Disney+": "disney",
    "Apple TV+": "apple-tv",
    "SkyShowtime": "skyshowtime"
}

GENEROS_EXCLUIDOS = {
    "documental", "falso documental", "mockumentary", "spin-off",
    "monólogo", "stand-up", "concierto", "reality", "telefilm",
    "mediometraje", "cortometraje", "religión", "biblia",
    "telenovela", "soap opera", "variedades"
}

GENEROS_IGNORAR_ETIQUETA = {
    "serie de tv", "miniserie de tv", "película de tv"
}

PAISES_EXCLUIDOS = {
    "india", "china", "corea del sur", "japón", "tailandia",
    "filipinas", "indonesia", "taiwán", "hong kong", "turquía",
    "egipto", "nigeria", "pakistán", "argentina"
}

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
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


def normalizar_titulo_clave(texto):
    """Normaliza un título para cruzar popularidad de FlixPatrol con candidatos de FilmAffinity."""
    if not texto:
        return ""
    limpio = re.sub(r"\([^)]*\)", "", texto.lower())
    limpio = re.sub(r"[:\-–—·]+", " ", limpio)
    limpio = re.sub(r"[^a-z0-9áéíóúñü\s]", "", limpio)
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio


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


def cumple_mes_estreno(soup, mes_obj, anio_obj, mes_confirmado_catalogo=False, es_serie_calendario=False, es_trending_fp=False):
    """
    Revisa las fechas de estreno en la ficha de FilmAffinity:
    - En películas o estrenos generales exige coincidencia con el mes objetivo.
    - En series del calendario mensual (calendar-tv.php) o títulos verificados en el Top 10
      mensual de FlixPatrol España, permite entrar aunque la ficha muestre el año original
      de temporadas previas.
    """
    if es_serie_calendario or es_trending_fp:
        return True

    zonas_fecha = soup.select(
        "dl.movie-info, div.movie-info, dd, .rdate, .release-dates, .streaming-info, #left-column"
    )
    texto_info = " ".join(el.get_text(" ", strip=True) for el in zonas_fecha)
    fechas = extraer_fechas_de_texto(texto_info, anio_defecto=None)

    fechas_anio_obj = [mes for mes, anio in fechas if anio == anio_obj]
    if fechas_anio_obj:
        if mes_obj in fechas_anio_obj:
            return True
        return False

    return True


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
    """Intenta borrar los mensajes del mes anterior sin detenerse si alguno supera el límite de 48h de Telegram."""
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
                print(f"  [OMITIDO] No se pudo borrar msg {mid} (HTTP {r.status_code}, probablemente >48h)")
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


def obtener_elemento_tarjeta(enlace_a):
    """Devuelve el bloque contenedor de la tarjeta en el listado o calendario."""
    return enlace_a.find_parent(
        lambda tag: tag.name in ("div", "li", "tr", "article") and any(
            c in " ".join(tag.get("class", []))
            for c in ("movie-card", "mc-right", "mc-info-container", "fa-shadow", "item-wrapper", "cat-item", "cal-item", "tv-item")
        )
    )


def obtener_contexto_tarjeta(enlace_a):
    """Lee el bloque completo de la tarjeta de esa película/serie en el listado de novedades."""
    tarjeta = obtener_elemento_tarjeta(enlace_a)
    if tarjeta:
        return tarjeta.get_text(" ", strip=True)
    return enlace_a.get_text(" ", strip=True)


def detectar_plataformas_en_texto(texto):
    """Detecta plataformas en texto visible, atributos alt/title/data-platform o clases de logos."""
    if not texto:
        return []
    t = texto.lower()
    encontradas = []
    for plat, aliases in ALIASES_PLATAFORMA.items():
        for alias in aliases:
            if re.search(rf"(?<![a-z0-9+]){re.escape(alias)}(?![a-z0-9+])", t):
                encontradas.append(plat)
                break
    return encontradas


def detectar_plataformas_en_tarjeta(enlace_a, soup_ficha=None):
    """Busca la plataforma en la tarjeta del calendario/catálogo y, si falta, en la ficha."""
    plataformas = []

    def _agregar(lista_plats):
        for p in lista_plats:
            if p not in plataformas:
                plataformas.append(p)

    tarjeta = obtener_elemento_tarjeta(enlace_a)
    if tarjeta:
        _agregar(detectar_plataformas_en_texto(tarjeta.get_text(" ", strip=True)))
        for el in tarjeta.find_all(["img", "span", "a", "div"]):
            attrs_txt = " ".join(filter(None, [
                el.get("alt", ""),
                el.get("title", ""),
                el.get("aria-label", ""),
                el.get("data-platform", ""),
                el.get("data-provider", ""),
                " ".join(el.get("class", []))
            ]))
            _agregar(detectar_plataformas_en_texto(attrs_txt))

    if not plataformas and soup_ficha is not None:
        zonas_plat = soup_ficha.select(
            ".streaming-info, .where-to-watch, .providers, .vod-box, .fa-vod, [class*='vod'], [class*='stream'], [class*='platform']"
        )
        for zona in zonas_plat:
            _agregar(detectar_plataformas_en_texto(zona.get_text(" ", strip=True)))
            for img in zona.find_all("img"):
                _agregar(detectar_plataformas_en_texto(" ".join(filter(None, [
                    img.get("alt", ""),
                    img.get("title", ""),
                    img.get("src", "")
                ]))))

        if not plataformas:
            _agregar(detectar_plataformas_en_texto(soup_ficha.get_text(" ", strip=True)))

    return plataformas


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


def obtener_popularidad_flixpatrol(mes_obj, anio_obj):
    """
    Consulta los rankings mensuales de FlixPatrol en España para el mes objetivo
    y devuelve un diccionario:
    {titulo_normalizado: {"titulo_raw": str, "mejor_puesto": int, "plataformas": list, "es_serie": bool|None}}.
    """
    periodo = f"{anio_obj}-{mes_obj:02d}"
    popularidad = {}
    print(f"Consultando popularidad mensual en FlixPatrol España ({periodo})...")

    for plataforma, slug in FLIXPATROL_SLUGS.items():
        url = f"https://flixpatrol.com/top10/{slug}/spain/{periodo}/"
        try:
            r = requests.get(url, headers=HEADERS, timeout=12)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")

            for fila in soup.select("table tr, div.card"):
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

                es_serie_fp = None
                tabla_padre = fila.find_parent(["table", "section", "div"])
                if tabla_padre:
                    heading = tabla_padre.find_previous(["h2", "h3", "h4"])
                    if heading:
                        h_txt = heading.get_text(" ", strip=True).lower()
                        if any(w in h_txt for w in ("tv", "series", "show")):
                            es_serie_fp = True
                        elif "movie" in h_txt or "película" in h_txt:
                            es_serie_fp = False

                entry = popularidad.setdefault(
                    clave,
                    {
                        "titulo_raw": titulo_raw,
                        "mejor_puesto": pos,
                        "plataformas": [],
                        "es_serie": es_serie_fp,
                        "puntos_fp": 0
                    }
                )
                if pos < entry["mejor_puesto"]:
                    entry["mejor_puesto"] = pos
                entry["puntos_fp"] += (11 - pos)
                if plataforma not in entry["plataformas"]:
                    entry["plataformas"].append(plataforma)
                if entry["es_serie"] is None and es_serie_fp is not None:
                    entry["es_serie"] = es_serie_fp

            time.sleep(0.25)
        except Exception as e:
            print(f"  [AVISO] FlixPatrol {plataforma}: {e}")

    print(f"  Títulos detectados en tops mensuales de FlixPatrol: {len(popularidad)}")
    return popularidad


def calcular_bonus_popularidad(titulo, popularidad_map):
    """Devuelve (bonus, puesto, plataformas_fp) priorizando lo más visto en España el último mes."""
    clave = normalizar_titulo_clave(titulo)
    if not clave or not popularidad_map:
        return 0.0, None, []

    datos = popularidad_map.get(clave)
    if not datos:
        for k, v in popularidad_map.items():
            if len(k) >= 5 and (k in clave or clave in k):
                datos = v
                break

    if not datos:
        return 0.0, None, []

    puesto = datos["mejor_puesto"]
    pts_fp = datos.get("puntos_fp", 11 - min(puesto, 10))
    # Bonificación alta para títulos más vistos en España (puestos altos y presencia multiplataforma)
    bonus_puesto = max(1.0, (11 - min(puesto, 10)) * 0.28)
    bonus_acumulado = min(pts_fp * 0.06, 1.8)
    bonus = round(bonus_puesto + bonus_acumulado, 3)
    return bonus, puesto, datos.get("plataformas", [])


def buscar_ficha_filmaffinity_por_titulo(titulo, anio_minimo):
    """Busca en FilmAffinity un título de FlixPatrol y devuelve el film_id más probable."""
    variantes = [titulo]
    base = re.split(r"[:\-–—]", titulo)[0].strip()
    if base and base.lower() != titulo.lower() and len(base) >= 3:
        variantes.append(base)

    for consulta in variantes:
        q = urllib.parse.quote_plus(consulta)
        url_search = f"https://www.filmaffinity.com/es/search.php?stext={q}&stype=title"
        res_id = _buscar_fa_query(url_search, consulta, anio_minimo)
        if res_id:
            return res_id
    return None


def _buscar_fa_query(url_search, titulo, anio_minimo):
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

            for tarjeta in soup.select("div.se-it, div.movie-card, div.mc-right")[:8]:
                a = tarjeta.select_one("a[href*='/es/film']")
                if not a:
                    continue
                m = re.search(r"/es/film(\d+)\.html", a.get("href", ""))
                if not m:
                    continue
                fid = m.group(1)
                txt_card = tarjeta.get_text(" ", strip=True)
                tit_card = normalizar_titulo_clave(a.get_text(" ", strip=True))

                m_anio = re.search(r"\b(19\d{2}|20\d{2})\b", txt_card)
                anio_card = int(m_anio.group(1)) if m_anio else 0

                puntos = 0
                if tit_card == clave_obj:
                    puntos += 5
                elif clave_obj and (clave_obj in tit_card or tit_card in clave_obj):
                    puntos += 3

                if anio_card >= anio_minimo:
                    puntos += 3
                elif anio_card >= anio_minimo - 2:
                    puntos += 1

                if puntos > mejor_puntos:
                    mejor_puntos = puntos
                    mejor_id = fid

            return mejor_id if mejor_puntos >= 3 else None
        except Exception:
            return None




def obtener_detalles_ficha(
    url_ficha,
    anio_minimo_peli,
    posicion_cat,
    mes_obj,
    anio_obj,
    contexto_catalogo="",
    mes_confirmado_catalogo=False,
    es_serie_calendario=False,
    enlace_origen=None,
    popularidad_map=None,
    es_trending_fp=False
):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        titulo, es_serie, temporada = limpiar_titulo(soup)
        if es_serie_calendario:
            es_serie = True

        if not temporada and contexto_catalogo:
            temp_cat = extraer_temporada(contexto_catalogo)
            if temp_cat:
                temporada = temp_cat
                es_serie = True

        if not cumple_mes_estreno(soup, mes_obj, anio_obj, mes_confirmado_catalogo, es_serie_calendario, es_trending_fp):
            return None

        generos = []
        for g in soup.select("dd.card-genres a"):
            txt = g.get_text(strip=True)
            if not txt:
                continue
            txt_low = txt.lower()
            if txt_low in GENEROS_EXCLUIDOS or any(ex in txt_low for ex in ("falso documental", "spin-off", "documental")):
                return None
            if txt.lower() in GENEROS_IGNORAR_ETIQUETA:
                es_serie = True
                if "miniserie" in txt.lower() and not temporada:
                    temporada = "Miniserie"
                continue
            generos.append(txt)

        if es_serie and not temporada:
            sinopsis_tag = soup.find("dd", itemprop="description")
            if sinopsis_tag:
                temporada = extraer_temporada(sinopsis_tag.get_text(" ", strip=True))

        # Bloquear sitcoms/series eternas de archivo (>= 7 temporadas, como Big Bang o La que se avecina)
        if es_serie and temporada:
            m_t_num = re.search(r"(\d+)", temporada)
            if m_t_num and int(m_t_num.group(1)) >= 7:
                return None

        anio_tag = soup.find("dd", itemprop="datePublished")
        anio_str = anio_tag.get_text(strip=True) if anio_tag else ""
        m_anio = re.search(r"(19\d{2}|20\d{2})", anio_str)
        anio_num = int(m_anio.group(1)) if m_anio else 0

        # En cine exigir estreno reciente para evitar clásicos de catálogo antiguo
        if not es_serie and anio_num > 0 and anio_num < (anio_obj - 2):
            return None
        # En series sin confirmación de calendario ni Top 10 FlixPatrol, exigir año reciente
        if es_serie and not es_serie_calendario and not es_trending_fp and anio_num < anio_obj and not mes_confirmado_catalogo:
            return None

        rating_tag = soup.find("div", id="movie-rat-avg")
        if not rating_tag:
            return None
        nota_txt = rating_tag.get_text(strip=True).replace(",", ".")
        try:
            nota = float(nota_txt)
        except ValueError:
            return None

        votos = obtener_votos(soup)
        bonus_popularidad, puesto_fp, plats_fp = calcular_bonus_popularidad(titulo, popularidad_map)
        en_top_fp = es_trending_fp or (puesto_fp is not None)

        # Ajuste de calado comercial:
        # - En series de calendario sin Top FlixPatrol: bajar de 1500 a 400 votos para que entren estrenos recientes de plataforma (ej. Tierra de mafiosos, Tulsa King, Outlander)
        # - En títulos de Top FlixPatrol: mantener umbral accesible (>= 60 votos, nota >= 5,4)
        # - En catálogo general: subir ligeramente votos mínimos a 250 para priorizar títulos con mayor tirón
        # Bloquear series de catálogo antiguo (anteriores a 3 años) salvo que figuren en el Top mensual de FlixPatrol España
        if es_serie and anio_num > 0 and anio_num < (anio_obj - 2) and not en_top_fp:
            return None

        generos_txt_lower = " ".join(generos).lower()
        if any(nicho in generos_txt_lower for nicho in ("cocina", "gastronomía")) and not en_top_fp:
            return None

        # Filtro equilibrado de interés general y calidad asegurando que entren películas y series comerciales
        if not es_serie:
            if en_top_fp:
                if votos < 80:
                    return None
                nota_minima = 6.0
            else:
                if votos < 250:
                    return None
                nota_minima = 6.3
        elif es_serie_calendario and not en_top_fp:
            if votos > 0 and votos < 200:
                return None
            nota_minima = 6.3
        elif en_top_fp:
            if votos > 0 and votos < 50:
                return None
            nota_minima = 6.2
        else:
            if votos > 0 and votos < 80:
                return None
            nota_minima = 6.3

        if nota < nota_minima:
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

        plats_ficha = []
        if enlace_origen is not None:
            plats_ficha = detectar_plataformas_en_tarjeta(enlace_origen, soup)
        else:
            plats_ficha = detectar_plataformas_en_tarjeta(
                BeautifulSoup(f"<a>{contexto_catalogo}</a>", "html.parser").a, soup
            )
        for p in plats_fp:
            if p not in plats_ficha:
                plats_ficha.append(p)

        # Priorizar ante todo lo más visto en España el último mes (ranking España + volumen de audiencia/votos)
        bonus_votos = min(votos / 300.0, 3.5) if votos > 0 else 0.0
        bonus_portada = max(0.0, (15 - posicion_cat) * 0.04)
        bonus_anio_actual = 0.5 if anio_num == anio_obj else (-0.4 if anio_num < (anio_obj - 1) else 0.0)
        bonus_fp_extra = round(bonus_popularidad * 1.5, 3) if en_top_fp else 0.0
        score_ranking = round((nota * 0.65) + bonus_votos + bonus_portada + bonus_fp_extra + bonus_anio_actual, 3)

        return {
            "titulo": titulo,
            "es_serie": es_serie,
            "temporada": temporada,
            "anio": str(anio_num) if anio_num else "",
            "nota": nota,
            "votos": votos,
            "puesto_fp": puesto_fp,
            "score": score_ranking,
            "nota_str": nota_txt.replace(".", ","),
            "generos": " · ".join(generos[:3]) if generos else ("Serie" if es_serie else "Cine"),
            "poster": poster_url,
            "url": url_ficha,
            "plataformas_detectadas": plats_ficha
        }
    except Exception as e:
        print(f"[ERROR] Ficha {url_ficha}: {e}")
        return None


def incorporar_candidatos_flixpatrol(mes_obj, anio_obj, enviados, candidatos, anio_minimo_peli, popularidad_map):
    """
    Incorpora títulos que estuvieron en los Top 10 mensuales de FlixPatrol España
    ampliando hasta los 40 mejores puestos para capturar tanto cine como series comerciales.
    """
    if not popularidad_map:
        return

    print("Incorporando candidatos destacados de FlixPatrol España...")
    claves_existentes = {normalizar_titulo_clave(c["titulo"]) for c in candidatos.values()}
    ordenados_fp = sorted(popularidad_map.items(), key=lambda kv: (-kv[1].get("puntos_fp", 0), kv[1]["mejor_puesto"]))

    procesados = 0
    for clave, datos in ordenados_fp:
        if procesados >= 50:
            break
        if any(clave == ex or (len(clave) >= 5 and (clave in ex or ex in clave)) for ex in claves_existentes):
            continue

        procesados += 1
        titulo_busqueda = datos["titulo_raw"]
        time.sleep(0.4)
        film_id = buscar_ficha_filmaffinity_por_titulo(titulo_busqueda, anio_minimo_peli)
        if not film_id or film_id in enviados or film_id in candidatos:
            continue

        time.sleep(0.4)
        url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
        info = obtener_detalles_ficha(
            url_ficha,
            anio_minimo_peli,
            posicion_cat=datos["mejor_puesto"],
            mes_obj=mes_obj,
            anio_obj=anio_obj,
            contexto_catalogo=" ".join(datos["plataformas"]),
            mes_confirmado_catalogo=True,
            es_serie_calendario=False,
            popularidad_map=popularidad_map,
            es_trending_fp=True
        )
        if info:
            if datos.get("es_serie") is not None:
                info["es_serie"] = datos["es_serie"]
            info["id"] = film_id
            plats_finales = datos["plataformas"] or info.pop("plataformas_detectadas", [])
            info.pop("plataformas_detectadas", None)
            info["plataformas"] = plats_finales if plats_finales else ["Streaming"]
            candidatos[film_id] = info
            claves_existentes.add(normalizar_titulo_clave(info["titulo"]))
            tipo_lbl = "SERIE" if info["es_serie"] else "PELI"
            temp_log = f" [{info['temporada']}]" if info["temporada"] else ""
            print(
                f"  [FP-TOP10][{tipo_lbl}] {info['titulo']}{temp_log} ({info['anio']}) - "
                f"Nota: {info['nota_str']} ({info['votos']} votos | FP #{datos['mejor_puesto']}) - {', '.join(info['plataformas'])}"
            )


def consultar_calendario_series_filmaffinity(mes_obj, anio_obj, enviados, candidatos, anio_minimo_peli, popularidad_map=None):
    """Consulta calendar-tv.php?date=YYYY-MM de FilmAffinity para capturar temporadas que regresan el mes objetivo."""
    url_cal = f"https://www.filmaffinity.com/es/calendar-tv.php?date={anio_obj}-{mes_obj:02d}"
    print(f"Consultando calendario mensual de series FilmAffinity ({anio_obj}-{mes_obj:02d})...")
    try:
        r = requests.get(url_cal, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"  [AVISO] calendario-tv devolvió {r.status_code}")
            return
        soup = BeautifulSoup(r.text, "html.parser")
        vistos_cal = set()

        for a in soup.select("a[href*='/es/film']"):
            href = a.get("href", "")
            m = re.search(r"/es/film(\d+)\.html", href)
            if not m:
                continue
            film_id = m.group(1)
            if film_id in enviados or film_id in vistos_cal:
                continue
            vistos_cal.add(film_id)

            if len(vistos_cal) > 85:
                break

            ctx = obtener_contexto_tarjeta(a)
            plats_detectadas = detectar_plataformas_en_tarjeta(a)

            if film_id in candidatos:
                candidatos[film_id]["es_serie"] = True
                if not candidatos[film_id]["temporada"]:
                    temp_nueva = extraer_temporada(ctx)
                    if temp_nueva:
                        candidatos[film_id]["temporada"] = temp_nueva
                for p in plats_detectadas:
                    if p not in candidatos[film_id]["plataformas"]:
                        if candidatos[film_id]["plataformas"] == ["Streaming"]:
                            candidatos[film_id]["plataformas"] = []
                        candidatos[film_id]["plataformas"].append(p)
                continue

            time.sleep(0.35)
            url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
            info = obtener_detalles_ficha(
                url_ficha,
                anio_minimo_peli,
                posicion_cat=6,
                mes_obj=mes_obj,
                anio_obj=anio_obj,
                contexto_catalogo=ctx,
                mes_confirmado_catalogo=True,
                es_serie_calendario=True,
                enlace_origen=a,
                popularidad_map=popularidad_map
            )
            if info:
                info["id"] = film_id
                plats_finales = info.pop("plataformas_detectadas", []) or plats_detectadas
                info["plataformas"] = plats_finales if plats_finales else ["Streaming"]
                candidatos[film_id] = info
                temp_log = f" [{info['temporada']}]" if info["temporada"] else ""
                fp_log = f" | FP #{info['puesto_fp']}" if info.get("puesto_fp") else ""
                print(f"  [CAL-TV][SERIE] {info['titulo']}{temp_log} ({info['anio']}) - Nota: {info['nota_str']} ({info['votos']} votos{fp_log}) - {', '.join(info['plataformas'])}")

    except Exception as e:
        print(f"[ERROR] Calendario series FilmAffinity: {e}")


def recopilar_candidatos():
    enviados = cargar_historial()
    candidatos = {}
    mes_obj, anio_obj = obtener_mes_objetivo()
    anio_minimo_peli = anio_obj - 1
    popularidad_map = obtener_popularidad_flixpatrol(mes_obj, anio_obj)

    for plataforma, url_cat in PLATAFORMAS.items():
        print(f"Analizando {plataforma}...")
        try:
            r = requests.get(url_cat, headers=HEADERS, timeout=15)
            soup = BeautifulSoup(r.text, "html.parser")
            vistos_plat = set()
            mes_bloque_actual = None

            for nodo in soup.select("h2, h3, div.date, span.date, div.rdate-cat, div.cat-date, a[href*='/es/film']"):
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
                posicion_cat = len(vistos_plat)

                if posicion_cat > 80:
                    break

                contexto_cat = obtener_contexto_tarjeta(nodo)
                fechas_tarjeta = extraer_fechas_de_texto(contexto_cat, anio_defecto=anio_obj)
                meses_tarjeta = [mes for mes, anio in fechas_tarjeta if anio == anio_obj]

                if meses_tarjeta and (mes_obj not in meses_tarjeta):
                    continue

                mes_confirmado = (mes_bloque_actual == mes_obj) or (mes_obj in meses_tarjeta)

                url_completa = f"https://www.filmaffinity.com/es/film{film_id}.html"
                if film_id in candidatos:
                    if candidatos[film_id]["plataformas"] == ["Streaming"]:
                        candidatos[film_id]["plataformas"] = []
                    if plataforma not in candidatos[film_id]["plataformas"]:
                        candidatos[film_id]["plataformas"].append(plataforma)
                    if not candidatos[film_id]["temporada"]:
                        temp_nueva = extraer_temporada(contexto_cat)
                        if temp_nueva:
                            candidatos[film_id]["temporada"] = temp_nueva
                            candidatos[film_id]["es_serie"] = True
                    continue

                time.sleep(0.4)
                info = obtener_detalles_ficha(
                    url_completa, anio_minimo_peli, posicion_cat,
                    mes_obj, anio_obj, contexto_cat, mes_confirmado,
                    enlace_origen=nodo,
                    popularidad_map=popularidad_map
                )
                if info:
                    info["id"] = film_id
                    info.pop("plataformas_detectadas", None)
                    info["plataformas"] = [plataforma]
                    candidatos[film_id] = info
                    tipo_lbl = "SERIE" if info["es_serie"] else "PELI"
                    temp_log = f" [{info['temporada']}]" if info["temporada"] else ""
                    fp_log = f" | FP #{info['puesto_fp']}" if info.get("puesto_fp") else ""
                    print(f"  [OK][{tipo_lbl}] {info['titulo']}{temp_log} ({info['anio']}) - Nota: {info['nota_str']} ({info['votos']} votos{fp_log}) - {plataforma}")

        except Exception as e:
            print(f"[ERROR] Plataforma {plataforma}: {e}")

    for etiqueta_plat, url_extra in CATALOGOS_COMERCIALES_EXTRA:
        print(f"Analizando catálogo extra ({etiqueta_plat})...")
        try:
            r = requests.get(url_extra, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            vistos_ext = set()
            for a in soup.select("a[href*='/es/film']"):
                href = a.get("href", "")
                m = re.search(r"/es/film(\d+)\.html", href)
                if not m:
                    continue
                film_id = m.group(1)
                if film_id in enviados or film_id in vistos_ext or film_id in candidatos:
                    continue
                vistos_ext.add(film_id)
                if len(vistos_ext) > 30:
                    break
                ctx = obtener_contexto_tarjeta(a)
                plats_det = detectar_plataformas_en_tarjeta(a)
                time.sleep(0.35)
                url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
                info = obtener_detalles_ficha(
                    url_ficha, anio_minimo_peli, len(vistos_ext),
                    mes_obj, anio_obj, ctx, mes_confirmado_catalogo=False,
                    enlace_origen=a, popularidad_map=popularidad_map
                )
                if info and not info["es_serie"] and (info.get("puesto_fp") or info["votos"] >= 250):
                    info["id"] = film_id
                    plats_finales = info.pop("plataformas_detectadas", []) or plats_det
                    info["plataformas"] = plats_finales if plats_finales else ["Streaming"]
                    candidatos[film_id] = info
                    print(f"  [EXTRA][PELI] {info['titulo']} ({info['anio']}) - Nota: {info['nota_str']} ({info['votos']} votos) - {', '.join(info['plataformas'])}")
        except Exception as e:
            print(f"[ERROR] Catálogo extra: {e}")

    consultar_calendario_series_filmaffinity(mes_obj, anio_obj, enviados, candidatos, anio_minimo_peli, popularidad_map)
    incorporar_candidatos_flixpatrol(mes_obj, anio_obj, enviados, candidatos, anio_minimo_peli, popularidad_map)

    pelis = sorted([x for x in candidatos.values() if not x["es_serie"]], key=lambda x: x["score"], reverse=True)
    series = sorted([x for x in candidatos.values() if x["es_serie"]], key=lambda x: x["score"], reverse=True)

    print(f"\nResumen de candidatos válidos -> Películas: {len(pelis)} | Series: {len(series)}")

    # Selección estricta equilibrada: 5 películas y 5 series (10 en total)
    top_pelis = pelis[:5]
    top_series = series[:5]
    seleccion = top_pelis + top_series

    if len(seleccion) < 10:
        usados = {x["id"] for x in seleccion}
        resto = sorted([x for x in candidatos.values() if x["id"] not in usados], key=lambda x: x["score"], reverse=True)
        seleccion.extend(resto[: 10 - len(seleccion)])

    # Intercalar o mantener ordenados los 5 de cine y 5 de serie según su score dentro de cada bloque
    seleccion = seleccion[:10]
    n_p = sum(1 for x in seleccion if not x["es_serie"])
    n_s = sum(1 for x in seleccion if x["es_serie"])
    print(f"Selección final equilibrada: {n_p} películas y {n_s} series (total: {len(seleccion)})")

    print("\n=== TOP 10 DEFINITIVO A PUBLICAR ===")
    for idx, item in enumerate(seleccion, 1):
        tipo_lbl = "SERIE" if item["es_serie"] else "PELI"
        temp_lbl = f" · {item['temporada']}" if item["temporada"] else ""
        plats_lbl = ", ".join(item["plataformas"])
        fp_lbl = f" | FP #{item['puesto_fp']}" if item.get("puesto_fp") else ""
        print(
            f"  #{idx:02d} [{tipo_lbl}{temp_lbl}] {item['titulo']} ({item['anio']}) | "
            f"Nota: {item['nota_str']} | Votos: {item['votos']}{fp_lbl} | Score: {item['score']} | {plats_lbl}"
        )
    print("====================================\n")

    return seleccion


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


def enviar_telegram_foto(poster_url, caption):
    caption_seguro = (caption or "")[:1020]
    if poster_url and poster_url.startswith("http"):
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
        payload = {
            "chat_id": CHAT_ID,
            "message_thread_id": THREAD_ID,
            "photo": poster_url,
            "caption": caption_seguro,
            "parse_mode": "HTML"
        }
        try:
            r = requests.post(url, json=payload, timeout=20)
            if r.status_code == 200:
                data = r.json()
                msg_id = data.get("result", {}).get("message_id")
                print("Foto Telegram:", r.status_code, "ID:", msg_id)
                return msg_id
            print(f"[AVISO] Fallo con foto ({r.status_code}), enviando texto...")
        except Exception as e:
            print(f"[AVISO] Excepción con foto ({e}), enviando texto...")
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
        f"🏆 <b>TOP {total} · LO MEJOR DE {nombre_mes}</b>\n\n"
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
        else:
            print(f"[AVISO] No se registró '{item['titulo']}' en el historial porque falló el envío a Telegram.")

        time.sleep(1.5)

    guardar_historial(nuevos_ids)
    guardar_mensajes_enviados(mensajes_nuevos)
    print(f"Publicación completada con {len(nuevos_ids)} recomendaciones y {len(mensajes_nuevos)} mensajes registrados.")


if __name__ == "__main__":
    main()
