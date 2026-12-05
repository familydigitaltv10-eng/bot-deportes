import os
import re
import sys
import json
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Tema Estrenos Fin de Semana (https://t.me/c/3017550533/2693)
ID_TEMA = 2693

URL_ESPINOF = "https://www.espinof.com/tag/estrenos-de-la-semana"
ARCHIVO_CONTROL = "ultimo_envio_estrenos.txt"
ARCHIVO_IDS = "mensajes_estrenos.json"

ICONOS_PLATAFORMA = {
    "netflix": "🔴",
    "prime video": "🔵",
    "amazon": "🔵",
    "disney+": "🏰",
    "disney plus": "🏰",
    "max": "🟣",
    "hbo": "🟣",
    "movistar plus+": "🟢",
    "movistar": "🟢",
    "apple tv+": "🍎",
    "apple tv": "🍎",
    "skyshowtime": "🟡",
    "filmin": "🎞️",
    "atresplayer": "🟠",
    "rtve": "⚪",
    "cines": "🍿"
}

def obtener_icono_plataforma(nombre):
    limpio = nombre.lower()
    for clave, icono in ICONOS_PLATAFORMA.items():
        if clave in limpio:
            return icono
    return "🎬"

def cargar_ids_anteriores():
    if os.path.exists(ARCHIVO_IDS):
        try:
            with open(ARCHIVO_IDS, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def guardar_ids_anteriores(lista_ids):
    with open(ARCHIVO_IDS, "w", encoding="utf-8") as f:
        json.dump(lista_ids, f)

def apuntar_id_mensaje(nuevo_id):
    ids = cargar_ids_anteriores()
    if nuevo_id not in ids:
        ids.append(nuevo_id)
        guardar_ids_anteriores(ids)

def limpiar_estrenos_anteriores():
    ids_a_borrar = cargar_ids_anteriores()
    if not ids_a_borrar:
        print("No hay mensajes anteriores de estrenos para borrar.")
        return

    print(f"🧹 Borrando {len(ids_a_borrar)} mensajes de estrenos de la semana anterior...")
    url_delete = f"https://api.telegram.org/bot{TOKEN}/deleteMessages"
    for i in range(0, len(ids_a_borrar), 100):
        bloque = ids_a_borrar[i:i + 100]
        try:
            r = requests.post(url_delete, json={
                "chat_id": CHAT_ID,
                "message_ids": bloque
            }, timeout=10)
            print("Resultado borrado:", r.text)
        except Exception as e:
            print(f"⚠️ Error al borrar mensajes anteriores: {e}")

    guardar_ids_anteriores([])

def obtener_articulo_mas_reciente():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9"
    }
    r = requests.get(URL_ESPINOF, headers=headers, timeout=15)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    # Buscar el primer enlace de artículo reciente de estrenos en streaming
    for a in soup.select("article h2 a, .abstract-title a, a"):
        href = a.get("href", "")
        titulo = a.get_text(" ", strip=True)
        if ("estrenos" in titulo.lower() or "estrenos" in href.lower()) and href.startswith("http"):
            return href, titulo
    return None, None

def extraer_estrenos_articulo(url_articulo):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9"
    }
    r = requests.get(url_articulo, headers=headers, timeout=15)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    cuerpo = soup.select_one(".article-content, .post-content, article")
    if not cuerpo:
        return {}

    plataformas_validas = [
        "netflix", "prime video", "amazon", "disney+", "disney plus",
        "max", "hbo", "movistar plus+", "movistar", "apple tv+", "apple tv",
        "skyshowtime", "filmin", "atresplayer"
    ]

    estrenos_por_app = {}
    app_actual = None

    for el in cuerpo.find_all(["h2", "h3", "h4", "li", "p"]):
        texto = " ".join(el.get_text(" ", strip=True).split())
        if not texto or len(texto) < 3:
            continue

        # Detectar encabezado de plataforma
        if el.name in ["h2", "h3", "h4"] and len(texto) <= 45:
            texto_low = texto.lower()
            if any(p in texto_low for p in plataformas_validas):
                app_actual = texto.upper()
                if app_actual not in estrenos_por_app:
                    estrenos_por_app[app_actual] = []
                continue
            elif "estreno" not in texto_low and "todos los" not in texto_low:
                app_actual = None

        # Extraer elementos de lista bajo cada plataforma
        if app_actual and el.name == "li" and len(texto) < 180:
            # Limpiar descripciones largas dejando Título (fecha/tipo)
            titulo_limpio = texto.split(":")[0].strip() if ":" in texto and len(texto.split(":")[0]) > 4 else texto
            if titulo_limpio not in estrenos_por_app[app_actual]:
                estrenos_por_app[app_actual].append(titulo_limpio)

    # Filtrar plataformas sin títulos detectados
    return {k: v for k, v in estrenos_por_app.items() if v}

