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
NOTA_MINIMA = 5.0

PLATAFORMAS = [
    ("#Netflix", "https://www.filmaffinity.com/es/rdcat.php?id=new_netflix_es"),
    ("#PrimeVideo", "https://www.filmaffinity.com/es/rdcat.php?id=new_amazon_es"),
    ("#Max", "https://www.filmaffinity.com/es/rdcat.php?id=new_max_es"),
    ("#DisneyPlus", "https://www.filmaffinity.com/es/rdcat.php?id=new_disney_plus_es"),
    ("#MovistarPlus", "https://www.filmaffinity.com/es/rdcat.php?id=new_movistar_plus_es"),
    ("#AppleTVPlus", "https://www.filmaffinity.com/es/rdcat.php?id=new_apple_tv_plus_es"),
    ("#SkyShowtime", "https://www.filmaffinity.com/es/rdcat.php?id=new_skyshowtime_es"),
    ("#Filmin", "https://www.filmaffinity.com/es/rdcat.php?id=new_filmin_es")
]

MESES_ES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0", "Accept-Language": "es-ES,es;q=0.9", "Referer": "https://www.filmaffinity.com/es/"}
BLOQUEADOS_GENERO = {"documental", "docuserie", "telefilm", "mediometraje", "cortometraje", "especial de tv", "reality", "concurso", "concierto", "videoclip", "animación infantil", "stand-up", "showtv", "monólogo"}
PAISES_PERMITIDOS = {"estados unidos", "españa", "reino unido", "francia", "alemania", "italia", "canadá", "australia", "irlanda", "méxico", "argentina", "suecia", "noruega", "dinamarca", "bélgica", "países bajos", "nueva zelanda"}
PAISES_BLOQUEADOS = {"india", "corea", "turquía", "china", "japón", "tailandia", "indonesia", "filipinas", "vietnam", "malasia", "taiwán", "pakistán", "nigeria"}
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

def evaluar_fecha_seccion(texto, ahora_espana):
    t = texto.lower().strip()
    if not t or len(t) > 90: return None
    if re.search(r"\b(hoy|ayer)\b", t): return True
    m = re.search(r"\b(\d{1,2})\s+(?:de\s+)?(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)[a-z]*\.?\b", t)
    if not m: return None
    dia, mes = int(m.group(1)), MESES_ES[m.group(2)]
    anio = ahora_espana.year - (1 if mes == 12 and ahora_espana.month == 1 else 0)
    try:
        f_est = datetime(anio, mes, dia, tzinfo=ZoneInfo("Europe/Madrid"))
        dias = (ahora_espana.date() - f_est.date()).days
        return 0 <= dias <= 7
    except ValueError: return None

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
                alts = " ".join(img.get("alt", "") for img in dd.find_all("img"))
                return (dd.get_text(" ", strip=True) + " " + alts).strip().lower()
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

