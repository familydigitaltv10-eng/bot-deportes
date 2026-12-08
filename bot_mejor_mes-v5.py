import os
import re
import json
import time
import html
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

JUSTWATCH_GRAPHQL = "https://apis.justwatch.com/graphql"

# Principales plataformas en España en JustWatch:
# nfx=Netflix, amp=Prime Video, dnp=Disney+, mvp=Movistar Plus+, atp=Apple TV+, sks=SkyShowtime, max/hbm=Max
JW_PACKAGES_ES = ["nfx", "amp", "dnp", "mvp", "atp", "sks", "max", "hbm"]

GENEROS_EXCLUIDOS = {
    "documental", "documentary", "falso documental", "mockumentary",
    "spin-off", "monólogo", "stand-up", "concierto", "reality",
    "reality tv", "telefilm", "mediometraje", "cortometraje",
    "religión", "biblia", "telenovela", "soap opera", "variedades",
    "animación para adultos", "doc"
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


def normalizar_titulo_clave(texto):
    if not texto:
        return ""
    limpio = re.sub(r"\([^)]*\)", "", texto.lower())
    limpio = re.sub(r"[:\-–—·]+", " ", limpio)
    limpio = re.sub(r"[^a-z0-9áéíóúñü\s]", "", limpio)
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio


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
                print(f"  [TELEGRAM 429] Límite de envíos alcanzado. Esperando {espera}s (intento {intento}/{max_intentos})...")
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


def consultar_justwatch_espana(object_type="MOVIE", limite=45):
    """
    Consulta lo más visto AHORA MISMO en streaming en España vía JustWatch GraphQL.
    object_type: 'MOVIE' o 'SHOW'
    """
    query = """
    query GetPopularTitles(
      $country: Country!
      $language: Language!
      $first: Int!
      $filter: TitleFilter
    ) {
      popularTitles(
        country: $country
        first: $first
        filter: $filter
        sortBy: POPULAR
      ) {
        edges {
          node {
            id
            objectType
            content(country: $country, language: $language) {
              title
              originalReleaseYear
              posterUrl
              genres {
                translation(language: $language)
                shortName
              }
            }
            ... on Show {
              totalSeasonCount
            }
          }
        }
      }
    }
    """
    anio_actual = datetime.now().year
    jw_filter = {
        "objectTypes": [object_type],
        "packages": JW_PACKAGES_ES,
        "monetizationTypes": ["FLATRATE"]
    }
    if object_type == "MOVIE":
        jw_filter["releaseYear"] = {"min": anio_actual - 1, "max": anio_actual}

    variables = {
        "country": "ES",
        "language": "es",
        "first": limite,
        "filter": jw_filter
    }

    try:
        r = requests.post(
            JUSTWATCH_GRAPHQL,
            json={"query": query, "variables": variables},
            headers={**HEADERS, "Content-Type": "application/json"},
            timeout=20
        )
        if r.status_code != 200:
            print(f"[ERROR] JustWatch HTTP {r.status_code}: {r.text[:200]}")
            return []
        data = r.json()
        edges = data.get("data", {}).get("popularTitles", {}).get("edges", [])
        resultados = []
        for edge in edges:
            node = edge.get("node", {})
            content = node.get("content", {})
            titulo = (content.get("title") or "").strip()
            if not titulo:
                continue

            # Excluir series de 7 o más temporadas
            temporadas = node.get("totalSeasonCount") or 0
            if object_type == "SHOW" and temporadas >= 7:
                continue

            # Excluir géneros vetados desde JustWatch
            generos_jw = content.get("genres") or []
            desc_gen = False
            for g in generos_jw:
                t_gen = (g.get("translation") or "").strip().lower()
                s_gen = (g.get("shortName") or "").strip().lower()
                if t_gen in GENEROS_EXCLUIDOS or s_gen in GENEROS_EXCLUIDOS:
                    desc_gen = True
                    break
            if desc_gen:
                continue

            poster_raw = content.get("posterUrl") or ""
            poster_urls = []
            if poster_raw:
                for perfil in ("s592", "s718", "s332"):
                    p_clean = poster_raw.replace("{profile}", perfil).replace("{format}", "jpg")
                    full_u = f"https://images.justwatch.com{p_clean}" if p_clean.startswith("/") else p_clean
                    if full_u not in poster_urls:
                        poster_urls.append(full_u)

            anio_estreno = content.get("originalReleaseYear") or 0
            if object_type == "MOVIE" and anio_estreno > 0 and anio_estreno < (anio_actual - 1):
                continue

            resultados.append({
                "jw_id": node.get("id", ""),
                "titulo": titulo,
                "anio": anio_estreno,
                "es_serie": (object_type == "SHOW"),
                "temporadas": temporadas,
                "posters_jw": poster_urls
            })
        print(f"JustWatch España ({object_type}): {len(resultados)} candidatos populares ahora mismo.")
        return resultados
    except Exception as e:
        print(f"[ERROR] Excepción consultando JustWatch ({object_type}): {e}")
        return []


def _buscar_id_fa(titulo, anio, es_serie, stype="title"):
    q = urllib.parse.quote_plus(titulo)
    url_search = f"https://www.filmaffinity.com/es/search.php?stext={q}&stype={stype}"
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

    return mejor_id if mejor_puntos >= 3 else None


def buscar_ficha_filmaffinity(titulo, anio=0, es_serie=False):
    """Localiza la ficha exacta en FilmAffinity y verifica país y géneros."""
    try:
        film_id = _buscar_id_fa(titulo, anio, es_serie, stype="title")
        if not film_id:
            time.sleep(0.3)
            film_id = _buscar_id_fa(titulo, anio, es_serie, stype="all")

        if not film_id:
            return None

        url_ficha = f"https://www.filmaffinity.com/es/film{film_id}.html"
        time.sleep(0.35)
        rf = requests.get(url_ficha, headers=HEADERS, timeout=15)
        if rf.status_code != 200:
            return {"id": film_id, "url": url_ficha, "poster_fa": None, "valido": True}

        soup_f = BeautifulSoup(rf.text, "html.parser")

        # Verificar país vetado
        pais_tag = soup_f.find("span", id="country-img")
        if pais_tag and pais_tag.find("img"):
            pais = pais_tag.find("img").get("alt", "").strip().lower()
            if any(p in pais for p in PAISES_EXCLUIDOS):
                return {"valido": False}

        # Verificar géneros excluidos
        for g in soup_f.select("dd.card-genres a"):
            txt_low = g.get_text(strip=True).lower()
            if txt_low in GENEROS_EXCLUIDOS or any(ex in txt_low for ex in ("falso documental", "spin-off", "documental")):
                return {"valido": False}

        # Extraer póster grande de FilmAffinity como alternativa
        poster_fa = None
        img_box = soup_f.find("div", id="movie-main-image-container")
        if img_box:
            a_tag = img_box.find("a", class_="lightbox")
            if a_tag and a_tag.get("href"):
                href_p = a_tag["href"].strip()
                poster_fa = f"https:{href_p}" if href_p.startswith("//") else href_p
            else:
                img_tag = img_box.find("img")
                if img_tag and img_tag.get("src"):
                    src_p = img_tag["src"].replace("-msmall", "-large").replace("-mmed", "-large").strip()
                    poster_fa = f"https:{src_p}" if src_p.startswith("//") else src_p

        return {"id": film_id, "url": url_ficha, "poster_fa": poster_fa, "valido": True}
    except Exception:
        return None


def descargar_imagen_valida(urls_candidatas):
    """
    Descarga la imagen del cartel en memoria y verifica que sea un JPEG o PNG real.
    Subir los bytes directamente a Telegram evita que Telegram rechace álbumes por bloqueos hotlink.
    """
    for url in urls_candidatas:
        if not url or not url.startswith("http"):
            continue
        try:
            r = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
            if r.status_code != 200:
                continue
            contenido = r.content
            if len(contenido) < 2500:
                continue
            # Verificar firma JPEG o PNG (Telegram sendMediaGroup acepta ambos sin fallar)
            if contenido[:2] == b"\xff\xd8":
                return contenido, "jpg", "image/jpeg"
            if contenido[:4] == b"\x89PNG":
                return contenido, "png", "image/png"
        except Exception:
            continue
    return None, None, None


def recopilar_top10_actual(object_type, enviados):
    candidatos = consultar_justwatch_espana(object_type=object_type, limite=45)
    seleccion = []

    for item in candidatos:
        if len(seleccion) >= 10:
            break
        clave_hist = item["jw_id"]
        if clave_hist in enviados:
            continue

        time.sleep(0.35)
        fa_info = buscar_ficha_filmaffinity(item["titulo"], anio=item["anio"], es_serie=item["es_serie"])

        if fa_info and not fa_info.get("valido", True):
            print(f"  [DESCARTADO FA] {item['titulo']}")
            continue

        fid = fa_info["id"] if fa_info and fa_info.get("id") else clave_hist
        if fid in enviados:
            continue

        url_fa = (
            fa_info["url"]
            if fa_info and fa_info.get("url")
            else f"https://www.filmaffinity.com/es/search.php?stext={urllib.parse.quote_plus(item['titulo'])}"
        )

        # Descargar y verificar el cartel en memoria (JustWatch primero, FilmAffinity como respaldo)
        candidatos_poster = list(item.get("posters_jw") or [])
        if fa_info and fa_info.get("poster_fa"):
            candidatos_poster.append(fa_info["poster_fa"])

        img_bytes, img_ext, img_mime = descargar_imagen_valida(candidatos_poster)
        if not img_bytes:
            print(f"  [SIN CARTEL VÁLIDO] {item['titulo']}")
            continue

        seleccion.append({
            "id": fid,
            "titulo": item["titulo"],
            "anio": str(item["anio"]) if item["anio"] else "",
            "poster_bytes": img_bytes,
            "poster_ext": img_ext,
            "poster_mime": img_mime,
            "url": url_fa
        })
        print(f"  [OK][{object_type}] #{len(seleccion)} {item['titulo']} ({item['anio']}) -> {url_fa}")

    return seleccion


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


def enviar_album_posters(items, titulo_album):
    """Sube los carteles directamente como archivos adjuntos (attach://) para garantizar el envío del álbum."""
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

            entrada = {
                "type": "photo",
                "media": f"attach://{attach_key}",
                "parse_mode": "HTML"
            }
            if idx == 0:
                entrada["caption"] = titulo_album[:1020]
            media.append(entrada)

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
            print(f"Álbum carteles enviado OK ({len(lote)} fotos).")
        else:
            print(f"[AVISO] Fallo al enviar álbum completo ({len(lote)} fotos). Probando en lotes de 5...")
            for sub_i in range(0, len(lote), 5):
                sub_lote = lote[sub_i:sub_i + 5]
                sub_media = []
                sub_files = {}
                for s_idx, s_item in enumerate(sub_lote):
                    ak = f"photo_{s_idx}"
                    sub_files[ak] = (f"poster_{s_idx}.{s_item.get('poster_ext', 'jpg')}", s_item["poster_bytes"], s_item.get("poster_mime", "image/jpeg"))
                    ent = {"type": "photo", "media": f"attach://{ak}", "parse_mode": "HTML"}
                    if sub_i == 0 and s_idx == 0:
                        ent["caption"] = titulo_album[:1020]
                    sub_media.append(ent)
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


def construir_bloque_lista(items, encabezado_lista):
    lineas = [encabezado_lista, ""]
    for idx, item in enumerate(items, 1):
        titulo_seguro = html.escape(item["titulo"])
        url_segura = html.escape(item["url"], quote=True)
        lineas.append(f"<b>{idx}.</b> <b>{titulo_seguro}</b>")
        lineas.append(f"🔗 <a href=\"{url_segura}\">Ver ficha en FilmAffinity</a>")
        lineas.append("")
    return "\n".join(lineas).strip()


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN")

    enviados = cargar_historial()
    top_pelis = recopilar_top10_actual("MOVIE", enviados)
    top_series = recopilar_top10_actual("SHOW", enviados)

    if not top_pelis and not top_series:
        print("No se encontraron títulos para publicar.")
        return

    borrar_mensajes_anteriores()

    hoy = datetime.now()
    fecha_str = hoy.strftime("%d/%m/%Y")
    mensajes_nuevos = []
    nuevos_ids = []

    if top_pelis:
        mid_alb_pelis = enviar_album_posters(
            top_pelis,
            f"🎬 <b>TOP {len(top_pelis)} PELÍCULAS MÁS VISTAS AHORA EN ESPAÑA ({fecha_str})</b>"
        )
        mensajes_nuevos.extend(mid_alb_pelis)

        texto_pelis = construir_bloque_lista(
            top_pelis,
            f"🎬 <b>TOP {len(top_pelis)} PELÍCULAS MÁS VISTAS AHORA EN ESPAÑA</b>"
        )
        mid_txt_pelis = enviar_telegram_mensaje(texto_pelis)
        if mid_txt_pelis:
            mensajes_nuevos.append(mid_txt_pelis)
        nuevos_ids.extend(x["id"] for x in top_pelis if x.get("id"))
        time.sleep(5)

    if top_series:
        mid_alb_series = enviar_album_posters(
            top_series,
            f"📺 <b>TOP {len(top_series)} SERIES MÁS VISTAS AHORA EN ESPAÑA ({fecha_str})</b>"
        )
        mensajes_nuevos.extend(mid_alb_series)

        texto_series = construir_bloque_lista(
            top_series,
            f"📺 <b>TOP {len(top_series)} SERIES MÁS VISTAS AHORA EN ESPAÑA</b>"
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
