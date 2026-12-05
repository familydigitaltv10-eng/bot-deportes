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
MIN_RESPALDO = 3
NOTA_MINIMA = 5.5
URL_BASE_FA = "https://www.filmaffinity.com/es/cat_new_netflix.html"

PLATAFORMAS_CONFIG = [
    {"nombre": "#Netflix", "claves": ["netflix"], "fallback": "https://www.filmaffinity.com/es/cat_new_netflix.html"},
    {"nombre": "#DisneyPlus", "claves": ["disney"], "fallback": "https://www.filmaffinity.com/es/cat_new_disney_plus.html"},
    {"nombre": "#Max", "claves": ["max", "hbo"], "fallback": "https://www.filmaffinity.com/es/cat_new_max.html"},
    {"nombre": "#PrimeVideo", "claves": ["amazon", "prime"], "fallback": "https://www.filmaffinity.com/es/cat_new_amazon.html"},
    {"nombre": "#MovistarPlus", "claves": ["movistar"], "fallback": "https://www.filmaffinity.com/es/cat_new_movistar_plus.html"},
    {"nombre": "#AppleTVPlus", "claves": ["apple"], "fallback": "https://www.filmaffinity.com/es/cat_new_apple_tv_plus.html"},
    {"nombre": "#SkyShowtime", "claves": ["skyshowtime"], "fallback": "https://www.filmaffinity.com/es/cat_new_skyshowtime.html"},
    {"nombre": "#Filmin", "claves": ["filmin"], "fallback": "https://www.filmaffinity.com/es/cat_new_filmin.html"}
]

MESES_ES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0", "Accept-Language": "es-ES,es;q=0.9", "Referer": "https://www.filmaffinity.com/es/"}
BLOQUEADOS_GENERO = {"documental", "docuserie", "telefilm", "mediometraje", "cortometraje", "especial de tv", "reality", "concurso", "concierto", "videoclip"}
PAISES_FILTRO_ESTRICTO = {"india", "corea del sur", "tailandia", "filipinas", "indonesia", "turquía", "china", "taiwán", "vietnam", "malasia"}
PAISES_MAIN = {"estados unidos", "españa", "reino unido", "francia", "alemania", "italia", "canadá", "australia", "méxico", "argentina", "irlanda", "suecia", "noruega", "dinamarca"}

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

