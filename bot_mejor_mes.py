import os
import re
import json
import time
import html
import math
import calendar
import urllib.parse
import requests
from datetime import datetime, date, timedelta
from bs4 import BeautifulSoup

# Configuración desde los Secrets de GitHub
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TMDB_API_KEY = os.environ.get("TMDB_API_KEY")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "-1003017550533")
THREAD_ID = 3129

HISTORIAL_FILE = "recomendados_enviados.txt"
MENSAJES_FILE = "mensajes_mejor_mes.txt"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9"
}

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w500"

# Proveedores principales de streaming en España en TMDB:
# 8=Netflix, 119=Prime Video, 337=Disney+, 149=Movistar Plus+, 350=Apple TV+, 1773=SkyShowtime, 1899=Max
TMDB_PROVIDERS_ES = "8|119|337|149|350|1773|1899"
TMDB_PROVIDERS_ES_NACIONAL = "8|119|337|149|350|1773|1899|63|62"

PROVIDER_IDS_PERMITIDOS = {
    8, 119, 9, 337, 149, 350, 2, 1773, 1899, 384, 63, 62, 194
}

NOMBRES_PLATAFORMAS = {
    8: "Netflix",
    119: "Prime Video",
    9: "Prime Video",
    337: "Disney+",
    149: "Movistar Plus+",
    350: "Apple TV+",
    2: "Apple TV+",
    1773: "SkyShowtime",
    1899: "Max",
    384: "Max",
    63: "Filmin",
    62: "Atresplayer",
    194: "Rakuten TV"
}

# Categorías de estrenos destacados en streaming de FilmAffinity España
FA_PLATAFORMAS_CATS = [
    ("new_netflix", "Netflix"),
    ("new_amazon_es", "Prime Video"),
    ("new_movistar_f", "Movistar Plus+"),
    ("new_hbomax", "Max"),
    ("disneyplus", "Disney+"),
    ("apple_tv_plus", "Apple TV+"),
    ("skyshowtime", "SkyShowtime")
]

# Géneros vetados en TMDB:
# 99=Documental, 10763=News, 10764=Reality, 10766=Soap/Telenovela, 10767=Talk, 10770=Película de TV
TMDB_GENRES_EXCLUIDOS = {99, 10763, 10764, 10766, 10767, 10770}

# Países vetados (código ISO 3166-1)
PAISES_ISO_EXCLUIDOS = {
    "IN", "CN", "KR", "JP", "TH", "PH", "ID", "TW", "HK", "TR",
    "EG", "NG", "PK", "AR", "NO", "SE", "DK", "FI", "IS", "NL",
    "BE", "PL", "RO", "BD", "IQ", "IR", "IL", "LB", "MA", "CO",
    "CL", "PE", "VE", "BR", "MX"
}

# Títulos vetados explícitamente por ser producciones no españolas (ej. ViX/México)
TITULOS_VETADOS = {
    "timbiriche",
    "timbiriche la musica es parte de ti",
    "timbiriche la música es parte de ti"
}

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]

ICONOS_PUESTO = {
    1: "🥇",
    2: "🥈",
    3: "🥉",
    4: "4️⃣",
    5: "5️⃣",
    6: "6️⃣",
    7: "7️⃣",
    8: "8️⃣",
    9: "9️⃣",
    10: "🔟"
}

CUPO_ESPANOL = 3


def obtener_mes_objetivo():
    """Devuelve (mes, año) del mes recién terminado (ej. en diciembre -> noviembre)."""
    hoy = datetime.now()
    if hoy.month == 1:
        return 12, hoy.year - 1
    return hoy.month - 1, hoy.year


def obtener_fin_mes_objetivo(mes_obj, anio_obj):
    """Devuelve la fecha exacta del último día del mes objetivo (ej. 2026-11-30)."""
    ultimo_dia = calendar.monthrange(anio_obj, mes_obj)[1]
    return date(anio_obj, mes_obj, ultimo_dia)


