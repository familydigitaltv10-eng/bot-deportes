import os
import sys
import time
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
TOPIC_ID = os.environ.get("TOPIC_ID", "").strip()

ARCHIVO_ID = "ultimo_msg.txt"

accion = sys.argv[1]  # "cerrar" (23h), "abrir" (09h) o "limpiar" (11h)
es_general = not TOPIC_ID or str(TOPIC_ID) == "1"
base_url = f"https://api.telegram.org/bot{BOT_TOKEN}"

def borrar_mensaje(msg_id):
    try:
        requests.post(
            f"{base_url}/deleteMessage",
            json={"chat_id": CHAT_ID, "message_id": int(msg_id)},
            timeout=15
        )
    except Exception as e:
        print(f"No se pudo borrar el mensaje {msg_id}: {e}")

# 1. Leer y borrar siempre el mensaje anterior guardado (si existe)
if os.path.exists(ARCHIVO_ID):
    with open(ARCHIVO_ID, "r") as f:
        id_anterior = f.read().strip()
        if id_anterior.isdigit() and int(id_anterior) > 0:
            borrar_mensaje(int(id_anterior))
    # Vaciamos el archivo tras borrar
    with open(ARCHIVO_ID, "w") as f:
        f.write("0")

# Si la acción es solo "limpiar" (borrar el Buenos días a media mañana), terminamos aquí
if accion == "limpiar":
    print("Limpieza de media mañana completada: cartel de 'Buenos días' eliminado.")
    sys.exit(0)

# 2. Configurar método y textos según toque cerrar (23h) o abrir (09h)
if accion == "cerrar":
    metodo = "closeGeneralForumTopic" if es_general else "closeForumTopic"
    texto_aviso = (
        "🌙 *¡Buenas noches!*\n"
        "🔒 Este tema queda cerrado por descanso y volverá a estar disponible mañana a las *09:00h*."
    )
else:
    metodo = "reopenGeneralForumTopic" if es_general else "reopenForumTopic"
    texto_aviso = (
        "☀️ *¡Buenos días!*\n"
        "🔓 El tema vuelve a estar abierto y operativo. ¡Que tengáis un gran día!"
    )

# 3. Cerrar o reabrir el tema
payload_topic = {"chat_id": CHAT_ID}
if not es_general:
    payload_topic["message_thread_id"] = int(TOPIC_ID)

resp = requests.post(f"{base_url}/{metodo}", json=payload_topic, timeout=15)
resp.raise_for_status()

time.sleep(0.5)

# 4. Enviar el cartel correspondiente (Buenas noches o Buenos días)
msg_payload = {
    "chat_id": CHAT_ID,
    "text": texto_aviso,
    "parse_mode": "Markdown",
    "disable_notification": True
}
if not es_general:
    msg_payload["message_thread_id"] = int(TOPIC_ID)

resp_msg = requests.post(f"{base_url}/sendMessage", json=msg_payload, timeout=15)
resp_msg.raise_for_status()

msg_id_actual = resp_msg.json()["result"]["message_id"]

# 5. Borrar el aviso gris del sistema ("El bot cerró/reabrió el tema")
borrar_mensaje(msg_id_actual - 1)

# 6. Guardar el ID del cartel actual para que el siguiente turno lo borre
with open(ARCHIVO_ID, "w") as f:
    f.write(str(msg_id_actual))

print(f"Acción '{accion}' completada. Mensaje publicado con ID: {msg_id_actual}")
