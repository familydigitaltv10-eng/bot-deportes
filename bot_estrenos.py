import os, re, sys, json, time, requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ID_TEMA = 2693

ARCHIVO_CONTROL = "ultimo_envio_estrenos.txt"
ARCHIVO_IDS = "mensajes_estrenos.json"
ARCHIVO_HISTORIAL = "historial_estrenos.json"

TOPE_PELIS = 5
TOPE_SERIES = 5
NOTA_MINIMA = 6.0

URL_BASE_FA = "https://www.filmaffinity.com/es/cat_new_netflix.html"

PLATAFORMAS_CONFIG = [
    {"nombre": "#Netflix", "claves": ["netflix"], "fallback": "https://www.filmaffinity.com/es/cat_new_netflix.html"},
    {"nombre": "#PrimeVideo", "claves": ["amazon", "prime"], "fallback": "https://www.filmaffinity.com/es/cat_new_amazon.html"},
    {"nombre": "#Max", "claves": ["max", "hbo"], "fallback": "https://www.filmaffinity.com/es/cat_new_max.html"},
    {"nombre": "#DisneyPlus", "claves": ["disney"], "fallback": "https://www.filmaffinity.com/es/cat_new_disney_plus.html"},
    {"nombre": "#MovistarPlus", "claves": ["movistar"], "fallback": "https://www.filmaffinity.com/es/cat_new_movistar.html"},
    {"nombre": "#AppleTVPlus", "claves": ["apple"], "fallback": "https://www.filmaffinity.com/es/cat_apple_tv_plus.html"},
    {"nombre": "#SkyShowtime", "claves": ["skyshowtime"], "fallback": "https://www.filmaffinity.com/es/cat_new_skyshowtime.html"}
]

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0", "Accept-Language": "es-ES,es;q=0.9", "Referer": "https://www.filmaffinity.com/es/"}
BLOQUEADOS_GENERO = {"documental", "docuserie", "telefilm", "mediometraje", "cortometraje", "especial de tv", "reality", "concurso", "concierto", "videoclip", "stand-up", "showtv", "monólogo"}
PAISES_PERMITIDOS = {"estados unidos", "españa", "reino unido", "francia", "alemania", "italia", "canadá", "australia", "irlanda", "méxico", "argentina", "suecia", "noruega", "dinamarca", "bélgica", "países bajos", "nueva zelanda"}
PAISES_BLOQUEADOS = {"india", "corea", "turquía", "china", "japón", "tailandia", "indonesia", "filipinas", "vietnam", "malasia", "taiwán", "pakistán", "nigeria"}
PAISES_TOP = {"estados unidos", "españa", "reino unido"}

def extraer_film_id(url):
    m = re.search(r"film(\d+)\.html", url)
    return m.group(1) if m else url.strip().lower()

def cargar_json_lista(ruta):
    if os.path.exists(ruta):
        try:
            with open(ruta, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []
    return []

def guardar_json_lista(ruta, lista):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=2)

def apuntar_id_mensaje(nuevo_id):
    ids = cargar_json_lista(ARCHIVO_IDS)
    if nuevo_id not in ids:
        ids.append(nuevo_id)
        guardar_json_lista(ARCHIVO_IDS, ids)

def limpiar_estrenos_anteriores():
    ids_a_borrar = cargar_json_lista(ARCHIVO_IDS)
    if not ids_a_borrar:
        print("ℹ️ No hay mensajes anteriores registrados para borrar.")
        return

    print(f"🗑️ Intentando eliminar {len(ids_a_borrar)} mensajes de la semana anterior...")
    url_del_lote = f"https://api.telegram.org/bot{TOKEN}/deleteMessages"
    url_del_uno = f"https://api.telegram.org/bot{TOKEN}/deleteMessage"

    for i in range(0, len(ids_a_borrar), 100):
        lote = ids_a_borrar[i:i + 100]
        try:
            r = requests.post(url_del_lote, json={"chat_id": CHAT_ID, "message_ids": lote}, timeout=15)
            if r.status_code == 200 and r.json().get("ok"):
                print(f"  ✅ Lote eliminado ({len(lote)} mensajes).")
            else:
                print(f"  ⚠️ Falló borrado en lote ({r.text}). Probando uno a uno...")
                for mid in lote:
                    try:
                        requests.post(url_del_uno, json={"chat_id": CHAT_ID, "message_id": mid}, timeout=10)
                    except Exception:
                        pass
        except Exception as e:
            print(f"  ⚠️ Error borrando mensajes anteriores: {e}")

    guardar_json_lista(ARCHIVO_IDS, [])