def parsear_fecha_iso(fecha_str):
    if not fecha_str or len(fecha_str) < 10:
        return None
    try:
        return datetime.strptime(fecha_str[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def normalizar_titulo_clave(texto):
    if not texto:
        return ""
    limpio = re.sub(r"\([^)]*\)", "", texto.lower())
    limpio = re.sub(r"[:\-–—·]+", " ", limpio)
    limpio = re.sub(r"[^a-z0-9áéíóúñü\s]", "", limpio)
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio


def _titulo_vetado(titulo):
    clave = normalizar_titulo_clave(titulo)
    return clave in TITULOS_VETADOS or any(v in clave for v in TITULOS_VETADOS)


def cargar_historial():
    """Carga IDs enviados en los últimos 3 meses para evitar repeticiones inmediatas."""
    if not os.path.exists(HISTORIAL_FILE):
        return set()
    hoy = datetime.now()
    ids_recientes = set()
    with open(HISTORIAL_FILE, "r", encoding="utf-8") as f:
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            if "," in raw:
                fid, fecha_str = raw.split(",", 1)
                try:
                    dt = datetime.strptime(fecha_str.strip(), "%Y-%m")
                    meses_dif = (hoy.year - dt.year) * 12 + (hoy.month - dt.month)
                    if meses_dif <= 3:
                        ids_recientes.add(fid.strip())
                except ValueError:
                    ids_recientes.add(fid.strip())
            else:
                ids_recientes.add(raw)
    return ids_recientes


def guardar_historial(ids):
    if not ids:
        return
    periodo = datetime.now().strftime("%Y-%m")
    with open(HISTORIAL_FILE, "a", encoding="utf-8") as f:
        for fid in ids:
            f.write(f"{fid},{periodo}\n")


def post_telegram_con_reintentos(url, json_payload=None, data_payload=None, files_payload=None, timeout=30, max_intentos=4):
    """Envía peticiones a Telegram gestionando automáticamente el límite 429 (Too Many Requests)."""
    for intento in range(1, max_intentos + 1):
        try:
            if files_payload is not None:
                r = requests.post(url, data=data_payload, files=files_payload, timeout=timeout)
            else:
                r = requests.post(url, json=json_payload, timeout=timeout)

            if r.status_code == 200:
                return r

            if r.status_code == 429:
                try:
                    retry_after = int(r.json().get("parameters", {}).get("retry_after", 10))
                except Exception:
                    retry_after = 10
                espera = retry_after + 2
                print(f"  [TELEGRAM 429] Esperando {espera}s (intento {intento}/{max_intentos})...")
                time.sleep(espera)
                continue

            print(f"  [TELEGRAM HTTP {r.status_code}] {r.text[:250]}")
            return r
        except Exception as e:
            print(f"  [AVISO] Error de red con Telegram (intento {intento}/{max_intentos}): {e}")
            time.sleep(3)
    return None


def borrar_mensajes_anteriores():
    if not os.path.exists(MENSAJES_FILE):
        return
    with open(MENSAJES_FILE, "r", encoding="utf-8") as f:
        msg_ids = [line.strip() for line in f if line.strip().isdigit()]

    if not msg_ids:
        return

    print(f"Intentando borrar {len(msg_ids)} mensajes anteriores...")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/deleteMessage"
    for mid in msg_ids:
        r = post_telegram_con_reintentos(
            url,
            json_payload={"chat_id": CHAT_ID, "message_id": int(mid)},
            timeout=10,
            max_intentos=2
        )
        if r and r.status_code == 200:
            print(f"  Borrado msg {mid}: OK")
        else:
            status = r.status_code if r is not None else "ERR"
            print(f"  [OMITIDO] No se pudo borrar msg {mid} (HTTP {status})")
        time.sleep(0.35)


def guardar_mensajes_enviados(msg_ids):
    if not msg_ids:
        return
    with open(MENSAJES_FILE, "w", encoding="utf-8") as f:
        for mid in msg_ids:
            if mid:
                f.write(f"{mid}\n")


def tmdb_get(endpoint, params=None):
    p = dict(params or {})
    p["api_key"] = TMDB_API_KEY
    p.setdefault("language", "es-ES")
    try:
        r = requests.get(f"{TMDB_BASE}/{endpoint}", params=p, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            return r.json()
        print(f"  [TMDB HTTP {r.status_code}] {endpoint}: {r.text[:150]}")
    except Exception as e:
        print(f"  [TMDB ERROR] {endpoint}: {e}")
    return {}


def extraer_plataformas_es(detalle, exigir_streaming=True):
    """
    Obtiene las plataformas de suscripción/streaming en España desde watch/providers.
    Solo toma 'flatrate' para descartar títulos que solo están en cines, alquiler o compra.
    """
    es_data = (detalle.get("watch/providers") or {}).get("results", {}).get("ES", {})
    plataformas = []
    vistos = set()

    for prov in es_data.get("flatrate") or []:
        pid = prov.get("provider_id")
        nombre_raw = (prov.get("provider_name") or "").strip()
        if exigir_streaming and pid not in PROVIDER_IDS_PERMITIDOS and "with ads" not in nombre_raw.lower():
            continue

        nombre = NOMBRES_PLATAFORMAS.get(pid) or nombre_raw
        if not nombre:
            continue
        if "amazon" in nombre.lower() and "prime" in nombre.lower():
            nombre = "Prime Video"
        if "movistar" in nombre.lower():
            nombre = "Movistar Plus+"
        if "apple tv" in nombre.lower():
            nombre = "Apple TV+"
        if "disney" in nombre.lower():
            nombre = "Disney+"
        if "with ads" in nombre.lower() or "con anuncios" in nombre.lower():
            continue

        clave = nombre.lower()
        if clave not in vistos:
            vistos.add(clave)
            plataformas.append(nombre)

    return plataformas[:2]


def extraer_generos_texto(detalle):
    generos = []
    for g in (detalle.get("genres") or [])[:2]:
        nombre = (g.get("name") or "").strip()
        if nombre:
            generos.append(nombre)
    return " · ".join(generos)


def _es_produccion_espanola(detalle):
    """
    Valida producción española evitando coproducciones latinoamericanas/ViX y exigiendo
    presencia real de España (ES) como país de origen o producción.
    """
    titulo = detalle.get("title") or detalle.get("name") or ""
    titulo_orig = detalle.get("original_title") or detalle.get("original_name") or ""
    if _titulo_vetado(titulo) or _titulo_vetado(titulo_orig):
        return False

    networks = [str(n.get("name") or "").lower() for n in (detalle.get("networks") or [])]
    if any(any(vet in n for vet in ("vix", "televisa", "univision", "azteca", "telefe")) for n in networks):
        return False

    origin_countries = [str(c).upper() for c in (detalle.get("origin_country") or []) if c]
    prod_countries = [str(c.get("iso_3166_1") or "").upper() for c in (detalle.get("production_countries") or []) if c.get("iso_3166_1")]

    # Bloquear explícitamente producciones puramente latinoamericanas
    paises_latam = {"MX", "AR", "CO", "CL", "PE", "VE", "BR"}
    if origin_countries and set(origin_countries).issubset(paises_latam):
        return False
    if not origin_countries and prod_countries and set(prod_countries).issubset(paises_latam):
        return False

    # Si es serie o título con redes, mantener exigencia estricta de ES principal
    is_tv = "number_of_seasons" in detalle or "first_air_date" in detalle
    if is_tv:
        lang = (detalle.get("original_language") or "").lower()
        if lang and lang != "es":
            return False
        if origin_countries:
            return origin_countries[0] == "ES"
        if prod_countries:
            return prod_countries[0] == "ES"
        return False

    # En películas, aceptar si ES está en origin_country o production_countries (y no es bloqueada)
    if "ES" in origin_countries or "ES" in prod_countries:
        return True

    return False


def _puntuacion_relevancia_es(item):
    """
    Equilibra popularidad con nota media para que series/películas españolas muy bien
    valoradas (ej. Movistar Plus+ como Celeste) no queden enterradas por popularidad global.
    """
    pop = float(item.get("popularity") or 0.0)
    nota = float(item.get("vote_average") or 0.0)
    votos = int(item.get("vote_count") or 0)
    bono_nota = (nota * 1.8) if votos >= 5 else (nota * 0.5)
    return bono_nota + math.log1p(max(pop, 0.0)) * 2.2


def _serie_activa_en_ventana(detalle, fecha_min, fecha_max):
    """
    Comprueba si la serie estrenó temporada o emitió episodios dentro de [fecha_min, fecha_max].
    Permite series estrenadas en el mes objetivo (ej. noviembre) aunque sigan emitiendo
    capítulos semanales en el mes siguiente (ej. diciembre), y bloquea estrenos exclusivos
    del mes posterior.
    Devuelve (es_valida, fecha_referencia).
    """
    fechas_validas = []

    for season in (detalle.get("seasons") or []):
        if (season.get("season_number") or 0) <= 0:
            continue
        f_season = parsear_fecha_iso(season.get("air_date"))
        if f_season and fecha_min <= f_season <= fecha_max:
            fechas_validas.append(f_season)

    f_first = parsear_fecha_iso(detalle.get("first_air_date"))
    if f_first and fecha_min <= f_first <= fecha_max:
        fechas_validas.append(f_first)

    f_last = parsear_fecha_iso(detalle.get("last_air_date"))
    if f_last and fecha_min <= f_last <= fecha_max:
        fechas_validas.append(f_last)

    if fechas_validas:
        return True, max(fechas_validas)

    if f_first and f_last and f_first <= fecha_max and f_last > fecha_max:
        for season in (detalle.get("seasons") or []):
            if (season.get("season_number") or 0) <= 0:
                continue
            f_season = parsear_fecha_iso(season.get("air_date"))
            if f_season and (fecha_max - timedelta(days=90)) <= f_season <= fecha_max:
                return True, f_season

    return False, None


def _pais_vetado(detalle):
    titulo = detalle.get("title") or detalle.get("name") or ""
    titulo_orig = detalle.get("original_title") or detalle.get("original_name") or ""
    if _titulo_vetado(titulo) or _titulo_vetado(titulo_orig):
        return True
    networks = [str(n.get("name") or "").lower() for n in (detalle.get("networks") or [])]
    if any(any(vet in n for vet in ("vix", "televisa", "univision")) for n in networks):
        return True
    paises = set()
    for c in detalle.get("origin_country") or []:
        paises.add(str(c).upper())
    for c in detalle.get("production_countries") or []:
        iso = c.get("iso_3166_1")
        if iso:
            paises.add(str(iso).upper())
    if not paises:
        return False
    return paises.issubset(PAISES_ISO_EXCLUIDOS)


def descargar_poster_tmdb(poster_path):
    if not poster_path:
        return None, None, None
    for base in (TMDB_IMG_BASE, "https://image.tmdb.org/t/p/original"):
        url = f"{base}{poster_path}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200 and len(r.content) >= 1500:
                if r.content[:2] == b"\xff\xd8":
                    return r.content, "jpg", "image/jpeg"
                if r.content[:4] == b"\x89PNG":
                    return r.content, "png", "image/png"
        except Exception:
            pass
    return None, None, None


def buscar_url_filmaffinity(titulo, anio=0, es_serie=False):
    """Devuelve el enlace directo a la ficha de FilmAffinity (o búsqueda si no hay coincidencia exacta)."""
    fallback = f"https://www.filmaffinity.com/es/search.php?stext={urllib.parse.quote_plus(titulo)}"
    try:
        for stype in ("title", "all"):
            url_search = f"https://www.filmaffinity.com/es/search.php?stext={urllib.parse.quote_plus(titulo)}&stype={stype}"
            r = requests.get(url_search, headers=HEADERS, timeout=12)
            if r.status_code != 200:
                continue

            m_direct = re.search(r"/es/film(\d+)\.html", r.url)
            if m_direct:
                return f"https://www.filmaffinity.com/es/film{m_direct.group(1)}.html"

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
                es_serie_card = any(w in txt_card.lower() for w in ("serie de tv", "miniserie de tv"))

                puntos = 0
                if tit_card == clave_obj:
                    puntos += 5
                elif clave_obj and (clave_obj in tit_card or tit_card in clave_obj):
                    puntos += 3
                if es_serie == es_serie_card:
                    puntos += 2
                if anio and str(anio) in txt_card:
                    puntos += 2

                if puntos > mejor_puntos:
                    mejor_puntos = puntos
                    mejor_id = fid

            if mejor_id and mejor_puntos >= 4:
                return f"https://www.filmaffinity.com/es/film{mejor_id}.html"
            time.sleep(0.25)
    except Exception:
        pass
    return fallback


# ==============================================================================
# FASE 1: CURACIÓN HÍBRIDA DESDE FILMAFFINITY ESPAÑA
# ==============================================================================

def _parsear_numero_fa(texto):
    if not texto:
        return 0
    digitos = re.sub(r"[^\d]", "", texto)
    return int(digitos) if digitos.isdigit() else 0


def _parsear_nota_fa(texto):
    if not texto:
        return 0.0
    limpio = texto.strip().replace(",", ".")
    try:
        val = float(limpio)
        return round(val, 1) if 0.0 < val <= 10.0 else 0.0
    except ValueError:
        return 0.0


def raspar_filmaffinity_streaming():
    """
    Raspa los estrenos destacados ordenados por popularidad (votos en España) en FilmAffinity
    para las principales plataformas de streaming en España.
    """
    catalogo = {}

    for cat_id, nombre_plat in FA_PLATAFORMAS_CATS:
        url = f"https://www.filmaffinity.com/es/countcat.php?id={cat_id}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=14)
            if r.status_code != 200:
                print(f"  [FA AVISO] {nombre_plat} devolvió HTTP {r.status_code}")
                time.sleep(0.5)
                continue

            soup = BeautifulSoup(r.text, "html.parser")
            bloques = soup.select("div.top-movie, li.content, div.movie-card")
            encontrados_plat = 0

            for bloque in bloques[:35]:
                a = bloque.select_one("div.mc-title a[href*='/es/film'], a[href*='/es/film']")
                if not a:
                    continue
                href = a.get("href", "")
                m_id = re.search(r"/es/film(\d+)\.html", href)
                if not m_id:
                    continue

                fa_id = m_id.group(1)
                titulo_raw = a.get_text(" ", strip=True)
                if _titulo_vetado(titulo_raw):
                    continue

                txt_bloque = bloque.get_text(" ", strip=True)
                es_serie = bool(re.search(r"\((?:Serie de TV|Miniserie de TV)\)", titulo_raw, re.I)) or (
                    "serie de tv" in txt_bloque.lower() or "miniserie de tv" in txt_bloque.lower()
                )

                titulo_limpio = re.sub(r"\s*\((?:Serie de TV|Miniserie de TV|TV)\)\s*", "", titulo_raw, flags=re.I).strip()
                if not titulo_limpio or _titulo_vetado(titulo_limpio):
                    continue

                anio = 0
                m_anio = re.search(r"\b(20\d{2})\b", txt_bloque)
                if m_anio:
                    anio = int(m_anio.group(1))

                el_nota = bloque.select_one("div.avg-rating, div.avgrat-box")
                nota_fa = _parsear_nota_fa(el_nota.get_text(strip=True)) if el_nota else 0.0

                el_votos = bloque.select_one("div.rat-count")
                votos_fa = _parsear_numero_fa(el_votos.get_text(strip=True)) if el_votos else 0

                es_espanola = False
                for img in bloque.select("img"):
                    alt_txt = (img.get("alt") or img.get("title") or "").lower()
                    src_txt = (img.get("src") or "").lower()
                    if "españa" in alt_txt or "spain" in alt_txt or "/es.jpg" in src_txt or "/es.png" in src_txt:
                        es_espanola = True
                        break

                if fa_id not in catalogo:
                    catalogo[fa_id] = {
                        "fa_id": fa_id,
                        "url_fa": f"https://www.filmaffinity.com/es/film{fa_id}.html",
                        "titulo": titulo_limpio,
                        "es_serie": es_serie,
                        "anio": anio,
                        "nota_fa": nota_fa,
                        "votos_fa": votos_fa,
                        "es_espanola": es_espanola,
                        "plataformas_fa": [nombre_plat]
                    }
                    encontrados_plat += 1
                else:
                    if nombre_plat not in catalogo[fa_id]["plataformas_fa"]:
                        catalogo[fa_id]["plataformas_fa"].append(nombre_plat)
                    if votos_fa > catalogo[fa_id]["votos_fa"]:
                        catalogo[fa_id]["votos_fa"] = votos_fa
                    if nota_fa > catalogo[fa_id]["nota_fa"]:
                        catalogo[fa_id]["nota_fa"] = nota_fa

            print(f"  [FA] {nombre_plat}: {encontrados_plat} títulos leídos")
            time.sleep(0.6)
        except Exception as e:
            print(f"  [FA ERROR] {nombre_plat}: {e}")

    pelis_fa = [v for v in catalogo.values() if not v["es_serie"]]
    series_fa = [v for v in catalogo.values() if v["es_serie"]]

    pelis_fa.sort(key=lambda x: (x["votos_fa"], x["nota_fa"]), reverse=True)
    series_fa.sort(key=lambda x: (x["votos_fa"], x["nota_fa"]), reverse=True)
    return pelis_fa, series_fa


def buscar_en_tmdb_por_fa(item_fa):
    """Cruza un candidato de FilmAffinity con TMDB para obtener su ID exacto."""
    endpoint = "search/tv" if item_fa["es_serie"] else "search/movie"
    params = {"query": item_fa["titulo"], "page": 1}
    if item_fa["anio"]:
        params["first_air_date_year" if item_fa["es_serie"] else "year"] = item_fa["anio"]

    data = tmdb_get(endpoint, params)
    resultados = data.get("results") or []

    if not resultados and item_fa["anio"]:
        data = tmdb_get(endpoint, {"query": item_fa["titulo"], "page": 1})
        resultados = data.get("results") or []

    if not resultados:
        return None

    clave_obj = normalizar_titulo_clave(item_fa["titulo"])
    mejor = None
    mejor_score = -1

    for res in resultados[:5]:
        tit_res = normalizar_titulo_clave(res.get("name" if item_fa["es_serie"] else "title") or "")
        tit_orig = normalizar_titulo_clave(res.get("original_name" if item_fa["es_serie"] else "original_title") or "")
        fecha_res = res.get("first_air_date" if item_fa["es_serie"] else "release_date") or ""
        anio_res = int(fecha_res[:4]) if len(fecha_res) >= 4 and fecha_res[:4].isdigit() else 0

        score = 0
        if tit_res == clave_obj or tit_orig == clave_obj:
            score += 6
        elif clave_obj and (clave_obj in tit_res or tit_res in clave_obj):
            score += 3
        if item_fa["anio"] and anio_res and abs(item_fa["anio"] - anio_res) <= 1:
            score += 3

        if score > mejor_score:
            mejor_score = score
            mejor = res

    return mejor if mejor_score >= 3 else resultados[0]


def validar_fa_en_tmdb_pelicula(item_fa, enviados, seleccion_ids, fecha_max, dias_ventana):
    if _titulo_vetado(item_fa["titulo"]):
        return None, False
    res = buscar_en_tmdb_por_fa(item_fa)
    if not res:
        return None, False

    tid = res.get("id")
    if not tid or tid in seleccion_ids:
        return None, False
    clave_hist = f"tmdb_m_{tid}"
    if clave_hist in enviados:
        return None, False

    g_ids = set(res.get("genre_ids") or [])
    if g_ids & TMDB_GENRES_EXCLUIDOS:
        return None, False

    detalle = tmdb_get(f"movie/{tid}", {"append_to_response": "watch/providers"})
    if not detalle:
        return None, False

    generos_ids_det = {g.get("id") for g in (detalle.get("genres") or [])}
    if generos_ids_det & TMDB_GENRES_EXCLUIDOS:
        return None, False

    es_es = _es_produccion_espanola(detalle)
    if not es_es and _pais_vetado(detalle):
        return None, False

    fecha_det = parsear_fecha_iso(detalle.get("release_date") or res.get("release_date"))
    if not fecha_det or fecha_det > fecha_max:
        return None, False

    ventana_dias = 730 if es_es else dias_ventana
    if fecha_det < (fecha_max - timedelta(days=ventana_dias)):
        return None, False

    plataformas = extraer_plataformas_es(detalle, exigir_streaming=True)
    if not plataformas:
        return None, False

    poster_path = detalle.get("poster_path") or res.get("poster_path")
    img_bytes, img_ext, img_mime = descargar_poster_tmdb(poster_path)
    if not img_bytes:
        return None, False

    titulo = (detalle.get("title") or item_fa["titulo"]).strip()
    if _titulo_vetado(titulo):
        return None, False

    nota_tmdb = round(float(detalle.get("vote_average") or 0.0), 1)
    nota_final = item_fa["nota_fa"] if item_fa["nota_fa"] > 0 else nota_tmdb
    generos_txt = extraer_generos_texto(detalle)

    ficha = {
        "id": clave_hist,
        "tmdb_id": tid,
        "es_espanola": es_es,
        "titulo": titulo,
        "anio": str(fecha_det.year),
        "nota": nota_final,
        "generos": generos_txt,
        "plataformas": plataformas,
        "poster_bytes": img_bytes,
        "poster_ext": img_ext,
        "poster_mime": img_mime,
        "url": item_fa["url_fa"]
    }
    return ficha, es_es


def validar_fa_en_tmdb_serie(item_fa, enviados, seleccion_ids, fecha_max, dias_ventana):
    if _titulo_vetado(item_fa["titulo"]):
        return None, False
    res = buscar_en_tmdb_por_fa(item_fa)
    if not res:
        return None, False

    tid = res.get("id")
    if not tid or tid in seleccion_ids:
        return None, False
    clave_hist = f"tmdb_s_{tid}"
    if clave_hist in enviados:
        return None, False

    g_ids = set(res.get("genre_ids") or [])
    if g_ids & TMDB_GENRES_EXCLUIDOS:
        return None, False

    detalle = tmdb_get(f"tv/{tid}", {"append_to_response": "watch/providers"})
    if not detalle:
        return None, False

    generos_ids_det = {g.get("id") for g in (detalle.get("genres") or [])}
    if generos_ids_det & TMDB_GENRES_EXCLUIDOS:
        return None, False

    if (detalle.get("number_of_seasons") or 0) >= 7:
        return None, False

    es_es = _es_produccion_espanola(detalle)
    if not es_es and _pais_vetado(detalle):
        return None, False

    ventana_dias = 730 if es_es else dias_ventana
    fecha_min = fecha_max - timedelta(days=ventana_dias)
    es_valida, fecha_ref = _serie_activa_en_ventana(detalle, fecha_min, fecha_max)
    if not es_valida:
        return None, False

    plataformas = extraer_plataformas_es(detalle, exigir_streaming=True)
    if not plataformas:
        return None, False

    poster_path = detalle.get("poster_path") or res.get("poster_path")
    img_bytes, img_ext, img_mime = descargar_poster_tmdb(poster_path)
    if not img_bytes:
        return None, False

    titulo = (detalle.get("name") or item_fa["titulo"]).strip()
    if _titulo_vetado(titulo):
        return None, False

    nota_tmdb = round(float(detalle.get("vote_average") or 0.0), 1)
    nota_final = item_fa["nota_fa"] if item_fa["nota_fa"] > 0 else nota_tmdb
    generos_txt = extraer_generos_texto(detalle)

    ficha = {
        "id": clave_hist,
        "tmdb_id": tid,
        "es_espanola": es_es,
        "titulo": titulo,
        "anio": str(fecha_ref.year),
        "nota": nota_final,
        "generos": generos_txt,
        "plataformas": plataformas,
        "poster_bytes": img_bytes,
        "poster_ext": img_ext,
        "poster_mime": img_mime,
        "url": item_fa["url_fa"]
    }
    return ficha, es_es


# ==============================================================================
# FASE 2: RESPALDO AUTOMÁTICO TMDB Y COMPOSICIÓN EXACTA (7 INTL + 3 ES = 10)
# ==============================================================================

def intercalar_espanoles(internacionales, espanoles):
    """
    Combina exactamente 7 títulos internacionales + 3 españoles en los puestos #3, #6 y #9.
    Garantiza que no haya más ni menos de 3 españoles ni duplicados.
    """
    ids_es = {x.get("id") for x in espanoles[:CUPO_ESPANOL]}
    intl_limpios = [x for x in internacionales if not x.get("es_espanola") and x.get("id") not in ids_es][:7]
    es_limpios = list(espanoles[:CUPO_ESPANOL])

    resultado = list(intl_limpios)
    posiciones = [2, 5, 8]
    for idx, item_es in enumerate(es_limpios):
        pos = posiciones[idx] if idx < len(posiciones) else len(resultado)
        if pos <= len(resultado):
            resultado.insert(pos, item_es)
        else:
            resultado.append(item_es)
    return resultado[:10]


def _buscar_peliculas_tmdb_respaldo(enviados, seleccion_ids, limite, fases, fecha_max, solo_espanolas=False, sin_exigir_flatrate_es=False):
    if limite <= 0:
        return []
    encontradas = []

    for fase in fases:
        if len(encontradas) >= limite:
            break

        fecha_min = fecha_max - timedelta(days=fase["dias"])
        fecha_min_str = fecha_min.strftime("%Y-%m-%d")
        fecha_max_str = fecha_max.strftime("%Y-%m-%d")

        candidatos = []
        vistos = set()

        for page in fase["paginas"]:
            params = {
                "watch_region": "ES",
                "sort_by": "popularity.desc",
                "primary_release_date.gte": fecha_min_str,
                "primary_release_date.lte": fecha_max_str,
                "without_genres": "99,10770",
                "page": page
            }
            if not (solo_espanolas and sin_exigir_flatrate_es):
                params["with_watch_providers"] = TMDB_PROVIDERS_ES_NACIONAL if solo_espanolas else TMDB_PROVIDERS_ES
                params["with_watch_monetization_types"] = "flatrate"

            if fase["min_votos"] > 0:
                params["vote_count.gte"] = fase["min_votos"]
            if solo_espanolas:
                params["with_origin_country"] = "ES"
                # En fases amplias (>= 180 días) no restringir original_language para captar cine catalán/coproducciones ES
                if fase["dias"] < 180:
                    params["with_original_language"] = "es"

            data = tmdb_get("discover/movie", params)
            for item in data.get("results") or []:
                tid = item.get("id")
                if tid and tid not in vistos:
                    vistos.add(tid)
                    candidatos.append(item)

            if solo_espanolas and page == 1:
                params_m = dict(params)
                params_m["with_watch_providers"] = "149"
                params_m["with_watch_monetization_types"] = "flatrate"
                data_m = tmdb_get("discover/movie", params_m)
                for item in data_m.get("results") or []:
                    tid = item.get("id")
                    if tid and tid not in vistos:
                        vistos.add(tid)
                        candidatos.append(item)

        if solo_espanolas:
            candidatos.sort(key=_puntuacion_relevancia_es, reverse=True)
        else:
            candidatos.sort(key=lambda x: float(x.get("popularity") or 0.0), reverse=True)

        for item in candidatos:
            if len(encontradas) >= limite:
                break
            tid = item.get("id")
            if tid in seleccion_ids:
                continue
            clave_hist = f"tmdb_m_{tid}"
            if clave_hist in enviados:
                continue

            tit_item = item.get("title") or item.get("original_title") or ""
            if _titulo_vetado(tit_item):
                continue

            g_ids = set(item.get("genre_ids") or [])
            if g_ids & TMDB_GENRES_EXCLUIDOS:
                continue

            fecha_dt = parsear_fecha_iso(item.get("release_date"))
            if not fecha_dt or fecha_dt < fecha_min or fecha_dt > fecha_max:
                continue

            if (item.get("vote_count") or 0) < fase["min_votos"]:
                continue
            nota_item = float(item.get("vote_average") or 0.0)
            if nota_item > 0 and nota_item < fase["min_nota"]:
                continue

            detalle = tmdb_get(f"movie/{tid}", {"append_to_response": "watch/providers"})
            if not detalle:
                continue
            es_es = _es_produccion_espanola(detalle)
            if solo_espanolas and not es_es:
                continue
            if not solo_espanolas and (es_es or _pais_vetado(detalle)):
                continue

            fecha_det = parsear_fecha_iso(detalle.get("release_date") or item.get("release_date"))
            if not fecha_det or fecha_det < fecha_min or fecha_det > fecha_max:
                continue

            plataformas = extraer_plataformas_es(detalle, exigir_streaming=True)
            if not plataformas and not (solo_espanolas and sin_exigir_flatrate_es):
                continue
            if not plataformas:
                plataformas = ["Streaming España"]

            titulo = (detalle.get("title") or item.get("title") or "").strip()
            if not titulo or _titulo_vetado(titulo):
                continue

            poster_path = detalle.get("poster_path") or item.get("poster_path")
            img_bytes, img_ext, img_mime = descargar_poster_tmdb(poster_path)
            if not img_bytes:
                continue

            nota = float(detalle.get("vote_average") or item.get("vote_average") or 0.0)
            generos_txt = extraer_generos_texto(detalle)
            anio = fecha_det.year

            time.sleep(0.3)
            url_fa = buscar_url_filmaffinity(titulo, anio=anio, es_serie=False)

            seleccion_ids.add(tid)
            etiqueta = "TMDB-PELI-ES" if solo_espanolas else "TMDB-PELI"
            encontradas.append({
                "id": clave_hist,
                "tmdb_id": tid,
                "es_espanola": es_es,
                "titulo": titulo,
                "anio": str(anio),
                "nota": round(nota, 1) if nota > 0 else 0.0,
                "generos": generos_txt,
                "plataformas": plataformas,
                "poster_bytes": img_bytes,
                "poster_ext": img_ext,
                "poster_mime": img_mime,
                "url": url_fa
            })
            print(f"  [OK][{etiqueta}] {titulo} ({fecha_det}) | {plataformas}")

    return encontradas


def _buscar_series_tmdb_respaldo(enviados, seleccion_ids, limite, fases, fecha_max, solo_espanolas=False, sin_exigir_flatrate_es=False):
    if limite <= 0:
        return []
    encontradas = []

    for fase in fases:
        if len(encontradas) >= limite:
            break

        fecha_min = fecha_max - timedelta(days=fase["dias"])
        fecha_min_str = fecha_min.strftime("%Y-%m-%d")
        fecha_max_str = fecha_max.strftime("%Y-%m-%d")

        candidatos = []
        vistos = set()

        for page in fase["paginas"]:
            params = {
                "watch_region": "ES",
                "sort_by": "popularity.desc",
                "air_date.gte": fecha_min_str,
                "air_date.lte": fecha_max_str,
                "without_genres": "99,10763,10764,10766,10767",
                "page": page
            }
            if not (solo_espanolas and sin_exigir_flatrate_es):
                params["with_watch_providers"] = TMDB_PROVIDERS_ES_NACIONAL if solo_espanolas else TMDB_PROVIDERS_ES
                params["with_watch_monetization_types"] = "flatrate"

            if fase["min_votos"] > 0:
                params["vote_count.gte"] = fase["min_votos"]
            if solo_espanolas:
                params["with_origin_country"] = "ES"
                params["with_original_language"] = "es"

            data = tmdb_get("discover/tv", params)
            for item in data.get("results") or []:
                tid = item.get("id")
                if tid and tid not in vistos:
                    vistos.add(tid)
                    candidatos.append(item)

            if solo_espanolas and page == 1:
                params_m = dict(params)
                params_m["with_watch_providers"] = "149"
                params_m["with_watch_monetization_types"] = "flatrate"
                data_m = tmdb_get("discover/tv", params_m)
                for item in data_m.get("results") or []:
                    tid = item.get("id")
                    if tid and tid not in vistos:
                        vistos.add(tid)
                        candidatos.append(item)

        if solo_espanolas:
            candidatos.sort(key=_puntuacion_relevancia_es, reverse=True)
        else:
            candidatos.sort(key=lambda x: float(x.get("popularity") or 0.0), reverse=True)

        for item in candidatos:
            if len(encontradas) >= limite:
                break
            tid = item.get("id")
            if tid in seleccion_ids:
                continue
            clave_hist = f"tmdb_s_{tid}"
            if clave_hist in enviados:
                continue

            tit_item = item.get("name") or item.get("original_name") or ""
            if _titulo_vetado(tit_item):
                continue

            g_ids = set(item.get("genre_ids") or [])
            if g_ids & TMDB_GENRES_EXCLUIDOS:
                continue

            if (item.get("vote_count") or 0) < fase["min_votos"]:
                continue
            nota_item = float(item.get("vote_average") or 0.0)
            if nota_item > 0 and nota_item < fase["min_nota"]:
                continue

            detalle = tmdb_get(f"tv/{tid}", {"append_to_response": "watch/providers"})
            if not detalle:
                continue

            if (detalle.get("number_of_seasons") or 0) >= 7:
                continue

            es_valida, fecha_ref = _serie_activa_en_ventana(detalle, fecha_min, fecha_max)
            if not es_valida:
                continue

            es_es = _es_produccion_espanola(detalle)
            if solo_espanolas and not es_es:
                continue
            if not solo_espanolas and (es_es or _pais_vetado(detalle)):
                continue

            plataformas = extraer_plataformas_es(detalle, exigir_streaming=True)
            if not plataformas and not (solo_espanolas and sin_exigir_flatrate_es):
                continue
            if not plataformas:
                plataformas = ["Streaming España"]

            titulo = (detalle.get("name") or item.get("name") or "").strip()
            if not titulo or _titulo_vetado(titulo):
                continue

            poster_path = detalle.get("poster_path") or item.get("poster_path")
            img_bytes, img_ext, img_mime = descargar_poster_tmdb(poster_path)
            if not img_bytes:
                continue

            first_air = detalle.get("first_air_date") or item.get("first_air_date") or ""
            anio_inicio = int(first_air[:4]) if len(first_air) >= 4 and first_air[:4].isdigit() else fecha_ref.year

            nota = float(detalle.get("vote_average") or item.get("vote_average") or 0.0)
            generos_txt = extraer_generos_texto(detalle)

            time.sleep(0.3)
            url_fa = buscar_url_filmaffinity(titulo, anio=anio_inicio, es_serie=True)

            seleccion_ids.add(tid)
            etiqueta = "TMDB-SERIE-ES" if solo_espanolas else "TMDB-SERIE"
            encontradas.append({
                "id": clave_hist,
                "tmdb_id": tid,
                "es_espanola": es_es,
                "titulo": titulo,
                "anio": str(anio_inicio),
                "nota": round(nota, 1) if nota > 0 else 0.0,
                "generos": generos_txt,
                "plataformas": plataformas,
                "poster_bytes": img_bytes,
                "poster_ext": img_ext,
                "poster_mime": img_mime,
                "url": url_fa
            })
            print(f"  [OK][{etiqueta}] {titulo} (ref. temporada: {fecha_ref}) | {plataformas}")

    return encontradas


def recopilar_top10_peliculas_hibrido(pelis_fa, enviados, fecha_max):
    """
    Combina FilmAffinity España + validación TMDB + respaldo automático TMDB.
    Garantiza 3 películas españolas + 7 internacionales = 10 películas en streaming de pago en España.
    """
    seleccion_ids = set()
    pelis_es = []
    pelis_intl = []
    cupo_intl = 10 - CUPO_ESPANOL

    for item_fa in pelis_fa:
        if len(pelis_es) >= CUPO_ESPANOL and len(pelis_intl) >= cupo_intl:
            break
        ficha, es_es = validar_fa_en_tmdb_pelicula(
            item_fa, enviados, seleccion_ids, fecha_max=fecha_max, dias_ventana=120
        )
        if not ficha:
            continue

        if es_es and len(pelis_es) < CUPO_ESPANOL:
            seleccion_ids.add(ficha["tmdb_id"])
            pelis_es.append(ficha)
            print(f"  [OK][FA+TMDB][PELI-ES] {ficha['titulo']} ({ficha['anio']}) | ⭐ {ficha['nota']} | {ficha['plataformas']}")
        elif not es_es and len(pelis_intl) < cupo_intl:
            seleccion_ids.add(ficha["tmdb_id"])
            pelis_intl.append(ficha)
            print(f"  [OK][FA+TMDB][PELI] {ficha['titulo']} ({ficha['anio']}) | ⭐ {ficha['nota']} | {ficha['plataformas']}")

    if len(pelis_es) < CUPO_ESPANOL:
        fases_es = [
            {"dias": 32, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2)},
            {"dias": 90, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3)},
            {"dias": 180, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3)},
            {"dias": 365, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)},
            {"dias": 730, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)}
        ]
        pelis_es.extend(
            _buscar_peliculas_tmdb_respaldo(
                enviados, seleccion_ids, limite=CUPO_ESPANOL - len(pelis_es),
                fases=fases_es, fecha_max=fecha_max, solo_espanolas=True
            )
        )

    if len(pelis_es) < CUPO_ESPANOL:
        pelis_es.extend(
            _buscar_peliculas_tmdb_respaldo(
                enviados, seleccion_ids, limite=CUPO_ESPANOL - len(pelis_es),
                fases=fases_es, fecha_max=fecha_max, solo_espanolas=True, sin_exigir_flatrate_es=True
            )
        )

    if len(pelis_es) < CUPO_ESPANOL:
        print(f"  [AVISO][PELI-ES] Faltan {CUPO_ESPANOL - len(pelis_es)} títulos españoles; completando sin bloqueo de historial...")
        fases_es_emergencia = [
            {"dias": 365, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)},
            {"dias": 730, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)}
        ]
        pelis_es.extend(
            _buscar_peliculas_tmdb_respaldo(
                set(), seleccion_ids, limite=CUPO_ESPANOL - len(pelis_es),
                fases=fases_es_emergencia, fecha_max=fecha_max, solo_espanolas=True, sin_exigir_flatrate_es=True
            )
        )

    restantes = cupo_intl - len(pelis_intl)
    if restantes > 0:
        fases_intl = [
            {"dias": 32, "min_votos": 10, "min_nota": 5.3, "paginas": (1, 2, 3)},
            {"dias": 32, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)},
            {"dias": 62, "min_votos": 5, "min_nota": 5.0, "paginas": (1, 2, 3)},
            {"dias": 120, "min_votos": 10, "min_nota": 5.5, "paginas": (1, 2, 3)},
            {"dias": 240, "min_votos": 20, "min_nota": 5.8, "paginas": (1, 2, 3)}
        ]
        pelis_intl.extend(
            _buscar_peliculas_tmdb_respaldo(
                enviados, seleccion_ids, limite=restantes,
                fases=fases_intl, fecha_max=fecha_max, solo_espanolas=False
            )
        )

    restantes = cupo_intl - len(pelis_intl)
    if restantes > 0:
        print(f"  [AVISO][PELI] Faltan {restantes} títulos internacionales; completando sin bloqueo de historial...")
        fases_emergencia = [
            {"dias": 62, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3)},
            {"dias": 180, "min_votos": 5, "min_nota": 5.0, "paginas": (1, 2, 3)}
        ]
        pelis_intl.extend(
            _buscar_peliculas_tmdb_respaldo(
                set(), seleccion_ids, limite=restantes,
                fases=fases_emergencia, fecha_max=fecha_max, solo_espanolas=False
            )
        )

    return intercalar_espanoles(pelis_intl, pelis_es)


