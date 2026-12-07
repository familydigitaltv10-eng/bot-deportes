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

# Catálogos de estrenos en plataformas en FilmAffinity España
FA_PLATAFORMAS = [
    ("Netflix", "https://www.filmaffinity.com/es/rdcat.php?id=new_netflix"),
    ("Prime Video", "https://www.filmaffinity.com/es/rdcat.php?id=new_amazon"),
    ("Max", "https://www.filmaffinity.com/es/rdcat.php?id=new_hbo_max"),
    ("Disney+", "https://www.filmaffinity.com/es/rdcat.php?id=new_disney_plus"),
    ("Movistar Plus+", "https://www.filmaffinity.com/es/rdcat.php?id=new_movistar_plus"),
    ("Apple TV+", "https://www.filmaffinity.com/es/rdcat.php?id=new_apple_tv_plus"),
    ("SkyShowtime", "https://www.filmaffinity.com/es/rdcat.php?id=new_skyshowtime"),
]

# También consultar calendario de series / plataformas de FilmAffinity
FA_CALENDARIOS_EXTRA = [
    "https://www.filmaffinity.com/es/calendar-tv.php"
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

PAISES_FA_EXCLUIDOS = {
    "india", "china", "corea del sur", "japón", "tailandia",
    "filipinas", "indonesia", "taiwán", "hong kong", "turquía",
    "egipto", "nigeria", "pakistán", "argentina"
}

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]

MESES_FA_MAP = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
    "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
    "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12
}


def obtener_mes_objetivo():
    """Devuelve (mes, año) del mes recién terminado."""
    hoy = datetime.now()
    if hoy.month == 1:
        return 12, hoy.year - 1
    return hoy.month - 1, hoy.year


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


def parsear_fecha_fa(texto_fecha, anio_por_defecto):
    """Extrae (dia, mes, anio) de textos como '15 de noviembre' o '15 de noviembre de 2026'."""
    if not texto_fecha:
        return None
    t = texto_fecha.lower()
    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)(?:\s+de\s+(20\d{2}))?", t)
    if not m:
        return None
    dia = int(m.group(1))
    mes_nombre = m.group(2)
    mes = MESES_FA_MAP.get(mes_nombre)
    if not mes:
        return None
    anio = int(m.group(3)) if m.group(3) else anio_por_defecto
    return dia, mes, anio


