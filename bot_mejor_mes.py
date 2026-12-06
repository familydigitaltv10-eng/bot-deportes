import os
import re
import time
import requests
from datetime import datetime
from bs4 import BeautifulSoup

# Configuración de Telegram desde los Secrets de GitHub
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "-1003017550533")
THREAD_ID = 3129

HISTORIAL_FILE = "recomendados_enviados.txt"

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

GENEROS_EXCLUIDOS = {
    "documental", "monólogo", "stand-up", "concierto", "reality",
    "telefilm", "mediometraje", "cortometraje"
}

GENEROS_IGNORAR_ETIQUETA = {
    "serie de tv", "miniserie de tv", "película de tv"
}

PAISES_EXCLUIDOS = {
    "india", "china", "corea del sur", "japón", "tailandia",
    "filipinas", "indonesia", "taiwán", "hong kong"
}

MESES_ES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
]


def cargar_historial():
    if not os.path.exists(HISTORIAL_FILE):
        return set()
    with open(HISTORIAL_FILE, "r", encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def guardar_historial(ids):
    with open(HISTORIAL_FILE, "a", encoding="utf-8") as f:
        for fid in ids:
            f.write(f"{fid}\n")


def limpiar_titulo(h1_tag):
    if not h1_tag:
        return "Sin título", False
    es_serie = False
    for span in h1_tag.find_all("span"):
        txt_span = span.get_text(strip=True).lower()
        if "serie" in txt_span:
            es_serie = True
        span.decompose()
    titulo = h1_tag.get_text(" ", strip=True)
    titulo = re.sub(r"\s+", " ", titulo).strip()
    return titulo, es_serie


def obtener_detalles_ficha(url_ficha):
    try:
        r = requests.get(url_ficha, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        # Título limpio y año
        h1 = soup.find("h1", id="main-title")
        titulo, es_serie = limpiar_titulo(h1)
        anio_tag = soup.find("dd", itemprop="datePublished")
        anio = anio_tag.get_text(strip=True) if anio_tag else ""

        # Nota FilmAffinity
        rating_tag = soup.find("div", id="movie-rat-avg")
        if not rating_tag:
            return None
        nota_txt = rating_tag.get_text(strip=True).replace(",", ".")
        try:
            nota = float(nota_txt)
        except ValueError:
            return None

        if nota < 5.8:
            return None

        # País (filtro cine asiático/indio)
        pais_tag = soup.find("span", id="country-img")
        if pais_tag and pais_tag.find("img"):
            pais = pais_tag.find("img").get("alt", "").strip().lower()
            if any(p in pais for p in PAISES_EXCLUIDOS):
                return None

        # Géneros limpios
        generos = []
        for g in soup.select("dd.card-genres a"):
            txt = g.get_text(strip=True)
            if not txt:
                continue
            if txt.lower() in GENEROS_EXCLUIDOS:
                return None
            if txt.lower() in GENEROS_IGNORAR_ETIQUETA:
                es_serie = True
                continue
            generos.append(txt)

        # Póster HD
        poster_url = None
        img_box = soup.find("div", id="movie-main-image-container")
        if img_box:
            a_tag = img_box.find("a", class_="lightbox")
            if a_tag and a_tag.get("href"):
                poster_url = a_tag["href"]
            else:
                img_tag = img_box.find("img")
                if img_tag and img_tag.get("src"):
                    poster_url = img_tag["src"].replace("-msmall", "-large").replace("-mmed", "-large")

        return {
            "titulo": titulo,
            "es_serie": es_serie,
            "anio": anio,
            "nota": nota,
            "nota_str": nota_txt.replace(".", ","),
            "generos": " · ".join(generos[:3]) if generos else ("Serie" if es_serie else "Cine"),
            "poster": poster_url,
            "url": url_ficha
        }
    except Exception as e:
        print(f"[ERROR] Ficha {url_ficha}: {e}")
        return None


def recopilar_candidatos():
    enviados = cargar_historial()
    candidatos = {}

    for plataforma, url_cat in PLATAFORMAS.items():
        print(f"Analizando {plataforma}...")
        try:
            r = requests.get(url_cat, headers=HEADERS, timeout=15)
            soup = BeautifulSoup(r.text, "html.parser")
            enlaces = soup.select("a[href*='/es/film']")
            vistos_plat = set()

            for a in enlaces:
                href = a.get("href", "")
                m = re.search(r"/es/film(\d+)\.html", href)
                if not m:
                    continue
                film_id = m.group(1)
                if film_id in enviados or film_id in vistos_plat:
                    continue
                vistos_plat.add(film_id)

                if len(vistos_plat) > 30:
                    break

                url_completa = f"https://www.filmaffinity.com/es/film{film_id}.html"
                if film_id in candidatos:
                    if plataforma not in candidatos[film_id]["plataformas"]:
                        candidatos[film_id]["plataformas"].append(plataforma)
                    continue

                time.sleep(0.5)
                info = obtener_detalles_ficha(url_completa)
                if info:
                    info["id"] = film_id
                    info["plataformas"] = [plataforma]
                    candidatos[film_id] = info
                    print(f"  [OK] {info['titulo']} ({info['nota_str']}) - {plataforma}")

        except Exception as e:
            print(f"[ERROR] Plataforma {plataforma}: {e}")

    lista = sorted(candidatos.values(), key=lambda x: x["nota"], reverse=True)
    top_altas = [x for x in lista if x["nota"] >= 6.3]
    if len(top_altas) >= 5:
        return top_altas[:5]
    return lista[:5]


def enviar_telegram_mensaje(texto):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": THREAD_ID,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    r = requests.post(url, json=payload, timeout=15)
    print("Mensaje Telegram:", r.status_code)


def enviar_telegram_foto(poster_url, caption):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": THREAD_ID,
        "photo": poster_url,
        "caption": caption,
        "parse_mode": "HTML"
    }
    r = requests.post(url, json=payload, timeout=20)
    if r.status_code != 200:
        print(f"[AVISO] Fallo con foto ({r.status_code}), enviando texto...")
        enviar_telegram_mensaje(caption)


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Falta TELEGRAM_BOT_TOKEN")

    top5 = recopilar_candidatos()
    if not top5:
        print("No se encontraron candidatos suficientes.")
        return

    hoy = datetime.now()
    if hoy.day <= 3:
        mes_idx = (hoy.month - 2) % 12
    else:
        mes_idx = hoy.month - 1
    nombre_mes = MESES_ES[mes_idx]

    cabecera = (
        f"🏆 <b>TOP 5 · LO MEJOR DE {nombre_mes}</b>\n"
        f"🎬 <i>Selección imprescindible en streaming</i>\n\n"
        f"Estas son las <b>5 películas y series mejor valoradas</b> del mes entre todas las plataformas. "
        f"Tu dosis mensual de cine y series que sí merecen la pena. 💉🍿"
    )
    enviar_telegram_mensaje(cabecera)
    time.sleep(1.5)

    medallas = ["🥇 PUESTO #1", "🥈 PUESTO #2", "🥉 PUESTO #3", "4️⃣ PUESTO #4", "5️⃣ PUESTO #5"]
    nuevos_ids = []

    for idx, item in enumerate(top5):
        etiqueta = medallas[idx]
        anio_txt = f" ({item['anio']})" if item["anio"] and item["anio"] not in item["titulo"] else ""
        tipo_txt = "Serie" if item["es_serie"] else "Película"
        plats = " / ".join(item["plataformas"])

        ficha = (
            f"<b>{etiqueta}</b>\n"
            f"🎬 <b>{item['titulo']}</b>{anio_txt}\n"
            f"🎞️ <b>Tipo:</b> {tipo_txt}\n"
            f"📺 <b>Plataforma:</b> {plats}\n"
            f"🎭 <b>Género:</b> {item['generos']}\n"
            f"⭐ <b>Calificación:</b> {item['nota_str']}\n"
            f"🔗 <a href=\"{item['url']}\">Ver ficha en FilmAffinity</a>"
        )

        if item["poster"]:
            enviar_telegram_foto(item["poster"], ficha)
        else:
            enviar_telegram_mensaje(ficha)

        nuevos_ids.append(item["id"])
        time.sleep(1.5)

    guardar_historial(nuevos_ids)
    print(f"Publicación completada con {len(nuevos_ids)} recomendaciones.")


if __name__ == "__main__":
    main()
    
