import os
import sys
import time
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
TOPIC_ID = os.environ.get("TOPIC_ID", "1").strip()

ARCHIVO_ID = "ultimo_msg.txt"

accion = sys.argv[1].strip() if len(sys.argv) > 1 else "limpiar"
base_url = f"https://api.telegram.org/bot{BOT_TOKEN}"

try:
    thread_id = int(TOPIC_ID)
except ValueError:
    thread_id = 1

es_general = (thread_id == 1)

def borrar_mensaje(msg_id):
    try:
        requests.post(
            f"{base_url}/deleteMessage",
            json={"chat_id": CHAT_ID, "message_id": int(msg_id)},
            timeout=15
        )
    except Exception as e:
        print(f"No se pudo borrar el mensaje {msg_id}: {e}")

# 1. Borrar mensaje anterior si existe (aquí es donde se borra el "Buenos días" a las 12h)
if os.path.exists(ARCHIVO_ID):
    with open(ARCHIVO_ID, "r") as f:
        id_anterior = f.read().strip()
        if id_anterior.isdigit() and int(id_anterior) > 0:
            borrar_mensaje(int(id_anterior))
    with open(ARCHIVO_ID, "w") as f:
        f.write("0")

if accion == "limpiar":
    print("Limpieza completada: mensaje de Buenos días eliminado.")
    sys.exit(0)

# 2. Textos según la acción (con la estrella y Butaca VIP al final)
if accion == "cerrar":
    texto_aviso = (
        "🌙 *¡Buenas noches!*\n"
        "🔒 El tema queda cerrado por descanso, volverá a estar disponible mañana a las *09:00h*.\n\n"
        "⭐ *Butaca VIP*"
    )
else:
    texto_aviso = (
        "☀️ *¡Buenos días!*\n"
        "🔓 El tema vuelve a estar abierto y operativo. ¡Que tengáis un gran día!\n\n"
        "⭐ *Butaca VIP*"
    )

# 3. Ejecutar acción en Telegram
if es_general:
    permisos = {
        "can_send_messages": (accion == "abrir"),
        "can_send_audios": (accion == "abrir"),
        "can_send_documents": (accion == "abrir"),
        "can_send_photos": (accion == "abrir"),
        "can_send_videos": (accion == "abrir"),
        "can_send_video_notes": (accion == "abrir"),
        "can_send_voice_notes": (accion == "abrir")
    }
    resp = requests.post(f"{base_url}/setChatPermissions", json={"chat_id": CHAT_ID, "permissions": permisos}, timeout=15)
    resp.raise_for_status()
else:
    metodo = "closeForumTopic" if accion == "cerrar" else "reopenForumTopic"
    payload_topic = {"chat_id": CHAT_ID, "message_thread_id": thread_id}
    resp = requests.post(f"{base_url}/{metodo}", json=payload_topic, timeout=15)
    resp.raise_for_status()

time.sleep(0.5)

# 4. Enviar mensaje de aviso
msg_payload = {
    "chat_id": CHAT_ID,
    "text": texto_aviso,
    "parse_mode": "Markdown",
    "disable_notification": True
}
if not es_general:
    msg_payload["message_thread_id"] = thread_id

resp_msg = requests.post(f"{base_url}/sendMessage", json=msg_payload, timeout=15)
resp_msg.raise_for_status()

msg_id_actual = resp_msg.json()["result"]["message_id"]

if not es_general:
    borrar_mensaje(msg_id_actual - 1)

# 5. Guardar ID actual para que se borre en el siguiente evento (a las 12h o a las 23h)
with open(ARCHIVO_ID, "w") as f:
    f.write(str(msg_id_actual))

print(f"Acción '{accion}' completada con éxito.")
