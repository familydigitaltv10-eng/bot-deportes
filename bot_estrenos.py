import os, re, sys, json, time, requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ID_TEMA = 2693

ARCHIVO_CONTROL = "ultimo_envio_estrenos.txt"
ARCHIVO_IDS = "mensajes_estrenos.json"
TOPE_MAX_SEMANA = 5
NOTA_MINIMA = 5.2

URLS_EDITORIALES_FA = [
    "https://www.filmaffinity.com/es/cat_new_platforms.html",
    "https://www.filmaffinity.com/es/streaming.php",
    "https://www.filmaffinity.com/es/cat_new_netflix.html",
    "https://www.filmaffinity.com/es/cat_new_amazon.html",
    "https://www.filmaffinity.com/es/cat_new_max.html",
    "https://www.filmaffinity.com/es/cat_new_disney_plus.html",
    "https://www.filmaffinity.com/es/cat_new_movistar_plus.html",
    "https://www.filmaffinity.com/es/cat_new_apple_tv_plus.html",
    "https://www.filmaffinity.com/es/cat_new_skyshowtime.html",
    "https://www.filmaffinity.com/es/cat_new_filmin.html"
]

MAPA_PLATAFORMAS = [
    ("#Netflix", ["netflix"]),
    ("#PrimeVideo", ["prime video", "amazon"]),
    ("#Max", ["max", "hbo"]),
    ("#DisneyPlus", ["disney+", "disney plus", "disney"]),
    ("#MovistarPlus", ["movistar plus+", "movistar+", "movistar"]),
    ("#AppleTVPlus", ["apple tv+", "apple tv"]),
    ("#SkyShowtime", ["skyshowtime"]),
    ("#Filmin", ["filmin"])
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0",
    "Accept-Language": "es-ES,es;q=0.9",
    "Referer": "https://www.filmaffinity.com/es/"
}

BLOQUEADOS_GENERO = {"documental", "docuserie", "telefilm", "mediometraje", "cortometraje", "especial de tv", "reality", "concurso", "concierto", "videoclip"}
PAISES_PERMITIDOS = {"estados unidos", "españa", "reino unido", "francia", "alemania", "italia", "canadá", "australia", "irlanda", "méxico", "argentina", "suecia", "noruega", "dinamarca", "bélgica", "países bajos", "nueva zelanda", "corea del sur", "japón"}
PAISES_TOP = {"estados unidos", "españa", "reino unido"}

def cargar_ids_anteriores():
    if os.path.exists(ARCHIVO_IDS):
        try:
            with open(ARCHIVO_IDS, "r", encoding="utf-8") as f: return json.load(f)
        except Exception: return []
    return []

def guardar_ids_anteriores(lista_ids):
    with open(ARCHIVO_IDS, "w", encoding="utf-8") as f: json.dump(lista_ids, f)

def apuntar_id_mensaje(nuevo_id):
    ids = cargar_ids_anteriores()
    if nuevo_id not in ids:
        ids.append(nuevo_id)
        guardar_ids_anteriores(ids)

def limpiar_estrenos_anteriores():
    ids_a_borrar = cargar_ids_anteriores()
    if not ids_a_borrar: return
    url_del = f"https://api.telegram.org/bot{TOKEN}/deleteMessages"
    for i in range(0, len(ids_a_borrar), 100):
        try: requests.post(url_del, json={"chat_id": CHAT_ID, "message_ids": ids_a_borrar[i:i + 100]}, timeout=10)
        except Exception: pass
    guardar_ids_anteriores([])

def es_caratula_valida(url_img):
    return bool(url_img and url_img.startswith("http") and "noimg" not in url_img.lower())

def buscar_poster_espana(url_ficha):
    m_id = re.search(r"film(\d+)\.html", url_ficha)
    if not m_id: return None
    try:
        r = requests.get(f"https://www.filmaffinity.com/es/movieimage.php?idfilm={m_id.group(1)}", headers=HEADERS, timeout=12)
        if r.status_code != 200: return None
        soup = BeautifulSoup(r.text, "html.parser")
        for bloque in soup.select(".movie-img-wrapper, .poster-item, figure, div"):
            txt, img = bloque.get_text(" ", strip=True).lower(), bloque.find("img")
            if not img: continue
            alt = (img.get("alt", "") + " " + img.get("title", "")).lower()
            if ("españa" in txt or "españa" in alt) and len(txt) < 120:
                link_hd = bloque.find("a", href=re.compile(r"pics\.filmaffinity\.com"))
                if link_hd and es_caratula_valida(link_hd.get("href", "").strip()): return link_hd["href"].strip()
                src = (img.get("src") or img.get("data-src") or "").strip()
                if "pics.filmaffinity.com" in src and es_caratula_valida(src):
                    return re.sub(r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src)
    except Exception: pass
    return None

