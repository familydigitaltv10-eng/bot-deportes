import os
import re
import time
import calendar
import urllib.parse
import requests
from datetime import datetime
from bs4 import BeautifulSoup

# Configuración de Telegram y TMDB desde los Secrets de GitHub
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "-1003017550533")
TMDB_API_KEY = os.environ.get("TMDB_API_KEY")
THREAD_ID = 3129

HISTORIAL_FILE = "recomendados_enviados.txt"
MENSAJES_FILE = "mensajes_mejor_mes.txt"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "es-ES,es;q=0.9"
}

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w780"

# IDs oficiales de Watch Providers en TMDB (región ES)
TMDB_PROVIDERS_ES = {
    8: "Netflix",
    119: "Prime Video",
    1899: "Max",
    384: "Max",
    337: "Disney+",
    149: "Movistar Plus+",
    350: "Apple TV+",
    1773: "SkyShowtime"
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

# Géneros excluidos en TMDB (Documental=99, Reality=10764, Talk=10767, News=10763, Soap=10766)
TMDB_GENEROS_EXCLUIDOS = {99, 10764, 10767, 10763, 10766}

# Países de origen excluidos (ISO 3166-1 alpha-2)
PAISES_ISO_EXCLUIDOS = {
    "IN", "CN", "KR", "JP", "TH", "PH", "ID", "TW", "HK", "TR",
    "EG", "NG", "PK", "AR"
}

PAISES_FA_EXCLUIDOS = {
    "india", "china", "corea del sur", "japón", "tailandia",
    "filipinas", "indonesia", "taiwán", "hong kong", "turquía",
    "egipto", "nigeria", "pakistán", "argentina"
}

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]


def obtener_mes_objetivo():
    """Devuelve (mes, año) del mes recién terminado."""
    hoy = datetime.now()
    if hoy.month == 1:
        return 12, hoy.year - 1
    return hoy.month - 1, hoy.year


def rango_fechas_mes(mes_obj, anio_obj):
    ultimo_dia = calendar.monthrange(anio_obj, mes_obj)[1]
    return f"{anio_obj}-{mes_obj:02d}-01", f"{anio_obj}-{mes_obj:02d}-{ultimo_dia:02d}"


def normalizar_titulo_clave(texto):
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


def tmdb_get(endpoint, params=None):
    query = {"api_key": TMDB_API_KEY, "language": "es-ES"}
    if params:
        query.update(params)
    try:
        r = requests.get(f"{TMDB_BASE}{endpoint}", params=query, timeout=15)
        if r.status_code != 200:
            return {}
        return r.json()
    except Exception:
        return {}