def extraer_candidatos_filmaffinity(mes_obj, anio_obj):
    """
    Extrae estrenos reales en plataformas de streaming en España desde FilmAffinity
    filtrando estrictamente los estrenados en mes_obj / anio_obj.
    """
    candidatos = {}
    print(f"Explorando estrenos en plataformas de FilmAffinity España para {mes_obj:02d}/{anio_obj}...")

    for plataforma, url_cat in FA_PLATAFORMAS:
        try:
            r = requests.get(url_cat, headers=HEADERS, timeout=18)
            if r.status_code != 200:
                print(f"  [AVISO] {plataforma}: HTTP {r.status_code}")
                continue
            soup = BeautifulSoup(r.text, "html.parser")

            fecha_actual = None
            # Recorrer bloques de fecha y tarjetas de estrenos en orden del DOM
            for elem in soup.select("div.rdate-cat, div.rd-date, div.movie-card, div.mc-right"):
                clases = elem.get("class") or []
                if any(c in ("rdate-cat", "rd-date") for c in clases):
                    parsed = parsear_fecha_fa(elem.get_text(" ", strip=True), anio_obj)
                    if parsed:
                        fecha_actual = parsed
                    continue

                a_tit = elem.select_one("a[href*='/es/film']")
                if not a_tit:
                    continue
                m_id = re.search(r"/es/film(\d+)\.html", a_tit.get("href", ""))
                if not m_id:
                    continue
                fa_id = m_id.group(1)

                # Comprobar fecha asociada (del bloque superior o dentro de la tarjeta)
                fecha_item = fecha_actual
                txt_card = elem.get_text(" ", strip=True)
                parsed_local = parsear_fecha_fa(txt_card, anio_obj)
                if parsed_local:
                    fecha_item = parsed_local

                if not fecha_item:
                    # Buscar encabezado previo de fecha en el árbol
                    prev_date = elem.find_previous(["div", "h2", "h3"], class_=re.compile(r"rdate|date"))
                    if prev_date:
                        fecha_item = parsear_fecha_fa(prev_date.get_text(" ", strip=True), anio_obj)

                if not fecha_item:
                    continue

                _, mes_f, anio_f = fecha_item
                if mes_f != mes_obj or anio_f != anio_obj:
                    continue

                titulo_raw = a_tit.get_text(" ", strip=True)
                es_serie = "(serie de tv)" in titulo_raw.lower() or "(miniserie de tv)" in titulo_raw.lower() or "temporada" in txt_card.lower()
                titulo_limpio = re.sub(r"\s*\((?:Serie de TV|Miniserie de TV)\)", "", titulo_raw, flags=re.I).strip()

                entry = candidatos.setdefault(
                    fa_id,
                    {
                        "id": f"fa_{fa_id}",
                        "fa_id": fa_id,
                        "titulo": titulo_limpio,
                        "titulo_raw": titulo_raw,
                        "es_serie": es_serie,
                        "plataformas": [],
                        "url": f"https://www.filmaffinity.com/es/film{fa_id}.html"
                    }
                )
                if plataforma not in entry["plataformas"]:
                    entry["plataformas"].append(plataforma)

            time.sleep(0.4)
        except Exception as e:
            print(f"  [AVISO] Error leyendo {plataforma} en FilmAffinity: {e}")

    # Revisar también calendar-tv.php para series estrenadas en plataformas en el mes objetivo
    for url_cal in FA_CALENDARIOS_EXTRA:
        try:
            r = requests.get(url_cal, headers=HEADERS, timeout=18)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            fecha_actual = None
            for elem in soup.select("div.rdate-cat, div.rd-date, div.movie-card"):
                clases = elem.get("class") or []
                if any(c in ("rdate-cat", "rd-date") for c in clases):
                    parsed = parsear_fecha_fa(elem.get_text(" ", strip=True), anio_obj)
                    if parsed:
                        fecha_actual = parsed
                    continue
                if not fecha_actual or fecha_actual[1] != mes_obj or fecha_actual[2] != anio_obj:
                    continue
                a_tit = elem.select_one("a[href*='/es/film']")
                if not a_tit:
                    continue
                m_id = re.search(r"/es/film(\d+)\.html", a_tit.get("href", ""))
                if not m_id:
                    continue
                fa_id = m_id.group(1)
                titulo_raw = a_tit.get_text(" ", strip=True)
                titulo_limpio = re.sub(r"\s*\((?:Serie de TV|Miniserie de TV)\)", "", titulo_raw, flags=re.I).strip()

                # Detectar plataforma en el texto o alt de imagen de la tarjeta
                plats_detectadas = []
                txt_all = elem.get_text(" ", strip=True).lower()
                for img in elem.select("img[alt], img[title]"):
                    txt_all += " " + (img.get("alt") or "").lower() + " " + (img.get("title") or "").lower()
                for nombre_p, _ in FA_PLATAFORMAS:
                    if nombre_p.lower().replace("+", "") in txt_all:
                        plats_detectadas.append(nombre_p)
                if not plats_detectadas:
                    continue

                entry = candidatos.setdefault(
                    fa_id,
                    {
                        "id": f"fa_{fa_id}",
                        "fa_id": fa_id,
                        "titulo": titulo_limpio,
                        "titulo_raw": titulo_raw,
                        "es_serie": True,
                        "plataformas": [],
                        "url": f"https://www.filmaffinity.com/es/film{fa_id}.html"
                    }
                )
                for p in plats_detectadas:
                    if p not in entry["plataformas"]:
                        entry["plataformas"].append(p)
        except Exception as e:
            print(f"  [AVISO] Error en calendar-tv.php: {e}")

    print(f"Total estrenos detectados en FilmAffinity España ({mes_obj:02d}/{anio_obj}): {len(candidatos)}")
    return list(candidatos.values())