def recopilar_top10_series_hibrido(series_fa, enviados, fecha_max):
    """
    Combina FilmAffinity España + validación TMDB + respaldo automático TMDB.
    Garantiza 3 series españolas + 7 internacionales = 10 series en streaming de pago en España.
    """
    seleccion_ids = set()
    series_es = []
    series_intl = []
    cupo_intl = 10 - CUPO_ESPANOL

    for item_fa in series_fa:
        if len(series_es) >= CUPO_ESPANOL and len(series_intl) >= cupo_intl:
            break
        ficha, es_es = validar_fa_en_tmdb_serie(
            item_fa, enviados, seleccion_ids, fecha_max=fecha_max, dias_ventana=62
        )
        if not ficha:
            continue

        if es_es and len(series_es) < CUPO_ESPANOL:
            seleccion_ids.add(ficha["tmdb_id"])
            series_es.append(ficha)
            print(f"  [OK][FA+TMDB][SERIE-ES] {ficha['titulo']} ({ficha['anio']}) | ⭐ {ficha['nota']} | {ficha['plataformas']}")
        elif not es_es and len(series_intl) < cupo_intl:
            seleccion_ids.add(ficha["tmdb_id"])
            series_intl.append(ficha)
            print(f"  [OK][FA+TMDB][SERIE] {ficha['titulo']} ({ficha['anio']}) | ⭐ {ficha['nota']} | {ficha['plataformas']}")

    if len(series_es) < CUPO_ESPANOL:
        fases_es = [
            {"dias": 32, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2)},
            {"dias": 62, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3)},
            {"dias": 120, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3)},
            {"dias": 240, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)},
            {"dias": 730, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)}
        ]
        series_es.extend(
            _buscar_series_tmdb_respaldo(
                enviados, seleccion_ids, limite=CUPO_ESPANOL - len(series_es),
                fases=fases_es, fecha_max=fecha_max, solo_espanolas=True
            )
        )

    if len(series_es) < CUPO_ESPANOL:
        series_es.extend(
            _buscar_series_tmdb_respaldo(
                enviados, seleccion_ids, limite=CUPO_ESPANOL - len(series_es),
                fases=fases_es, fecha_max=fecha_max, solo_espanolas=True, sin_exigir_flatrate_es=True
            )
        )

    if len(series_es) < CUPO_ESPANOL:
        print(f"  [AVISO][SERIE-ES] Faltan {CUPO_ESPANOL - len(series_es)} títulos españoles; completando sin bloqueo de historial...")
        fases_es_emergencia = [
            {"dias": 365, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)},
            {"dias": 730, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)}
        ]
        series_es.extend(
            _buscar_series_tmdb_respaldo(
                set(), seleccion_ids, limite=CUPO_ESPANOL - len(series_es),
                fases=fases_es_emergencia, fecha_max=fecha_max, solo_espanolas=True, sin_exigir_flatrate_es=True
            )
        )

    restantes = cupo_intl - len(series_intl)
    if restantes > 0:
        fases_intl = [
            {"dias": 32, "min_votos": 10, "min_nota": 5.5, "paginas": (1, 2, 3)},
            {"dias": 32, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3, 4)},
            {"dias": 62, "min_votos": 5, "min_nota": 5.2, "paginas": (1, 2, 3)},
            {"dias": 120, "min_votos": 10, "min_nota": 5.5, "paginas": (1, 2, 3)},
            {"dias": 240, "min_votos": 20, "min_nota": 5.8, "paginas": (1, 2, 3)}
        ]
        series_intl.extend(
            _buscar_series_tmdb_respaldo(
                enviados, seleccion_ids, limite=restantes,
                fases=fases_intl, fecha_max=fecha_max, solo_espanolas=False
            )
        )

    restantes = cupo_intl - len(series_intl)
    if restantes > 0:
        print(f"  [AVISO][SERIE] Faltan {restantes} títulos internacionales; completando sin bloqueo de historial...")
        fases_emergencia = [
            {"dias": 62, "min_votos": 0, "min_nota": 0.0, "paginas": (1, 2, 3)},
            {"dias": 180, "min_votos": 5, "min_nota": 5.2, "paginas": (1, 2, 3)}
        ]
        series_intl.extend(
            _buscar_series_tmdb_respaldo(
                set(), seleccion_ids, limite=restantes,
                fases=fases_emergencia, fecha_max=fecha_max, solo_espanolas=False
            )
        )

    return intercalar_espanoles(series_intl, series_es)