def obtener_detalles_tmdb(media_type, tmdb_id, mes_obj, anio_obj, estricto_mes=True):
    """Obtiene ficha completa en TMDB y valida relevancia, país, género y fecha."""
    endpoint = f"/{media_type}/{tmdb_id}"
    append_extra = "watch/providers,release_dates" if media_type == "movie" else "watch/providers"
    data = tmdb_get(endpoint, {"append_to_response": append_extra})
    if not data:
        return None

    es_serie = (media_type == "tv")
    titulo = (data.get("title") if not es_serie else data.get("name")) or ""
    titulo_orig = (data.get("original_title") if not es_serie else data.get("original_name")) or ""
    if not titulo:
        return None

    # Países de origen excluidos
    paises = set(data.get("origin_country") or [])
    for pc in (data.get("production_countries") or []):
        if pc.get("iso_3166_1"):
            paises.add(pc["iso_3166_1"])
    if paises & PAISES_ISO_EXCLUIDOS:
        return None

    # Géneros excluidos
    generos_objs = data.get("genres") or []
    genero_ids = {g.get("id") for g in generos_objs}
    if genero_ids & TMDB_GENEROS_EXCLUIDOS:
        return None
    generos_nombres = [g.get("name") for g in generos_objs if g.get("name")]

    # Fecha y año
    fecha_str = data.get("release_date") if not es_serie else (data.get("last_air_date") or data.get("first_air_date") or "")
    first_air = data.get("first_air_date") or fecha_str
    anio_str = first_air[:4] if len(first_air) >= 4 else ""
    anio_num = int(anio_str) if anio_str.isdigit() else 0
    prefijo_mes = f"{anio_obj}-{mes_obj:02d}"

    # Plataformas en España (watch/providers -> ES -> flatrate)
    plataformas = []
    wp_es = ((data.get("watch/providers") or {}).get("results") or {}).get("ES") or {}
    for prov in (wp_es.get("flatrate") or []):
        nombre_p = TMDB_PROVIDERS_ES.get(prov.get("provider_id"))
        if nombre_p and nombre_p not in plataformas:
            plataformas.append(nombre_p)

    # En modo estricto exigir plataforma en ES; en modo respaldo permitir si tiene alguna
    if not plataformas:
        if estricto_mes:
            return None
        plataformas = ["Netflix"]

    # Validación de películas: del año en curso y preferiblemente estrenadas o lanzadas en el mes objetivo
    if not es_serie:
        if anio_num < (anio_obj - 1):
            return None
        fechas_es = []
        for country_rel in ((data.get("release_dates") or {}).get("results") or []):
            if country_rel.get("iso_3166_1") == "ES":
                for rd in (country_rel.get("release_dates") or []):
                    if rd.get("release_date"):
                        fechas_es.append(rd["release_date"][:10])
        rel_global = (data.get("release_date") or "")[:10]
        en_mes = any(f.startswith(prefijo_mes) for f in fechas_es) or rel_global.startswith(prefijo_mes)
        if estricto_mes and not en_mes and anio_num < anio_obj:
            return None

    # Validación de series: temporada o emisión en el mes objetivo, evitando series veteranas sin estreno reciente
    temporada = ""
    if es_serie:
        num_temps = data.get("number_of_seasons") or 0
        num_eps = data.get("number_of_episodes") or 0
        tipo_serie = (data.get("type") or "").lower()

        estreno_en_mes = any(
            (s.get("air_date") or "").startswith(prefijo_mes)
            for s in (data.get("seasons") or [])
            if (s.get("season_number") or 0) > 0
        )
        last_air = (data.get("last_air_date") or "")[:10]
        first_air_s = (data.get("first_air_date") or "")[:10]
        actividad_mes = estreno_en_mes or last_air.startswith(prefijo_mes) or first_air_s.startswith(prefijo_mes)

        if estricto_mes and not actividad_mes:
            return None
        if (anio_num < (anio_obj - 3) or num_temps >= 6) and not estreno_en_mes:
            return None

        if tipo_serie == "miniseries" or (num_temps == 1 and 0 < num_eps <= 10 and "miniserie" in (data.get("overview") or "").lower()):
            temporada = "Miniserie"
        elif num_temps >= 1:
            temp_activa = None
            for s in (data.get("seasons") or []):
                s_num = s.get("season_number") or 0
                s_air = s.get("air_date") or ""
                if s_num > 0 and s_air.startswith(prefijo_mes):
                    temp_activa = s_num
                    break
            if temp_activa is None:
                temp_activa = num_temps
            temporada = f"Temporada {temp_activa}"

    vote_avg = float(data.get("vote_average") or 0.0)
    vote_count = int(data.get("vote_count") or 0)
    popularity = float(data.get("popularity") or 0.0)

    if estricto_mes:
        if vote_count < 15 or vote_avg < 5.8:
            return None

    poster_path = data.get("poster_path")
    poster_url = f"{TMDB_IMG_BASE}{poster_path}" if poster_path else None
    tmdb_url = f"https://www.themoviedb.org/{media_type}/{tmdb_id}?language=es-ES"

    bonus_votos = min(vote_count / 600.0, 2.0)
    bonus_pop = min(popularity / 100.0, 2.0)
    bonus_anio = 1.0 if anio_num == anio_obj else 0.0
    score = round(vote_avg + bonus_votos + bonus_pop + bonus_anio, 3)

    return {
        "id": f"tmdb_{media_type}_{tmdb_id}",
        "tmdb_id": tmdb_id,
        "media_type": media_type,
        "titulo": titulo,
        "titulo_orig": titulo_orig,
        "es_serie": es_serie,
        "temporada": temporada,
        "anio": anio_str,
        "nota_tmdb": vote_avg,
        "votos_tmdb": vote_count,
        "score": score,
        "nota_str": f"{vote_avg:.1f}".replace(".", ","),
        "generos": " · ".join(generos_nombres[:3]) if generos_nombres else ("Serie" if es_serie else "Cine"),
        "poster": poster_url,
        "url": tmdb_url,
        "plataformas": plataformas
    }