def detectar_plataforma_en_texto(texto_lower):
    for tag, claves in MAPA_PLATAFORMAS:
        if any(c in texto_lower for c in claves):
            return tag
    return None

def extraer_plataforma_ficha(soup, plat_origen):
    for sel in [".stream-items", ".providers-container", "#stream-list", ".movie-platforms", "dl.movie-info"]:
        bloque = soup.select_one(sel)
        if bloque:
            imgs_alt = " ".join((img.get("alt", "") + " " + img.get("title", "")) for img in bloque.find_all("img")).lower()
            txt = (bloque.get_text(" ", strip=True) + " " + imgs_alt).lower()
            plat = detectar_plataforma_en_texto(txt)
            if plat: return plat
    return plat_origen

def extraer_pais(soup):
    for dt in soup.select("dl.movie-info dt"):
        if "país" in dt.get_text(strip=True).lower():
            dd = dt.find_next_sibling("dd")
            if dd:
                img = dd.find("img")
                if img and img.get("alt"): return img["alt"].strip().lower()
                return dd.get_text(" ", strip=True).strip().lower()
    return ""

def analizar_generos(soup):
    todos = []
    for a in soup.select('span[itemprop="genre"] a, dd.card-genres a'):
        g = " ".join(a.get_text(" ", strip=True).split())
        if g and g not in todos: todos.append(g)
    for dt in soup.select("dl.movie-info dt"):
        if "género" in dt.get_text(strip=True).lower():
            dd = dt.find_next_sibling("dd")
            if dd:
                for a in dd.find_all("a"):
                    g = " ".join(a.get_text(" ", strip=True).split())
                    if g and g not in todos: todos.append(g)
            break
    ignorar_mostrar = {"serie de tv", "miniserie", "tv series"}
    visibles = [g for g in todos if g.lower() not in ignorar_mostrar][:2]
    return " · ".join(visibles), [g.lower() for g in todos]

