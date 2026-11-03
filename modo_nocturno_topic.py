import os
import sys
import time
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
TOPIC_ID = os.environ.get("TOPIC_ID", "").strip()

ARCHIVO_ID = "ultimo_msg.txt"

# Limpiamos posibles espacios en blanco en la acción
accion = sys.argv[1].strip() if len(sys.argv) > 1 else "limpiar"
base_url = f"https://api.telegram.org/bot{BOT_TOKEN}"

# Si el TOPIC_ID está vacío o es "1", tratamos de usar topic_id = 1 o general por defecto, 
# pero en foros de Telegram lo ideal es pasar siempre el ID del hilo (ej: 1)
try:
    thread_id = int(TOPIC_ID) if TOPIC_ID else 1
except ValueError:
    thread_id = 1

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
    with open(ARCHIVO_ID, "w") as f:
        f.write("0")

# Si la acción es solo "limpiar", terminamos aquí
if accion == "limpiar":
    print("Limpieza completada: cartel eliminado.")
    sys.exit(0)

# 2. Configurar método y textos según toque cerrar o abrir
if accion == "cerrar":
    metodo = "closeForumTopic"
    texto_aviso = (
        "🌙 *¡Buenas noches!*\n"
        "🔒 Este tema queda cerrado por descanso y volverá a estar disponible mañana a las *09:00h*."
    )
else:
    metodo = "reopenForumTopic"
    texto_aviso = (
        "☀️ *¡Buenos días!*\n"
        "🔓 El tema vuelve a estar abierto y operativo. ¡Que tengáis un gran día!"
    )

# 3. Cerrar o reabrir el tema usando siempre message_thread_id
payload_topic = {
    "chat_id": CHAT_ID,
    "message_thread_id": thread_id
}

resp = requests.post(f"{base_url}/{metodo}", json=payload_topic, timeout=15)
resp.raise_for_status()

time.sleep(0.5)

# 4. Enviar el cartel correspondiente
msg_payload = {
    "chat_id": CHAT_ID,
    "message_thread_id": thread_id,
    "text": texto_aviso,
    "parse_mode": "Markdown",
    "disable_notification": True
}

resp_msg = requests.post(f"{base_url}/sendMessage", json=msg_payload, timeout=15)
resp_msg.raise_for_status()

msg_id_actual = resp_msg.json()["result"]["message_id"]

# 5. Borrar el aviso gris del sistema ("El bot cerró/reabrió el tema")
borrar_mensaje(msg_id_actual - 1)

# 6. Guardar el ID del cartel actual
with open(ARCHIVO_ID, "w") as f:
    f.write(str(msg_id_actual))

print(f"Acción '{accion}' completada con éxito. Mensaje publicado con ID: {msg_id_actual}")