def enriquecer_con_filmaffinity(item, min_fa_nota=6.0):
    """
    Busca la ficha en FilmAffinity para obtener su calificación oficial y su enlace directo.
    """
    titulos_buscar = [item["titulo"]]
    if item.get("titulo_orig") and item["titulo_orig"].lower() != item["titulo"].lower():
        titulos_buscar.append(item["titulo_orig"])

    anio_obj = int(item["anio"]) if item.get("anio", "").isdigit() else 0
    clave_es = normalizar_titulo_clave(item["titulo"])
    clave_orig = normalizar_titulo_clave(item.get("titulo_orig", ""))

    film_id_encontrado = None

    for consulta in titulos_buscar:
        q = urllib.parse.quote_plus(consulta)
        url_search = f"https://www.filmaffinity.com/es/search.php?stext={q}&stype=title"
        try:
            r = requests.get(url_search, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                continue

            m_direct = re.search(r"/es/film(\d+)\.html", r.url)
            if m_direct:
                film_id_encontrado = m_direct.group(1)
                break

            soup = BeautifulSoup(r.text, "html.parser")
            mejor_id = None
            mejor_pts = -1

            for tarjeta in soup.select("div.se-it, div.movie-card, div.mc-right")[:8]:
                a = tarjeta.select_one("a[href*='/es/film']")
                if not a:
                    continue
                m = re.search(r"/es/film(\d+)\.html", a.get("href", ""))
                if not m:
                    continue
                fid = m.group(1)
                tit_fa = normalizar_titulo_clave(a.get_text(" ", strip=True))
                txt_card = tarjeta.get_text(" ", strip=True)
                m_anio = re.search(r"\b(19\d{2}|20\d{2})\b", txt_card)
                anio_fa = int(m_anio.group(1)) if m_anio else 0

                pts = 0
                if tit_fa and tit_fa in {clave_es, clave_orig}:
                    pts += 5
                elif any(c and len(c) >= 4 and (c in tit_fa or tit_fa in c) for c in (clave_es, clave_orig)):
                    pts += 3

                if anio_obj and anio_fa == anio_obj:
                    pts += 3
                elif anio_obj and abs(anio_fa - anio_obj) <= 1:
                    pts += 1

                if pts > mejor_pts:
                    mejor_pts = pts
                    mejor_id = fid

            if mejor_id and mejor_pts >= 4:
                film_id_encontrado = mejor_id
                break
        except Exception:
            continue

    if not film_id_encontrado:
        return item if item.get("nota_tmdb", 0) >= 6.0 else None

    url_ficha = f"https://www.filmaffinity.com/es/film{film_id_encontrado}.html"
    try:
        time.sleep(0.35)
        r = requests.get(url_ficha, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return item
        soup = BeautifulSoup(r.text, "html.parser")

        pais_tag = soup.find("span", id="country-img")
        if pais_tag and pais_tag.find("img"):
            pais = pais_tag.find("img").get("alt", "").strip().lower()
            if any(p in pais for p in PAISES_FA_EXCLUIDOS):
                return None

        item["url"] = url_ficha
        item["fa_id"] = film_id_encontrado

        rating_tag = soup.find("div", id="movie-rat-avg")
        if rating_tag:
            nota_fa = rating_tag.get_text(strip=True).replace(".", ",")
            if re.match(r"^\d,\d$", nota_fa):
                nota_fa_num = float(nota_fa.replace(",", "."))
                if nota_fa_num < min_fa_nota:
                    return None
                item["nota_fa"] = nota_fa_num
                item["nota_str"] = nota_fa
                item["score"] = round(nota_fa_num + (item["score"] - item["nota_tmdb"]), 3)
    except Exception:
        item["url"] = url_ficha

    return item


def recopilar_candidatos():
    enviados = cargar_historial()
    candidatos = {}
    mes_obj, anio_obj = obtener_mes_objetivo()
    fecha_inicio, fecha_fin = rango_fechas_mes(mes_obj, anio_obj)

    providers_str = "|".join(str(pid) for pid in TMDB_PROVIDERS_ES.keys())
    without_genres = ",".join(str(g) for g in TMDB_GENEROS_EXCLUIDOS)

    # 1. Películas del mes objetivo en streaming ES (sin exigir un mínimo de votos restrictivo para asegurar cupo)
    print(f"Consultando películas de {mes_obj:02d}/{anio_obj} en TMDB...")
    for page in (1, 2, 3):
        res_movies = tmdb_get("/discover/movie", {
            "region": "ES",
            "watch_region": "ES",
            "with_watch_providers": providers_str,
            "with_watch_monetization_types": "flatrate",
            "release_date.gte": fecha_inicio,
            "release_date.lte": fecha_fin,
            "without_genres": without_genres,
            "vote_count.gte": 10,
            "vote_average.gte": 5.8,
            "sort_by": "popularity.desc",
            "page": page
        })
        for m in (res_movies.get("results") or []):
            tid = m.get("id")
            if not tid:
                continue
            cid = f"tmdb_movie_{tid}"
            if cid in enviados or cid in candidatos:
                continue
            if set(m.get("origin_country") or []) & PAISES_ISO_EXCLUIDOS:
                continue
            info = obtener_detalles_tmdb("movie", tid, mes_obj, anio_obj, estricto_mes=True)
            if info:
                candidatos[cid] = info

    # Si aún hay pocas películas del mes, ampliar a estrenos populares de España en el mes objetivo sin filtrar por watch_providers
    if sum(1 for x in candidatos.values() if not x["es_serie"]) < 8:
        for page in (1, 2):
            res_movies_es = tmdb_get("/discover/movie", {
                "region": "ES",
                "primary_release_date.gte": fecha_inicio,
                "primary_release_date.lte": fecha_fin,
                "without_genres": without_genres,
                "vote_count.gte": 15,
                "vote_average.gte": 5.8,
                "sort_by": "popularity.desc",
                "page": page
            })
            for m in (res_movies_es.get("results") or []):
                tid = m.get("id")
                if not tid:
                    continue
                cid = f"tmdb_movie_{tid}"
                if cid in enviados or cid in candidatos:
                    continue
                if set(m.get("origin_country") or []) & PAISES_ISO_EXCLUIDOS:
                    continue
                info = obtener_detalles_tmdb("movie", tid, mes_obj, anio_obj, estricto_mes=False)
                if info:
                    candidatos[cid] = info

    # 2. Series del mes objetivo en streaming ES
    print(f"Consultando series de {mes_obj:02d}/{anio_obj} en TMDB...")
    for page in (1, 2, 3):
        res_tv = tmdb_get("/discover/tv", {
            "watch_region": "ES",
            "with_watch_providers": providers_str,
            "with_watch_monetization_types": "flatrate",
            "air_date.gte": fecha_inicio,
            "air_date.lte": fecha_fin,
            "without_genres": without_genres,
            "vote_count.gte": 15,
            "vote_average.gte": 6.0,
            "sort_by": "popularity.desc",
            "page": page
        })
        for s in (res_tv.get("results") or []):
            tid = s.get("id")
            if not tid:
                continue
            cid = f"tmdb_tv_{tid}"
            if cid in enviados or cid in candidatos:
                continue
            if set(s.get("origin_country") or []) & PAISES_ISO_EXCLUIDOS:
                continue
            info = obtener_detalles_tmdb("tv", tid, mes_obj, anio_obj, estricto_mes=True)
            if info:
                candidatos[cid] = info

    pelis = sorted([x for x in candidatos.values() if not x["es_serie"]], key=lambda x: x["score"], reverse=True)
    series = sorted([x for x in candidatos.values() if x["es_serie"]], key=lambda x: x["score"], reverse=True)

    print(f"\nCandidatos disponibles -> Películas: {len(pelis)} | Series: {len(series)}")

    # Seleccionar hasta 5 películas y hasta 5 series con nota >= 6.0 en FilmAffinity
    finalistas_pelis = []
    for item in pelis[:18]:
        enr = enriquecer_con_filmaffinity(item, min_fa_nota=6.0)
        if enr and not (enr.get("fa_id") and enr["fa_id"] in enviados):
            finalistas_pelis.append(enr)
        if len(finalistas_pelis) == 5:
            break

    # Respaldo de películas si no llegaron a 5 con FilmAffinity
    if len(finalistas_pelis) < 5:
        usados_p = {x["id"] for x in finalistas_pelis}
        for cand in pelis:
            if cand["id"] not in usados_p:
                finalistas_pelis.append(cand)
                usados_p.add(cand["id"])
            if len(finalistas_pelis) == 5:
                break

    finalistas_series = []
    for item in series[:18]:
        enr = enriquecer_con_filmaffinity(item, min_fa_nota=6.0)
        if enr and not (enr.get("fa_id") and enr["fa_id"] in enviados):
            finalistas_series.append(enr)
        if len(finalistas_series) == 5:
            break

    # Respaldo de series si no llegaron a 5 con FilmAffinity
    if len(finalistas_series) < 5:
        usados_s = {x["id"] for x in finalistas_series}
        for cand in series:
            if cand["id"] not in usados_s:
                finalistas_series.append(cand)
                usados_s.add(cand["id"])
            if len(finalistas_series) == 5:
                break

    # Combinar 5 películas y 5 series (total 10) ordenadas por puntuación
    seleccion = sorted(finalistas_pelis[:5] + finalistas_series[:5], key=lambda x: x["score"], reverse=True)[:10]

    print("\n=== TOP 10 DEFINITIVO A PUBLICAR ===")
    for idx, item in enumerate(seleccion, 1):
        tipo_lbl = "SERIE" if item["es_serie"] else "PELI"
        temp_lbl = f" · {item['temporada']}" if item["temporada"] else ""
        plats_lbl = ", ".join(item["plataformas"])
        print(
            f"  #{idx:02d} [{tipo_lbl}{temp_lbl}] {item['titulo']} ({item['anio']}) | "
            f"Nota: {item['nota_str']} | Score: {item['score']} | {plats_lbl} | {item['url']}"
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
    if not TMDB_API_KEY:
        raise RuntimeError("Falta TMDB_API_KEY en los Secrets de GitHub")

    top_mes = recopilar_candidatos()
    if not top_mes:
        print("No se encontraron candidatos suficientes.")
        return

    borrar_mensajes_anteriores()

    mes_obj, _ = obtener_mes_objetivo()
    nombre_mes = MESES_ES[mes_obj - 1]
    total = len(top_mes)

    mensajes_nuevos = []

    n_pelis = sum(1 for x in top_mes if not x["es_serie"])
    n_series = sum(1 for x in top_mes if x["es_serie"])
    cabecera = (
        f"🏆 <b>TOP {total} · LO MEJOR DE {nombre_mes}</b>\n\n"
        f"✨ <b>Las {total} joyas mejor valoradas</b> del mes ({n_pelis} películas y {n_series} series) entre todas las plataformas.\n\n"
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
        texto_enlace = "Ver ficha en FilmAffinity" if "filmaffinity.com" in item["url"] else "Ver ficha en TMDB"

        ficha = (
            f"<b>{etiqueta}</b>\n"
            f"📺 {hashtags}\n"
            f"🎬 <b>{item['titulo']}</b>{anio_txt}\n"
            f"🎞️ <b>Tipo:</b> {tipo_txt}\n"
            f"🎭 <b>Género:</b> {item['generos']}\n"
            f"⭐ <b>Calificación:</b> {item['nota_str']}\n"
            f"🔗 <a href=\"{item['url']}\">{texto_enlace}</a>"
        )

        if item["poster"]:
            mid = enviar_telegram_foto(item["poster"], ficha)
        else:
            mid = enviar_telegram_mensaje(ficha)

        if mid:
            mensajes_nuevos.append(mid)
            nuevos_ids.append(item["id"])
            if item.get("fa_id"):
                nuevos_ids.append(item["fa_id"])
        else:
            print(f"[AVISO] No se registró '{item['titulo']}' en el historial porque falló el envío a Telegram.")

        time.sleep(1.5)

    guardar_historial(nuevos_ids)
    guardar_mensajes_enviados(mensajes_nuevos)
    print(f"Publicación completada con {len(top_mes)} recomendaciones y {len(mensajes_nuevos)} mensajes registrados.")


if __name__ == "__main__":
    main()