def descubrir_urls_plataformas():
    urls_detectadas = {}
    try:
        r = requests.get(URL_BASE_FA, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href, texto = a["href"].strip(), a.get_text(" ", strip=True).lower()
                if "cat_new_" in href:
                    full_url = href if href.startswith("http") else ("https://www.filmaffinity.com" + href if href.startswith("/") else "https://www.filmaffinity.com/es/" + href)
                    urls_detectadas[texto + " " + full_url.lower()] = full_url
    except Exception: pass
    resultado = []
    for plat in PLATAFORMAS_CONFIG:
        url_final = plat["fallback"]
        for clave in plat["claves"]:
            for clave_menu, url_menu in urls_detectadas.items():
                if clave in clave_menu:
                    url_final = url_menu
                    break
            if url_final != plat["fallback"]: break
        resultado.append({"nombre": plat["nombre"], "url": url_final})
    return resultado

def es_estreno_de_esta_semana(texto_bloque, ahora_espana):
    t = texto_bloque.lower()
    if "hoy" in t or "ayer" in t: return True
    m = re.search(r"\b(\d{1,2})\s+(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\.?\b", t)
    if not m: return False
    dia, mes = int(m.group(1)), MESES_ES[m.group(2)]
    anio = ahora_espana.year - (1 if mes == 12 and ahora_espana.month == 1 else 0)
    try:
        fecha_estreno = datetime(anio, mes, dia, tzinfo=ZoneInfo("Europe/Madrid"))
        return -2 <= (ahora_espana.date() - fecha_estreno.date()).days <= 7
    except ValueError: return False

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

def obtener_detalles_ficha(url_ficha):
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
        dd_anio = soup.select_one('dd[itemprop="datePublished"]')
        m_a = re.search(r"\b(19|20)\d{2}\b", dd_anio.get_text(strip=True)) if dd_anio else (re.search(r"\b(19|20)\d{2}\b", h1_tit.get_text(" ", strip=True)) if h1_tit else None)
        anio = m_a.group(0) if m_a else ""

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

        return {"titulo_real": titulo_real, "caratula": caratula, "anio": anio, "nota": nota, "votos": votos, "pais": pais, "es_serie": es_serie, "tipo": ("Serie" if es_serie else "Película"), "generos": generos_str}
    except Exception: return None

def nota_a_float(nota_str):
    if not nota_str: return None
    try: return float(nota_str.replace(",", "."))
    except ValueError: return None

def extraer_destacados_plataforma(url_plataforma, ahora_espana):
    try:
        r = requests.get(url_plataforma, headers=HEADERS, timeout=15)
        if r.status_code != 200: return []
        soup = BeautifulSoup(r.text, "html.parser")
        candidatos, vistos = [], set()
        for a in soup.select('a[href*="/es/film"]'):
            titulo = " ".join(a.get_text(" ", strip=True).split())
            if not titulo or len(titulo) < 2: continue
            href = a.get("href", "").strip()
            if not href.startswith("http"): href = "https://www.filmaffinity.com" + href
            if href in vistos: continue
            vistos.add(href)
            titulo_limpio = re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", titulo).strip()
            cont = a.find_parent(["div", "li", "article"])
            texto_cont = cont.get_text(" ", strip=True) if cont else ""
            m_c = re.search(r"\b(19|20)\d{2}\b", texto_cont) if texto_cont else None
            candidatos.append({"titulo": titulo_limpio, "url": href, "anio_card": m_c.group(0) if m_c else "", "es_semana": es_estreno_de_esta_semana(texto_cont, ahora_espana)})
            if len(candidatos) >= 35: break

        de_esta_semana = [c for c in candidatos if c["es_semana"]]
        pool = de_esta_semana if de_esta_semana else candidatos[:15]
        limite_objetivo = TOPE_MAX_SEMANA if de_esta_semana else MIN_RESPALDO

        validos = []
        for idx, cand in enumerate(pool):
            det = obtener_detalles_ficha(cand["url"])
            if not det: continue

            anio_fin = det["anio"] or cand["anio_card"]
            anio_num = int(anio_fin) if anio_fin.isdigit() else ahora_espana.year

            # Películas: solo estrenos recientes. Series: nuevas y temporadas en curso.
            if not det["es_serie"] and anio_num < (ahora_espana.year - 1):
                continue

            val_nota = nota_a_float(det["nota"])
            pais = det["pais"]

            # Filtrar relleno asiático (India, Corea, etc.): solo entran si son fenómenos con nota >= 6.8 y >= 300 votos
            if any(p in pais for p in PAISES_FILTRO_ESTRICTO):
                if val_nota is None or val_nota < 6.8 or det["votos"] < 300:
                    continue

            # Descartar Serie B de nota baja o sin relevancia
            if val_nota is not None and val_nota < NOTA_MINIMA:
                continue
            if not det["es_serie"] and not cand["es_semana"] and det["votos"] < 50:
                continue

            es_main = any(p in pais for p in PAISES_MAIN)
            # Puntuación interna para priorizar estrenos comerciales occidentales y títulos con más impacto
            score = (1000 if es_main else 0) + min(det["votos"], 2000) + int((val_nota or 6.5) * 50) - (idx * 10)

            nombre_pelicula = re.sub(r"\s*\((serie de tv|miniserie|tv series)\)\s*", "", (det["titulo_real"] or cand["titulo"]), flags=re.I).strip()
            tit_anio = f"{nombre_pelicula} ({anio_fin})" if anio_fin else nombre_pelicula

            validos.append({"titulo": tit_anio, "url": cand["url"], "caratula": det["caratula"], "nota": det["nota"], "tipo": det["tipo"], "generos": det["generos"], "score": score})
            time.sleep(0.35)

        validos.sort(key=lambda x: x["score"], reverse=True)
        return validos[:limite_objetivo]
    except Exception: return []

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

    resultados_totales = []
    for plat in descubrir_urls_plataformas():
        items = extraer_destacados_plataforma(plat["url"], ahora_espana)
        if items: resultados_totales.append((plat["nombre"], items))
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
        