def obtener_detalles_ficha(url_ficha, ahora_espana):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=12)
        if r.status_code != 200: return None
        soup = BeautifulSoup(r.text, "html.parser")
        span_nom = soup.select_one('#main-title span[itemprop="name"]')
        h1_tit = soup.select_one("#main-title")
        titulo_raw = " ".join(span_nom.get_text(" ", strip=True).split()) if span_nom else (re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", " ".join(h1_tit.get_text(" ", strip=True).split())).strip() if h1_tit else "")
        h1_full = " ".join(h1_tit.get_text(" ", strip=True).split()) if h1_tit else titulo_raw

        # Descartar especiales de TV y monólogos marcados como (TV)
        if re.search(r"\(tv\)", h1_full, re.I):
            return None

        info_el = soup.select_one("dl.movie-info")
        info_txt = info_el.get_text(" ", strip=True).lower() if info_el else ""
        es_serie = bool(re.search(r"\((serie de tv|miniserie|tv series)\)", h1_full, re.I) or re.search(r"\b(serie de tv|miniserie)\b", info_txt))
        titulo_real = re.sub(r"\s*\((serie de tv|miniserie|tv series|tv)\)\s*", "", titulo_raw, flags=re.I).strip()

        generos_str, generos_lista = analizar_generos(soup)
        if any(b in g for g in generos_lista for b in BLOQUEADOS_GENERO) or any(b in info_txt for b in BLOQUEADOS_GENERO):
            return None

        pais = extraer_pais(soup)
        if any(b in pais for b in PAISES_BLOQUEADOS) or not any(p in pais for p in PAISES_PERMITIDOS):
            return None

        dd_anio = soup.select_one('dd[itemprop="datePublished"]')
        texto_anio = dd_anio.get_text(" ", strip=True) if dd_anio else h1_full
        anios_encontrados = [int(x) for x in re.findall(r"\b(?:19|20)\d{2}\b", texto_anio)]
        anio = str(anios_encontrados[0]) if anios_encontrados else ""
        anio_max = max(anios_encontrados) if anios_encontrados else ahora_espana.year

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

        return {"titulo_real": titulo_real, "caratula": caratula, "anio": anio, "anio_max": anio_max, "nota": nota, "votos": votos, "pais": pais, "es_serie": es_serie, "tipo": ("Serie" if es_serie else "Película"), "generos": generos_str}
    except Exception: return None

def nota_a_float(nota_str):
    if not nota_str: return None
    try: return float(nota_str.replace(",", "."))
    except ValueError: return None

def extraer_estrenos_plataforma(url_plataforma, ahora_espana):
    try:
        r = requests.get(url_plataforma, headers=HEADERS, timeout=15)
        if r.status_code != 200: return []
        soup = BeautifulSoup(r.text, "html.parser")

        candidatos, vistos = [], set()
        en_semana_actual = None
        for el in soup.find_all(["h2", "h3", "h4", "div", "span", "a"]):
            if el.name == "a" and "/es/film" in el.get("href", ""):
                titulo = " ".join(el.get_text(" ", strip=True).split())
                if not titulo or len(titulo) < 2: continue
                href = el.get("href", "").strip()
                if not href.startswith("http"): href = "https://www.filmaffinity.com" + href
                if href in vistos: continue
                vistos.add(href)

                if en_semana_actual is False:
                    break
                if en_semana_actual is True or (en_semana_actual is None and len(candidatos) < 12):
                    candidatos.append({"titulo": re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", titulo).strip(), "url": href})
                if len(candidatos) >= 25: break
            elif not el.find("a"):
                res_fecha = evaluar_fecha_seccion(el.get_text(" ", strip=True), ahora_espana)
                if res_fecha is not None:
                    en_semana_actual = res_fecha

        validos = []
        for idx, cand in enumerate(candidatos):
            det = obtener_detalles_ficha(cand["url"], ahora_espana)
            if not det: continue

            val_nota = nota_a_float(det["nota"])
            if val_nota is not None and val_nota < NOTA_MINIMA and det["votos"] >= 50:
                continue

            es_top = any(p in det["pais"] for p in PAISES_TOP)
            es_nuevo = det["anio_max"] >= ahora_espana.year
            score = (3000 if es_nuevo else 0) + (1500 if es_top else 0) + min(det["votos"], 4000) + int((val_nota or 6.5) * 60) - (idx * 20)

            nombre = re.sub(r"\s*\((serie de tv|miniserie|tv series|tv)\)\s*", "", (det["titulo_real"] or cand["titulo"]), flags=re.I).strip()
            tit_anio = f"{nombre} ({det['anio']})" if det["anio"] else nombre
            validos.append({"titulo": tit_anio, "url": cand["url"], "caratula": det["caratula"], "nota": det["nota"], "tipo": det["tipo"], "generos": det["generos"], "score": score})
            time.sleep(0.3)

        validos.sort(key=lambda x: x["score"], reverse=True)
        return validos[:TOPE_MAX_SEMANA]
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
    for nombre_plat, url_plat in PLATAFORMAS:
        items = extraer_estrenos_plataforma(url_plat, ahora_espana)
        if items: resultados_totales.append((nombre_plat, items))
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
        