def inspeccionar_ficha_filmaffinity(item, anio_obj):
    """
    Lee la ficha oficial de FilmAffinity:
    - Filtra documentales, países vetados, notas < 6.0 y series eternas (>= 7 temporadas).
    - Extrae nota oficial, votos, género, año, título original y temporada.
    """
    try:
        r = requests.get(item["url"], headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        # Título completo en h1
        h1 = soup.find("h1", id="main-title")
        h1_txt = h1.get_text(" ", strip=True) if h1 else item["titulo_raw"]
        if "(serie de tv)" in h1_txt.lower():
            item["es_serie"] = True
            item["temporada"] = "Serie"
        elif "(miniserie de tv)" in h1_txt.lower():
            item["es_serie"] = True
            item["temporada"] = "Miniserie"

        # Extraer campos de la ficha <dl class="movie-info">
        info_dl = soup.find("dl", class_="movie-info")
        titulo_orig = ""
        anio_ficha = ""
        generos = []
        sinopsis = ""

        if info_dl:
            for dt in info_dl.find_all("dt"):
                clave = dt.get_text(strip=True).lower()
                dd = dt.find_next_sibling("dd")
                if not dd:
                    continue
                val = dd.get_text(" ", strip=True)
                if "título original" in clave:
                    titulo_orig = re.sub(r"\s*aka\s*$", "", val, flags=re.I).strip()
                elif clave == "año":
                    m_y = re.search(r"(19\d{2}|20\d{2})", val)
                    if m_y:
                        anio_ficha = m_y.group(1)
                elif "país" in clave:
                    if any(p in val.lower() for p in PAISES_FA_EXCLUIDOS):
                        return None
                elif "género" in clave:
                    if "documental" in val.lower():
                        return None
                    generos = [g.strip() for g in re.split(r"[\.|·]", val) if g.strip() and "serie de tv" not in g.lower() and "miniserie" not in g.lower()]
                elif "sinopsis" in clave:
                    sinopsis = val

        # Verificar país por bandera también
        pais_tag = soup.find("span", id="country-img")
        if pais_tag and pais_tag.find("img"):
            pais_alt = pais_tag.find("img").get("alt", "").strip().lower()
            if any(p in pais_alt for p in PAISES_FA_EXCLUIDOS):
                return None

        # Detectar temporada en sinopsis o título (ej. "3ª temporada", "Temporada 2")
        if item["es_serie"]:
            m_temp = re.search(r"(\d+)[ªa]?\s+temporada|temporada\s+(\d+)", f"{h1_txt} {sinopsis}", flags=re.I)
            if m_temp:
                num_t = int(m_temp.group(1) or m_temp.group(2))
                if num_t >= 7:
                    return None
                item["temporada"] = f"Temporada {num_t}"
            elif item.get("temporada") != "Miniserie":
                item["temporada"] = "Temporada 1"

        # Evitar películas antiguas de catálogo que no sean estrenos recientes
        anio_num = int(anio_ficha) if anio_ficha.isdigit() else anio_obj
        if not item["es_serie"] and anio_num < (anio_obj - 1):
            return None

        # Nota oficial y número de votos en FilmAffinity
        rating_tag = soup.find("div", id="movie-rat-avg")
        if not rating_tag:
            return None
        nota_fa = rating_tag.get_text(strip=True).replace(".", ",")
        if not re.match(r"^\d,\d$", nota_fa):
            return None
        nota_num = float(nota_fa.replace(",", "."))
        if nota_num < 6.0:
            return None

        votos_tag = soup.find("div", id="movie-count-rat")
        votos_num = 0
        if votos_tag:
            m_v = re.search(r"([\d\.]+)", votos_tag.get_text())
            if m_v:
                votos_num = int(m_v.group(1).replace(".", ""))

        # Exigir un mínimo de votos en FilmAffinity para asegurar relevancia y tirón real
        if votos_num < 35:
            return None

        item["titulo_orig"] = titulo_orig
        item["anio"] = anio_ficha or str(anio_obj)
        item["nota_num"] = nota_num
        item["nota_str"] = nota_fa
        item["votos_fa"] = votos_num
        item["generos"] = " · ".join(generos[:3]) if generos else ("Serie" if item["es_serie"] else "Cine")

        # Puntuación combinando nota oficial de FilmAffinity + volumen de votos (tirón comercial)
        bonus_votos = min(votos_num / 400.0, 2.2)
        bonus_plats = 0.25 * (len(item["plataformas"]) - 1)
        item["score"] = round(nota_num + bonus_votos + bonus_plats, 3)

        return item
    except Exception:
        return None


def buscar_poster_tmdb(item):
    """Obtiene el póster oficial en alta calidad desde TMDB."""
    if not TMDB_API_KEY:
        return None
    endpoint = "/search/tv" if item["es_serie"] else "/search/movie"
    consultas = [item["titulo"]]
    if item.get("titulo_orig") and item["titulo_orig"].lower() != item["titulo"].lower():
        consultas.append(item["titulo_orig"])

    for q in consultas:
        try:
            params = {"api_key": TMDB_API_KEY, "language": "es-ES", "query": q}
            if item.get("anio") and item["anio"].isdigit():
                key_y = "first_air_date_year" if item["es_serie"] else "year"
                params[key_y] = int(item["anio"])
            r = requests.get(f"{TMDB_BASE}{endpoint}", params=params, timeout=12)
            if r.status_code != 200:
                continue
            results = r.json().get("results") or []
            if results and results[0].get("poster_path"):
                return f"{TMDB_IMG_BASE}{results[0]['poster_path']}"
        except Exception:
            continue
    return None


def recopilar_candidatos():
    enviados = cargar_historial()
    mes_obj, anio_obj = obtener_mes_objetivo()

    crudos = extraer_candidatos_filmaffinity(mes_obj, anio_obj)
    if not crudos:
        return []

    print(f"Analizando fichas oficiales de {len(crudos)} candidatos en FilmAffinity...")
    validos_pelis = []
    validos_series = []

    for cand in crudos:
        if cand["id"] in enviados or cand["fa_id"] in enviados:
            continue
        time.sleep(0.35)
        ficha = inspeccionar_ficha_filmaffinity(cand, anio_obj)
        if not ficha:
            continue
        if ficha["es_serie"]:
            validos_series.append(ficha)
        else:
            validos_pelis.append(ficha)

    validos_pelis.sort(key=lambda x: x["score"], reverse=True)
    validos_series.sort(key=lambda x: x["score"], reverse=True)

    print(f"Candidatos válidos tras filtro de calidad -> Películas: {len(validos_pelis)} | Series: {len(validos_series)}")

    top_pelis = validos_pelis[:5]
    top_series = validos_series[:5]
    seleccion = sorted(top_pelis + top_series, key=lambda x: x["score"], reverse=True)[:10]

    # Buscar póster en TMDB solo para los 10 finalistas
    for item in seleccion:
        item["poster"] = buscar_poster_tmdb(item)

    print("\n=== TOP 10 DEFINITIVO A PUBLICAR (FILMAFFINITY) ===")
    for idx, item in enumerate(seleccion, 1):
        tipo_lbl = "SERIE" if item["es_serie"] else "PELI"
        temp_lbl = f" · {item['temporada']}" if item.get("temporada") else ""
        plats_lbl = ", ".join(item["plataformas"])
        print(
            f"  #{idx:02d} [{tipo_lbl}{temp_lbl}] {item['titulo']} ({item['anio']}) | "
            f"Nota: {item['nota_str']} ({item['votos_fa']} votos) | {plats_lbl} | {item['url']}"
        )
    print("==================================================\n")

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
        print("No se encontraron candidatos suficientes en FilmAffinity.")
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
            if item.get("temporada") == "Miniserie":
                tipo_txt = "Miniserie"
            elif item.get("temporada"):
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

        if item.get("poster"):
            mid = enviar_telegram_foto(item["poster"], ficha)
        else:
            mid = enviar_telegram_mensaje(ficha)

        if mid:
            mensajes_nuevos.append(mid)
            nuevos_ids.append(item["id"])
            nuevos_ids.append(item["fa_id"])
        else:
            print(f"[AVISO] No se registró '{item['titulo']}' en el historial porque falló el envío a Telegram.")

        time.sleep(1.5)

    guardar_historial(nuevos_ids)
    guardar_mensajes_enviados(mensajes_nuevos)
    print(f"Publicación completada con {len(top_mes)} recomendaciones y {len(mensajes_nuevos)} mensajes registrados.")


if __name__ == "__main__":
    main()