def descubrir_urls_plataformas():
    urls_detectadas = {}
    try:
        r = requests.get(URL_BASE_FA, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href, texto = a["href"].strip(), a.get_text(" ", strip=True).lower()
                if "cat_new_" in href or "cat_apple" in href:
                    full_url = href if href.startswith("http") else ("https://www.filmaffinity.com" + href if href.startswith("/") else "https://www.filmaffinity.com/es/" + href)
                    urls_detectadas[texto + " " + full_url.lower()] = full_url
    except Exception:
        pass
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
        resultado.append((plat["nombre"], url_final))
    return resultado

def es_caratula_valida(url_img):
    return bool(url_img and url_img.startswith("http") and "noimg" not in url_img.lower())

def buscar_poster_espana(url_ficha):
    m_id = re.search(r"film(\d+)\.html", url_ficha)
    if not m_id:
        return None
    try:
        r = requests.get(f"https://www.filmaffinity.com/es/movieimage.php?idfilm={m_id.group(1)}", headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")
        for bloque in soup.select(".movie-img-wrapper, .poster-item, figure, div"):
            txt, img = bloque.get_text(" ", strip=True).lower(), bloque.find("img")
            if not img:
                continue
            alt = (img.get("alt", "") + " " + img.get("title", "")).lower()
            if ("españa" in txt or "españa" in alt) and len(txt) < 120:
                link_hd = bloque.find("a", href=re.compile(r"pics\.filmaffinity\.com"))
                if link_hd and es_caratula_valida(link_hd.get("href", "").strip()):
                    return link_hd["href"].strip()
                src = (img.get("src") or img.get("data-src") or "").strip()
                if "pics.filmaffinity.com" in src and es_caratula_valida(src):
                    return re.sub(r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src)
    except Exception:
        pass
    return None

def extraer_pais(soup):
    for dt in soup.select("dl.movie-info dt"):
        if "país" in dt.get_text(strip=True).lower():
            dd = dt.find_next_sibling("dd")
            if dd:
                alts = " ".join(img.get("alt", "") for img in dd.find_all("img"))
                return (dd.get_text(" ", strip=True) + " " + alts).strip().lower()
    return ""

def analizar_generos(soup):
    todos = []
    for a in soup.select('span[itemprop="genre"] a, dd.card-genres a'):
        g = " ".join(a.get_text(" ", strip=True).split())
        if g and g not in todos:
            todos.append(g)
    for dt in soup.select("dl.movie-info dt"):
        if "género" in dt.get_text(strip=True).lower():
            dd = dt.find_next_sibling("dd")
            if dd:
                for a in dd.find_all("a"):
                    g = " ".join(a.get_text(" ", strip=True).split())
                    if g and g not in todos:
                        todos.append(g)
            break
    ignorar_mostrar = {"serie de tv", "miniserie", "tv series"}
    visibles = [g for g in todos if g.lower() not in ignorar_mostrar][:2]
    return " · ".join(visibles), [g.lower() for g in todos]

def obtener_detalles_ficha(url_ficha, titulo_listado, ahora_espana, pista_nueva_temp=False):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            print(f"  [DESCARTADO] {titulo_listado} -> HTTP {r.status_code} al abrir ficha")
            return None
        soup = BeautifulSoup(r.text, "html.parser")
        span_nom = soup.select_one('#main-title span[itemprop="name"]')
        h1_tit = soup.select_one("#main-title")
        titulo_raw = " ".join(span_nom.get_text(" ", strip=True).split()) if span_nom else (re.sub(r"\s*\((19\vert{}20)\d{2}\)\s*$", "", " ".join(h1_tit.get_text(" ", strip=True).split())).strip() if h1_tit else "")
        h1_full = " ".join(h1_tit.get_text(" ", strip=True).split()) if h1_tit else titulo_raw

        if re.search(r"\(tv\)", h1_full, re.I):
            print(f"  [DESCARTADO] {titulo_listado} -> Especial/Monólogo marcado como (TV)")
            return None

        info_el = soup.select_one("dl.movie-info")
        info_txt = info_el.get_text(" ", strip=True).lower() if info_el else ""
        generos_str, generos_lista = analizar_generos(soup)

        es_miniserie = bool(re.search(r"\(miniserie\)", h1_full, re.I) or "miniserie" in info_txt or "miniserie" in generos_lista)
        es_serie = es_miniserie or bool(re.search(r"\((serie de tv\vert{}tv series)\)", h1_full, re.I) or re.search(r"\b(serie de tv)\b", info_txt))
        titulo_real = re.sub(r"\s*\((serie de tv\vert{}miniserie\vert{}tv series\vert{}tv)\)\s*", "", titulo_raw, flags=re.I).strip()

        if any(b in g for g in generos_lista for b in BLOQUEADOS_GENERO) or any(b in info_txt for b in BLOQUEADOS_GENERO):
            print(f"  [DESCARTADO] {titulo_real or titulo_listado} -> Género/formato bloqueado ({generos_str or 'info'})")
            return None

        pais = extraer_pais(soup)
        if any(b in pais for b in PAISES_BLOQUEADOS) or not any(p in pais for p in PAISES_PERMITIDOS):
            print(f"  [DESCARTADO] {titulo_real or titulo_listado} -> País no permitido ({pais or 'sin país'})")
            return None

        dd_anio = soup.select_one('dd[itemprop="datePublished"]')
        texto_anio = dd_anio.get_text(" ", strip=True) if dd_anio else h1_full
        anios_encontrados = [int(x) for x in re.findall(r"\b(?:19|20)\d{2}\b", texto_anio)]
        anio = str(anios_encontrados[0]) if anios_encontrados else ""
        anio_min = min(anios_encontrados) if anios_encontrados else ahora_espana.year
        anio_max = max(anios_encontrados) if anios_encontrados else ahora_espana.year

        if not es_serie and anio_max < (ahora_espana.year - 1):
            print(f"  [DESCARTADO] {titulo_real or titulo_listado} -> Película antigua ({anio_max})")
            return None

        if es_miniserie:
            tipo_texto = "Miniserie"
        elif es_serie:
            es_nueva_temp = pista_nueva_temp or (anio_min < (ahora_espana.year - 1)) or len(anios_encontrados) > 1
            tipo_texto = "Serie (Nueva temporada)" if es_nueva_temp else "Serie"
        else:
            tipo_texto = "Película"

        nota_el = soup.select_one('#movie-rat-avg, span[itemprop="ratingValue"]')
        t_nota = nota_el.get_text(strip=True) if nota_el else ""
        nota = t_nota.replace(".", ",") if re.match(r"^\d+([.,]\d+)?$", t_nota) else ""
        votos_el = soup.select_one('#movie-count-rat span[itemprop="ratingCount"], #movie-count-rat')
        votos = int(re.sub(r"\D", "", votos_el.get_text())) if (votos_el and re.sub(r"\D", "", votos_el.get_text())) else 0

        caratula = buscar_poster_espana(url_ficha)
        if not es_caratula_valida(caratula):
            link_p = soup.select_one("#movie-main-image-container a.lightbox")
            if link_p and es_caratula_valida(link_p.get("href", "").strip()):
                caratula = link_p["href"].strip()
        if not es_caratula_valida(caratula):
            img_tag = soup.select_one("#movie-main-image-container img")
            if img_tag:
                src = (img_tag.get("src") or img_tag.get("data-src") or "").strip()
                if es_caratula_valida(src):
                    caratula = re.sub(r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src)
        if not es_caratula_valida(caratula):
            print(f"  [DESCARTADO] {titulo_real or titulo_listado} -> Sin carátula válida")
            return None

        return {
            "titulo_real": titulo_real,
            "caratula": caratula,
            "anio": anio,
            "anio_max": anio_max,
            "nota": nota,
            "votos": votos,
            "pais": pais,
            "es_serie": es_serie,
            "tipo": tipo_texto,
            "generos": generos_str
        }
    except Exception as e:
        print(f"  [DESCARTADO] {titulo_listado} -> Error: {e}")
        return None

def nota_a_float(nota_str):
    if not nota_str:
        return None
    try:
        return float(nota_str.replace(",", "."))
    except ValueError:
        return None

def extraer_estrenos_plataforma(nombre_plat, url_plataforma, ahora_espana, historial_ids, vistos_globales):
    print(f"\n=== Analizando {nombre_plat} ({url_plataforma}) ===")
    try:
        r = requests.get(url_plataforma, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"  [ERROR] HTTP {r.status_code} en página de plataforma")
            return []
        soup = BeautifulSoup(r.text, "html.parser")

        candidatos = []
        for a in soup.select('a[href*="/es/film"]'):
            titulo = " ".join(a.get_text(" ", strip=True).split())
            if not titulo or len(titulo) < 2:
                continue
            href = a.get("href", "").strip()
            if not href.startswith("http"):
                href = "https://www.filmaffinity.com" + href

            film_id = extraer_film_id(href)
            if film_id in historial_ids:
                continue
            if film_id in vistos_globales:
                continue
            vistos_globales.add(film_id)

            cont = a.find_parent(["div", "li", "article"])
            txt_cont = cont.get_text(" ", strip=True).lower() if cont else ""
            pista_temp = bool(re.search(r"\b(temporada|temp\.|t\d+|nuevos episodios|parte \d+)\b", txt_cont))

            candidatos.append({
                "film_id": film_id,
                "titulo": re.sub(r"\s*\((19\vert{}20)\d{2}\)\s*$", "", titulo).strip(),
                "url": href,
                "pista_temp": pista_temp
            })
            if len(candidatos) >= 20:
                break

        print(f"  Candidatos nuevos encontrados: {len(candidatos)}")
        validos = []
        for idx, cand in enumerate(candidatos):
            det = obtener_detalles_ficha(cand["url"], cand["titulo"], ahora_espana, cand["pista_temp"])
            if not det:
                continue

            val_nota = nota_a_float(det["nota"])
            es_top = any(p in det["pais"] for p in PAISES_TOP)
            es_nuevo = det["anio_max"] >= ahora_espana.year

                        if val_nota is not None and val_nota < NOTA_MINIMA and det["votos"] >= 20:
                print(f"  [DESCARTADO] {det['titulo_real']} -> Nota baja ({det['nota']} con {det['votos']} votos)")
                continue

            bonus_votos = min(det["votos"], 10000) * 2
            penalizacion_desconocida = -3000 if det["votos"] < 50 else 0
            score = bonus_votos + penalizacion_desconocida + (2000 if es_nuevo else 0) + (1500 if es_top else 0) + int((val_nota or 5.5) * 300) - (idx * 80)

            nombre = re.sub(r"\s*\((serie de tv\vert{}miniserie\vert{}tv series\vert{}tv)\)\s*", "", (det["titulo_real"] or cand["titulo"]), flags=re.I).strip()
            tit_anio = f"{nombre} ({det['anio']})" if det["anio"] else nombre
            print(f"  [OK] {tit_anio} | {det['tipo']} | Nota: {det['nota'] or 'Sin votos'} | Score: {score}")
            validos.append({
                "film_id": cand["film_id"],
                "plataforma": nombre_plat,
                "titulo": tit_anio,
                "url": cand["url"],
                "caratula": det["caratula"],
                "nota": det["nota"],
                "tipo": det["tipo"],
                "es_serie": det["es_serie"],
                "generos": det["generos"],
                "score": score
            })
            time.sleep(0.3)

        return validos
    except Exception as e:
        print(f"  [ERROR] Excepción en {nombre_plat}: {e}")
        return []

def enviar_tarjeta_telegram(item):
    if not item.get("caratula"):
        return False
    nota_texto = item.get("nota") if item.get("nota") else "Sin votos aún"
    lineas = [
        f"📺 <b>{item['plataforma']}</b>",
        f"🎬 <b>{item['titulo']}</b>",
        f"🎞️ <b>Tipo:</b> {item.get('tipo', 'Película')}"
    ]
    if item.get("generos"):
        lineas.append(f"🎭 <b>Género:</b> {item['generos']}")
    lineas.append(f"⭐ <b>Calificación:</b> {nota_texto}")
    lineas.append(f"🔗 <a href='{item['url']}'>Ver ficha en FilmAffinity</a>")
    caption = "\n".join(lineas)
    try:
        r_img = requests.get(item["caratula"], headers=HEADERS, timeout=15)
        if r_img.status_code != 200 or len(r_img.content) <= 1000:
            print(f"  [ERROR ENVÍO] {item['titulo']} -> Imagen inválida (HTTP {r_img.status_code}, {len(r_img.content)} bytes)")
            return False
        r = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
            data={"chat_id": CHAT_ID, "message_thread_id": int(ID_TEMA), "caption": caption[:1020], "parse_mode": "HTML"},
            files={"photo": ("poster.jpg", r_img.content, "image/jpeg")},
            timeout=20
        )
        if r.status_code == 200 and r.json().get("ok"):
            apuntar_id_mensaje(r.json()["result"]["message_id"])
            return True
        else:
            print(f"  [ERROR TELEGRAM] {item['titulo']} -> {r.text}")
    except Exception as e:
        print(f"  [ERROR ENVÍO] {item['titulo']} -> {e}")
    return False

if __name__ == "__main__":
    ahora_espana = datetime.now(ZoneInfo("Europe/Madrid"))
    semana_control = ahora_espana.strftime("%Y-W%W")
    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            if f.read().strip() == semana_control:
                print(f"Semana {semana_control} ya publicada. Salida.")
                sys.exit(0)

    historial_lista = cargar_json_lista(ARCHIVO_HISTORIAL)
    historial_ids = set(historial_lista)
    vistos_globales = set()

    todos_los_validos = []
    for nombre_plat, url_plat in descubrir_urls_plataformas():
        items = extraer_estrenos_plataforma(nombre_plat, url_plat, ahora_espana, historial_ids, vistos_globales)
        todos_los_validos.extend(items)

    peliculas = sorted([x for x in todos_los_validos if not x["es_serie"]], key=lambda x: x["score"], reverse=True)[:TOPE_PELIS]
    series = sorted([x for x in todos_los_validos if x["es_serie"]], key=lambda x: x["score"], reverse=True)[:TOPE_SERIES]

    orden_plataformas = {p["nombre"]: i for i, p in enumerate(PLATAFORMAS_CONFIG)}
    seleccion_final = sorted(peliculas + series, key=lambda x: (orden_plataformas.get(x["plataforma"], 99), -x["score"]))

    if not seleccion_final:
        print("No se encontraron estrenos nuevos válidos en ninguna plataforma.")
        sys.exit(0)

    limpiar_estrenos_anteriores()

    cabecera = f"🍿 <b>ESTRENOS DESTACADOS DE LA SEMANA</b> 🎬\n━━━━━━━━━━━━━━━━━━━━\n📆 {ahora_espana.strftime('%d/%m/%Y')}"
    r_cab = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "message_thread_id": int(ID_TEMA), "text": cabecera, "parse_mode": "HTML"},
        timeout=10
    )
    if r_cab.status_code == 200 and r_cab.json().get("ok"):
        apuntar_id_mensaje(r_cab.json()["result"]["message_id"])

    pelis_enviadas, series_enviadas = 0, 0
    plataformas_activas = set()

    for item in seleccion_final:
        if enviar_tarjeta_telegram(item):
            if item["es_serie"]:
                series_enviadas += 1
            else:
                pelis_enviadas += 1
            plataformas_activas.add(item["plataforma"])
            if item["film_id"] not in historial_ids:
                historial_ids.add(item["film_id"])
                historial_lista.append(item["film_id"])
        time.sleep(1.2)

    total_publicados = pelis_enviadas + series_enviadas
    if total_publicados > 0:
        guardar_json_lista(ARCHIVO_HISTORIAL, historial_lista)
        cierre = f"📌 <b>Resumen semanal:</b> {pelis_enviadas} películas y {series_enviadas} series en {len(plataformas_activas)} plataformas."
        r_fin = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "message_thread_id": int(ID_TEMA), "text": cierre, "parse_mode": "HTML"},
            timeout=10
        )
        if r_fin.status_code == 200 and r_fin.json().get("ok"):
            apuntar_id_mensaje(r_fin.json()["result"]["message_id"])

        with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
            f.write(semana_control)
        print(f"¡Estrenos publicados con éxito! ({pelis_enviadas} pelis, {series_enviadas} series)")
