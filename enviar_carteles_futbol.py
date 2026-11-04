import os
import sys
import requests
from PIL import Image, ImageDraw

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
TOPIC_ID = os.environ.get("TOPIC_ID", "1").strip()
base_url = f"https://api.telegram.org/bot{BOT_TOKEN}"

try:
    thread_id = int(TOPIC_ID)
except ValueError:
    thread_id = 1

# Si es el tema 1 (General), no enviamos message_thread_id para evitar el error de Telegram
es_general = (thread_id == 1)

def generar_y_enviar_cartel(tipo):
    ancho, alto = 1080, 1920
    
    # Colores clásicos según la competición
    if tipo == "champions":
        color_fondo = (11, 22, 42)    # Azul oscuro profundo / noche estelar
        color_acento = (240, 180, 40) # Dorado clásico
        nombre_archivo = "cartel_champions.png"
        caption = (
            "🏆 <b>¡LLEGA LA UEFA CHAMPIONS LEAGUE!</b>\n\n"
            "⚽ Consulta los partidazos de la jornada y vive la emoción al máximo con la mejor calidad.\n\n"
            "📲 <b>Contacto y activaciones:</b>\n"
            "• Telegram: @SerDiOn_Service\n"
            "• WhatsApp: +34 610 36 48 92"
        )
    else:
        color_fondo = (0, 26, 51)     # Azul marino tradicional
        color_acento = (220, 20, 60)  # Rojo/granate dinámico
        nombre_archivo = "cartel_liga.png"
        caption = (
            "⚽ <b>PREVIA DE LA JORNADA - LALIGA EA SPORTS</b>\n\n"
            "📺 Disfruta de todos los encuentros del fin de semana con la mejor calidad y sin cortes.\n\n"
            "📲 <b>Contacto y activaciones:</b>\n"
            "• Telegram: @SerDiOn_Service\n"
            "• WhatsApp: +34 610 36 48 92"
        )

    # Crear imagen base
    imagen = Image.new("RGB", (ancho, alto), color=color_fondo)
    draw = ImageDraw.Draw(imagen)
    draw.rectangle([40, 40, ancho - 40, alto - 40], outline=color_acento, width=4)
    imagen.save(nombre_archivo)

    # Enviar la foto a Telegram
    url = f"{base_url}/sendPhoto"
    
    payload = {
        "chat_id": CHAT_ID,
        "caption": caption,
        "parse_mode": "HTML"
    }
    
    # Solo añadimos el hilo si no es el chat general (ID != 1)
    if not es_general:
        payload["message_thread_id"] = thread_id

    with open(nombre_archivo, "rb") as foto:
        files = {"photo": foto}
        resp = requests.post(url, data=payload, files=files, timeout=30)
        
        if not resp.ok:
            print(f"Error de Telegram: {resp.text}")
            
        resp.raise_for_status()
    
    print(f"¡Cartel clásico de {tipo.upper()} enviado con éxito a Telegram!")

if __name__ == "__main__":
    competicion = sys.argv[1] if len(sys.argv) > 1 else "liga"
    generar_y_enviar_cartel(competicion)
    
