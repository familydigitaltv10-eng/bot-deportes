import os
import re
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

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]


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


def consultar_justwatch_espana(object_type="MOVIE", limite=40):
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
              scoring {
                imdbScore
                imdbVotes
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
    variables = {
        "country": "ES",
        "language": "es",
        "first": limite,
        "filter": {
            "objectTypes": [object_type],
            "packages": JW_PACKAGES_ES,
            "monetizationTypes": ["FLATRATE"]
        }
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
            poster_url = ""
            if poster_raw:
                poster_clean = poster_raw.replace("{profile}", "s592").replace("{format}", "jpg")
                poster_url = f"https://images.justwatch.com{poster_clean}" if poster_clean.startswith("/") else poster_clean

            resultados.append({
                "jw_id": node.get("id", ""),
                "titulo": titulo,
                "anio": content.get("originalReleaseYear") or 0,
                "es_serie": (object_type == "SHOW"),
                "temporadas": temporadas,
                "poster_jw": poster_url
            })
        print(f"JustWatch España ({object_type}): {len(resultados)} candidatos populares ahora mismo.")
        return resultados
    except Exception as e:
        print(f"[ERROR] Excepción consultando JustWatch ({object_type}): {e}")
        return []


def buscar_ficha_filmaffinity(titulo, anio=0, es_serie=False):
    """Localiza la ficha exacta en FilmAffinity y verifica país y géneros."""
    q = urllib.parse.quote_plus(titulo)
    url_search = f"https://www.filmaffinity.com/es/search.php?stext={q}&stype=title"
    try:
        r = requests.get(url_search, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None

        film_id = None
        m_direct = re.search(r"/es/film(\d+)\.html", r.url)
        if m_direct:
            film_id = m_direct.group(1)
        else:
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

            if mejor_puntos >= 3:
                film_id = mejor_id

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

        return {"id": film_id, "url": url_ficha, "poster_fa": poster_fa, "valido": True}
    except Exception:
        return None


def validar_poster_url(url):
    if not url or not url.startswith("http"):
        return False
    try:
        r = requests.head(url, headers=HEADERS, timeout=8, allow_redirects=True)
        if r.status_code == 200 and "image" in r.headers.get("Content-Type", "").lower():
            return True
    except Exception:
        pass
    return False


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

        # Priorizar póster de JustWatch (rápido y fiable en Telegram) o fallback a FilmAffinity
        poster = None
        if validar_poster_url(item.get("poster_jw")):
            poster = item["poster_jw"]
        elif fa_info and validar_poster_url(fa_info.get("poster_fa")):
            poster = fa_info["poster_fa"]

        if not poster:
            continue

        seleccion.append({
            "id": fid,
            "titulo": item["titulo"],
            "anio": str(item["anio"]) if item["anio"] else "",
            "poster": poster,
            "url": url_fa
        })
        print(f"  [OK][{object_type}] #{len(seleccion)} {item['titulo']} ({item['anio']})")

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
                for msg in r.json().get("result", []):
                    if msg.get("message_id"):
                        ids_enviados.append(msg["message_id"])
                print(f"Álbum pósteres enviado ({len(lote)} fotos): {r.status_code}")
            else:
                print(f"[AVISO] Fallo al enviar álbum ({r.status_code}): {r.text[:200]}")
        except Exception as e:
            print(f"[AVISO] Excepción al enviar álbum: {e}")
        time.sleep(1.5)

    return ids_enviados


def construir_bloque_lista(items, encabezado_lista):
    lineas = [encabezado_lista, ""]
    for idx, item in enumerate(items, 1):
        titulo_seguro = html.escape(item["titulo"])
        lineas.append(f"<b>{idx}.</b> <b>{titulo_seguro}</b>")
        lineas.append(f"🔗 <a href=\"{item['url']}\">Ver ficha en FilmAffinity</a>")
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
        time.sleep(1.5)

        texto_pelis = construir_bloque_lista(
            top_pelis,
            f"🎬 <b>TOP {len(top_pelis)} PELÍCULAS MÁS VISTAS AHORA EN ESPAÑA</b>"
        )
        mid_txt_pelis = enviar_telegram_mensaje(texto_pelis)
        if mid_txt_pelis:
            mensajes_nuevos.append(mid_txt_pelis)
        nuevos_ids.extend(x["id"] for x in top_pelis if x.get("id"))
        time.sleep(1.5)

    if top_series:
        mid_alb_series = enviar_album_posters(
            top_series,
            f"📺 <b>TOP {len(top_series)} SERIES MÁS VISTAS AHORA EN ESPAÑA ({fecha_str})</b>"
        )
        mensajes_nuevos.extend(mid_alb_series)
        time.sleep(1.5)

        texto_series = construir_bloque_lista(
            top_series,
            f"📺 <b>TOP {len(top_series)} SERIES MÁS VISTAS AHORA EN ESPAÑA</b>"
        )
        mid_txt_series = enviar_telegram_mensaje(texto_series)
        if mid_txt_series:
            mensajes_nuevos.append(mid_txt_series)
        nuevos_ids.extend(x["id"] for x in top_series if x.get("id"))
        time.sleep(1.5)

    guardar_historial(nuevos_ids)
    guardar_mensajes_enviados(mensajes_nuevos)
    print(f"Publicación completada: {len(top_pelis)} películas y {len(top_series)} series.")


if __name__ == "__main__":
    main()
