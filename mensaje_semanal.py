
import os
import sys
import requests

TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = "-1003017550533"
TOPIC_ID = 585
ARCHIVO_ID = "ultimo_mensaje_id.txt"

MENSAJE = """
🛠️ <b>Contrataciones, renovaciones, activación de app, dudas...</b>

🕒 <b>Horario de atención:</b>
• Lunes a Viernes - 9h a 20h

⚠️ <b>¡No esperen al último momento!</b> ‼️

📲 <b>Contacto:</b>

• <b>Telegram:</b>
@SerDiOn_Service

• <b>WhatsApp:</b>
https://wa.me/34610364892
"""

def borrar_mensaje_anterior():
    if os.path.exists(ARCHIVO_ID):
        with open(ARCHIVO_ID, "r") as f:
            old_msg_id = f.read().strip()
        
        if old_msg_id.isdigit():
            url_delete = f"https://api.telegram.org/bot{TOKEN}/deleteMessage"
            res = requests.post(url_delete, json={
                "chat_id": CHAT_ID,
                "message_id": int(old_msg_id)
            }, timeout=15)
            
            if res.status_code == 200:
                print(f"🗑️ Mensaje anterior ({old_msg_id}) eliminado correctamente.")
            else:
                print(f"ℹ️ No se pudo borrar el mensaje anterior ({old_msg_id}): {res.text}")

def enviar_y_fijar():
    if not TOKEN:
        print("❌ Error: No se encontró el secret TELEGRAM_TOKEN.")
        sys.exit(1)

    # 1. Borra el mensaje anterior (el que se coló en el otro tema)
    borrar_mensaje_anterior()

    # 2. Envía el nuevo mensaje al tema 585
    url_send = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload_send = {
        "chat_id": CHAT_ID,
        "message_thread_id": TOPIC_ID,
        "text": MENSAJE.strip(),
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }

    res_send = requests.post(url_send, json=payload_send, timeout=15)
    if res_send.status_code != 200:
        print(f"❌ Error al enviar mensaje: {res_send.text}")
        sys.exit(1)

    nuevo_msg_id = res_send.json()["result"]["message_id"]
    print(f"✅ Nuevo mensaje enviado con éxito al tema {TOPIC_ID} (ID: {nuevo_msg_id}).")

    # 3. Guarda el ID para borrarlo el próximo lunes
    with open(ARCHIVO_ID, "w") as f:
        f.write(str(nuevo_msg_id))

    # 4. Fija el mensaje en el tema
    url_pin = f"https://api.telegram.org/bot{TOKEN}/pinChatMessage"
    payload_pin = {
        "chat_id": CHAT_ID,
        "message_id": nuevo_msg_id,
        "disable_notification": False
    }
    res_pin = requests.post(url_pin, json=payload_pin, timeout=15)
    if res_pin.status_code == 200:
        print(f"📌 Mensaje {nuevo_msg_id} fijado en el tema {TOPIC_ID}.")
    else:
        print(f"⚠️ El mensaje se envió, pero no se pudo fijar: {res_pin.text}")

if __name__ == "__main__":
    enviar_y_fijar()
    