# ==============================================================================
# FASE 3: PUBLICACIÓN EN TELEGRAM
# ==============================================================================

def enviar_telegram_mensaje(texto):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": THREAD_ID,
        "text": (texto or "")[:4090],
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    r = post_telegram_con_reintentos(url, json_payload=payload, timeout=20)
    if r and r.status_code == 200:
        msg_id = r.json().get("result", {}).get("message_id")
        print("Mensaje Telegram enviado OK. ID:", msg_id)
        return msg_id
    print("[ERROR] No se pudo enviar el mensaje de texto a Telegram.")
    return None


def enviar_album_posters(items):
    """Sube las carátulas como álbum (sendMediaGroup) sin pie ni texto en el álbum."""
    validos = [x for x in items if x.get("poster_bytes")]
    if not validos:
        return []

    ids_enviados = []
    for inicio in range(0, len(validos), 10):
        lote = validos[inicio:inicio + 10]
        media = []
        files = {}
        for idx, item in enumerate(lote):
            attach_key = f"photo_{idx}"
            ext = item.get("poster_ext", "jpg")
            mime = item.get("poster_mime", "image/jpeg")
            files[attach_key] = (f"poster_{idx}.{ext}", item["poster_bytes"], mime)

            media.append({
                "type": "photo",
                "media": f"attach://{attach_key}"
            })

        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMediaGroup"
        data = {
            "chat_id": CHAT_ID,
            "message_thread_id": THREAD_ID,
            "media": json.dumps(media, ensure_ascii=False)
        }
        r = post_telegram_con_reintentos(url, data_payload=data, files_payload=files, timeout=45)
        if r and r.status_code == 200:
            for msg in r.json().get("result", []):
                if msg.get("message_id"):
                    ids_enviados.append(msg["message_id"])
            print(f"Álbum carátulas enviado OK ({len(lote)} fotos).")
        else:
            print(f"[AVISO] Fallo al enviar álbum completo ({len(lote)} fotos). Probando en lotes de 5...")
            for sub_i in range(0, len(lote), 5):
                sub_lote = lote[sub_i:sub_i + 5]
                sub_media = []
                sub_files = {}
                for s_idx, s_item in enumerate(sub_lote):
                    ak = f"photo_{s_idx}"
                    sub_files[ak] = (f"poster_{s_idx}.{s_item.get('poster_ext', 'jpg')}", s_item["poster_bytes"], s_item.get("poster_mime", "image/jpeg"))
                    sub_media.append({"type": "photo", "media": f"attach://{ak}"})
                r_sub = post_telegram_con_reintentos(
                    url,
                    data_payload={
                        "chat_id": CHAT_ID,
                        "message_thread_id": THREAD_ID,
                        "media": json.dumps(sub_media, ensure_ascii=False)
                    },
                    files_payload=sub_files,
                    timeout=35
                )
                if r_sub and r_sub.status_code == 200:
                    for msg in r_sub.json().get("result", []):
                        if msg.get("message_id"):
                            ids_enviados.append(msg["message_id"])
                time.sleep(3)

        time.sleep(4)

    return ids_enviados