def _post_telegram(texto):
    url_api = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "message_thread_id": int(ID_TEMA),
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    r = requests.post(url_api, json=payload, timeout=10)
    if r.status_code != 200:
        print(f"❌ ERROR TELEGRAM [{r.status_code}]: {r.text}")
    r.raise_for_status()

    datos = r.json()
    if datos.get("ok"):
        apuntar_id_mensaje(datos["result"]["message_id"])

def enviar_estrenos_telegram(estrenos_por_app, url_articulo, ahora):
    fecha_str = ahora.strftime("%d/%m/%Y")
    cabecera = (
        f"🍿 <b>ESTRENOS DEL FIN DE SEMANA</b> 🎬\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📆 Semana del {fecha_str}\n\n"
    )
    pie = (
        f"\n━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <a href='{url_articulo}'>Ver sinopsis y detalles completos</a>\n"
        f"⭐ <b>Butaca VIP</b>"
    )

    secciones = []
    for app, titulos in estrenos_por_app.items():
        icono = obtener_icono_plataforma(app)
        lista_txt = "\n".join([f"  • {t}" for t in titulos[:15]])
        secciones.append(f"{icono} <b>{app}</b>\n{lista_txt}")

    bloques = []
    actual = ""
    for sec in secciones:
        if len(actual) + len(sec) + len(cabecera) + len(pie) > 3800:
            bloques.append(actual.strip())
            actual = sec + "\n\n"
        else:
            actual += sec + "\n\n"
    if actual.strip():
        bloques.append(actual.strip())

    total = len(bloques)
    for i, bloque in enumerate(bloques, start=1):
        sub = f"<i>(Parte {i} de {total})</i>\n\n" if total > 1 else ""
        _post_telegram(cabecera + sub + bloque + pie)

if __name__ == "__main__":
    ahora_espana = datetime.now(ZoneInfo("Europe/Madrid"))
    url_art, titulo_art = obtener_articulo_mas_reciente()

    if not url_art:
        print("No se encontró el artículo semanal de estrenos.")
        sys.exit(0)

    # Evitar republicar el mismo artículo dos veces
    if os.path.exists(ARCHIVO_CONTROL):
        with open(ARCHIVO_CONTROL, "r", encoding="utf-8") as f:
            if f.read().strip() == url_art:
                print("Este listado semanal de estrenos ya fue publicado.")
                sys.exit(0)

    print(f"Extrayendo estrenos desde: {titulo_art} ({url_art})")
    estrenos = extraer_estrenos_articulo(url_art)

    if estrenos:
        limpiar_estrenos_anteriores()
        enviar_estrenos_telegram(estrenos, url_art, ahora_espana)
        with open(ARCHIVO_CONTROL, "w", encoding="utf-8") as f:
            f.write(url_art)
        print("¡Estrenos publicados con éxito en el tema 2693!")
    else:
        print("No se pudieron extraer plataformas del artículo.")
      