def obtener_detalles_ficha(url_ficha, ahora_espana, plat_origen, es_portada_editorial):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=12)
        if r.status_code != 200: return None
        soup = BeautifulSoup(r.text, "html.parser")
        span_nom = soup.select_one('#main-title span[itemprop="name"]')
        h1_tit = soup.select_one("#main-title")
        titulo_raw = " ".join(span_nom.get_text(" ", strip=True).split()) if span_nom else (re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", " ".join(h1_tit.get_text(" ", strip=True).split())).strip() if h1_tit else "")
        info_el = soup.select_one("dl.movie-info")
        info_txt = info_el.get_text(" ", strip=True).lower() if info_el else ""
        es_serie = bool(re.search(r"\((serie de tv|miniserie|tv series)\)", titulo_raw, re.I) or re.search(r"\b(serie de tv|miniserie)\b", info_txt))
        titulo_real = re.sub(r"\s*\((serie de tv|miniserie|tv series)\)\s*", "", titulo_raw, flags=re.I).strip()

        generos_str, generos_lista = analizar_generos(soup)
        if any(b in g for g in generos_lista for b in BLOQUEADOS_GENERO) or any(b in info_txt for b in BLOQUEADOS_GENERO):
            return None

        pais = extraer_pais(soup)
        if not any(p in pais for p in PAISES_PERMITIDOS):
            return None

        plataforma = extraer_plataforma_ficha(soup, plat_origen)
        if not plataforma:
            return None

        dd_anio = soup.select_one('dd[itemprop="datePublished"]')
        texto_anio = dd_anio.get_text(" ", strip=True) if dd_anio else (h1_tit.get_text(" ", strip=True) if h1_tit else "")
        anios_encontrados = [int(x) for x in re.findall(r"\b(?:19|20)\d{2}\b", texto_anio)]
        anio = str(anios_encontrados[0]) if anios_encontrados else ""
        anio_max = max(anios_encontrados) if anios_encontrados else ahora_espana.year

        # Películas: solo estrenos recientes (2025/2026). Series: nuevas y temporadas en curso.
        if not es_serie and anio_max < (ahora_espana.year - 1):
            return None

        nota_el = soup.select_one('#movie-rat-avg, span[itemprop="ratingValue"]')
        t_nota = nota_el.get_text(strip=True) if nota_el else ""
        nota = t_nota.replace(".", ",") if re.match(r"^\d+([.,]\d+)?$", t_nota) else ""
        votos_el = soup.select_one('#movie-count-rat span[itemprop="ratingCount"], #movie-count-rat')
        votos = int(re.sub(r"\D", "", votos_el.get_text())) if (votos_el and re.sub(r"\D", "", votos_el.get_text())) else 0

        caratula = buscar_poster_espana(url_ficha)
        if not es_caratula_valida(caratula):
            link_p = soup.select_one("#movie-main-image-container a.lightbox")
            if link_p and es_caratula_valida(link_p.get("href", "").strip()): caratula = link_p["href"].strip()
        if not es_caratula_valida(caratula):
            img_tag = soup.select_one("#movie-main-image-container img")
            if img_tag:
                src = (img_tag.get("src") or img_tag.get("data-src") or "").strip()
                if es_caratula_valida(src): caratula = re.sub(r"-(msmall|mmed|mtiny|normal)\.jpg", "-large.jpg", src)
        if not es_caratula_valida(caratula): return None

        return {
            "titulo_real": titulo_real, "caratula": caratula, "anio": anio, "anio_max": anio_max,
            "nota": nota, "votos": votos, "pais": pais, "es_serie": es_serie,
            "tipo": ("Serie" if es_serie else "Película"), "generos": generos_str,
            "plataforma": plataforma, "editorial": es_portada_editorial
        }
    except Exception: return None

def nota_a_float(nota_str):
    if not nota_str: return None
    try: return float(nota_str.replace(",", "."))
    except ValueError: return None

def recolectar_estrenos(ahora_espana):
    candidatos = {}
    for idx_url, url_fuente in enumerate(URLS_EDITORIALES_FA):
        es_editorial = idx_url <= 1
        plat_url = detectar_plataforma_en_texto(url_fuente.lower())
        try:
            r = requests.get(url_fuente, headers=HEADERS, timeout=15)
            if r.status_code != 200: continue
            soup = BeautifulSoup(r.text, "html.parser")
            enlaces = soup.select('a[href*="/es/film"]')
            limite_scan = 45 if es_editorial else 12
            vistos_pag = set()
            for a in enlaces:
                titulo = " ".join(a.get_text(" ", strip=True).split())
                if not titulo or len(titulo) < 2: continue
                href = a.get("href", "").strip()
                if not href.startswith("http"): href = "https://www.filmaffinity.com" + href
                if href in vistos_pag: continue
                vistos_pag.add(href)
                if len(vistos_pag) > limite_scan: break

                cont = a.find_parent(["div", "li", "article"])
                plat_card = detectar_plataforma_en_texto(cont.get_text(" ", strip=True).lower()) if cont else None
                plat_detectada = plat_card or plat_url

                if href not in candidatos:
                    candidatos[href] = {
                        "titulo": re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", titulo).strip(),
                        "url": href,
                        "plat": plat_detectada,
                        "editorial": es_editorial,
                        "orden": len(candidatos)
                    }
                else:
                    if es_editorial: candidatos[href]["editorial"] = True
                    if not candidatos[href]["plat"] and plat_detectada: candidatos[href]["plat"] = plat_detectada
        except Exception: continue

    agrupados = {tag: [] for tag, _ in MAPA_PLATAFORMAS}
    for cand in candidatos.values():
        det = obtener_detalles_ficha(cand["url"], ahora_espana, cand["plat"], cand["editorial"])
        if not det: continue

        val_nota = nota_a_float(det["nota"])
        es_top_pais = any(p in det["pais"] for p in PAISES_TOP)
        es_corea_japon = ("corea" in det["pais"] or "japón" in det["pais"])

        # Corea/Japón solo entran si son fenómenos con nota >= 6.8 y >= 250 votos
        if es_corea_japon and (val_nota is None or val_nota < 6.8 or det["votos"] < 250):
            continue

        if val_nota is not None and val_nota < NOTA_MINIMA:
            continue

        # Si no viene de la portada editorial principal de FilmAffinity, exigir relevancia real
        if not det["editorial"]:
            if val_nota is not None and det["votos"] < 40:
                continue
            if val_nota is None and not (es_top_pais and det["anio_max"] >= ahora_espana.year):
                continue

        nombre_pelicula = re.sub(r"\s*\((serie de tv|miniserie|tv series)\)\s*", "", (det["titulo_real"] or cand["titulo"]), flags=re.I).strip()
        tit_anio = f"{nombre_pelicula} ({det['anio']})" if det["anio"] else nombre_pelicula

        score = (5000 if det["editorial"] else 0) + (1500 if es_top_pais else 0) + min(det["votos"], 4000) + int((val_nota or 6.8) * 60) - (cand["orden"] * 5)
        agrupados[det["plataforma"]].append({
            "titulo": tit_anio, "url": cand["url"], "caratula": det["caratula"],
            "nota": det["nota"], "tipo": det["tipo"], "generos": det["generos"], "score": score
        })
        time.sleep(0.25)

    resultados = []
    for tag, _ in MAPA_PLATAFORMAS:
        lista = agrupados.get(tag, [])
        if lista:
            lista.sort(key=lambda x: x["score"], reverse=True)
            resultados.append((tag, lista[:TOPE_MAX_SEMANA]))
    return resultados

def enviar_tarjeta_telegram(plataforma, item):
    if not item.get("caratula"): return False
    nota_texto = item.get("nota") if item.get("nota") else "Sin votos aún"
    lineas = [
        f"📺 <b>{plataforma}</b>",
        f"🎬 <b>{item['titulo']}</b>",
        f"🎞️ <b>Tipo:</b> {item.get('tipo', 'Película')}"
    ]
    if item.get("generos"): lineas.append(f"🎭 <b>Género:</b> {item['generos']}")
    lineas.append(f"⭐ <b>Calificación:</b> {nota_texto}")
    lineas.append(f"🔗 <a href='{item['url']}'>Ver ficha en FilmAffinity</a>")
    caption = "\n".join(lineas)
    try:
        r_img = requests.get(item["caratula"], headers=HEADERS, timeout=15)
        if r_img.status_code != 200 or len(r_img.content) <= 1000: return False
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", data={"chat_id": CHAT_ID, "message_thread_id": int(ID_TEMA), "caption": caption[:1020], "parse_mode": "HTML"}, files={"photo": ("poster.jpg", r_img.content, "image/jpeg")}, timeout=20)
        if r.status_code == 200 and r.json().get("ok"):
            apuntar_id_mensaje(r.json()["result"]["message_id"])
            return True
    except Exception: pass
    return False

if __name__ == "__main__":
    ahora_espana = datetime.now(ZoneInfo("Europe/Madrid"))
    semana_control = ahora_espana.strftime("%Y-W%W")
    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            if f.read().strip() == semana_control: sys.exit(0)

    resultados_totales = recolectar_estrenos(ahora_espana)
    if not resultados_totales: sys.exit(0)

    limpiar_estrenos_anteriores()
    cabecera = f"🍿 <b>ESTRENOS DESTACADOS DE LA SEMANA</b> 🎬\n━━━━━━━━━━━━━━━━━━━━\n📆 {ahora_espana.strftime('%d/%m/%Y')}"
    r_cab = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "message_thread_id": int(ID_TEMA), "text": cabecera, "parse_mode": "HTML"}, timeout=10)
    if r_cab.status_code == 200 and r_cab.json().get("ok"): apuntar_id_mensaje(r_cab.json()["result"]["message_id"])

    total_publicados, apps_activas = 0, 0
    for nombre_app, items in resultados_totales:
        enviados_app = 0
        for item in items:
            if enviar_tarjeta_telegram(nombre_app, item):
                total_publicados += 1
                enviados_app += 1
            time.sleep(1.2)
        if enviados_app > 0: apps_activas += 1

    if total_publicados > 0:
        cierre = f"📌 <b>Resumen semanal:</b> {total_publicados} estrenos destacados en {apps_activas} plataformas."
        r_fin = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "message_thread_id": int(ID_TEMA), "text": cierre, "parse_mode": "HTML"}, timeout=10)
        if r_fin.status_code == 200 and r_fin.json().get("ok"): apuntar_id_mensaje(r_fin.json()["result"]["message_id"])

    with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f: f.write(semana_control)
    print("¡Estrenos publicados con éxito!")
                