def construir_bloque_lista(items, encabezado_lista, es_serie=False):
    separador = "━━━━━━━━━━━━━━━━━━━━━━"
    lineas = [encabezado_lista, separador, ""]

    for idx, item in enumerate(items, 1):
        icono = ICONOS_PUESTO.get(idx, f"<b>{idx}.</b>")
        titulo_seguro = html.escape(item["titulo"])
        url_segura = html.escape(item["url"], quote=True)

        lineas.append(f"{icono} <b>{titulo_seguro}</b>")

        if item.get("nota", 0) > 0:
            lineas.append(f"⭐ <b>{item['nota']}</b>")

        if item.get("generos"):
            lineas.append(f"🎭 {html.escape(item['generos'])}")

        plataformas = item.get("plataformas") or []
        if plataformas:
            plats_txt = " · ".join(html.escape(p) for p in plataformas)
        else:
            plats_txt = "Streaming" if es_serie else "Plataformas de streaming"
        lineas.append(f"📺 {plats_txt}")

        lineas.append(f"🔗 <a href=\"{url_segura}\">Ver ficha en FilmAffinity</a>")
        lineas.append("")

    lineas.append(separador)
    lineas.append("🍿 <i>Butaca VIP · Lo Mejor del Mes</i>")
    return "\n".join(lineas).strip()


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN")
    if not TMDB_API_KEY:
        raise RuntimeError("Falta TMDB_API_KEY en los Secrets de GitHub")

    mes_obj, anio_obj = obtener_mes_objetivo()
    nombre_mes = MESES_ES[mes_obj - 1]
    fin_mes_obj = obtener_fin_mes_objetivo(mes_obj, anio_obj)
    enviados = cargar_historial()

    print(f"Iniciando motor híbrido FilmAffinity + TMDB para {nombre_mes} {anio_obj} (tope: {fin_mes_obj})...")
    pelis_fa, series_fa = raspar_filmaffinity_streaming()

    top_pelis = recopilar_top10_peliculas_hibrido(pelis_fa, enviados, fin_mes_obj)
    top_series = recopilar_top10_series_hibrido(series_fa, enviados, fin_mes_obj)

    if not top_pelis and not top_series:
        print("No se encontraron títulos para publicar.")
        return

    borrar_mensajes_anteriores()

    mensajes_nuevos = []
    nuevos_ids = []

    if top_pelis:
        mid_alb_pelis = enviar_album_posters(top_pelis)
        mensajes_nuevos.extend(mid_alb_pelis)

        texto_pelis = construir_bloque_lista(
            top_pelis,
            f"🎬 <b>TOP {len(top_pelis)} PELÍCULAS MÁS VISTAS EN STREAMING · {nombre_mes} {anio_obj}</b>",
            es_serie=False
        )
        mid_txt_pelis = enviar_telegram_mensaje(texto_pelis)
        if mid_txt_pelis:
            mensajes_nuevos.append(mid_txt_pelis)
        nuevos_ids.extend(x["id"] for x in top_pelis if x.get("id"))
        time.sleep(5)

    if top_series:
        mid_alb_series = enviar_album_posters(top_series)
        mensajes_nuevos.extend(mid_alb_series)

        texto_series = construir_bloque_lista(
            top_series,
            f"📺 <b>TOP {len(top_series)} SERIES MÁS VISTAS EN STREAMING · {nombre_mes} {anio_obj}</b>",
            es_serie=True
        )
        mid_txt_series = enviar_telegram_mensaje(texto_series)
        if mid_txt_series:
            mensajes_nuevos.append(mid_txt_series)
        nuevos_ids.extend(x["id"] for x in top_series if x.get("id"))

    guardar_historial(nuevos_ids)
    guardar_mensajes_enviados(mensajes_nuevos)
    print(f"Publicación completada: {len(top_pelis)} películas, {len(top_series)} series y {len(mensajes_nuevos)} mensajes registrados.")


if __name__ == "__main__":
    main()
