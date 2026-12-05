import os
import sys
import requests

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
THREAD_ID = 15

accion = sys.argv[1].lower() if len(sys.argv) > 1 else "cerrar"

if accion == "cerrar":
    permisos = {
        "can_send_messages": False,
        "can_send_audios": False,
        "can_send_documents": False,
        "can_send_photos": False,
        "can_send_videos": False,
        "can_send_video_notes": False,
        "can_send_voice_notes": False,
        "can_send_polls": False,
        "can_send_other_messages": False,
        "can_add_web_page_previews": False,
        "can_manage_topics": False
    }
    mensaje = (
        "🌙 <b>DESCANSO NOCTURNO ACTIVADO</b> 💤\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "🔒 <i>El chat queda cerrado temporalmente para garantizar el descanso de la comunidad.</i>\n\n"
        "🕘 <b>Horario de reapertura:</b> 09:00 h\n"
        "😴 ¡Que descanséis, nos leemos mañana!\n\n"
        "⭐ <b>Butaca VIP</b>"
    )
else:
    permisos = {
        "can_send_messages": True,
        "can_send_audios": True,
        "can_send_documents": True,
        "can_send_photos": True,
        "can_send_videos": True,
        "can_send_video_notes": True,
        "can_send_voice_notes": True,
        "can_send_polls": True,
        "can_send_other_messages": True,
        "can_add_web_page_previews": True,
        "can_manage_topics": False
    }
    mensaje = (
        "☀️ <b>¡BUENOS DÍAS, COMUNIDAD!</b> ☕️\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "🔓 <i>El chat vuelve a estar abierto y operativo para todos.</i>\n\n"
        "⚽️ Ya tenéis disponible la cartelera deportiva del día.\n"
        "🚀 ¡Feliz jornada!\n\n"
        "⭐ <b>Butaca VIP</b>"
    )

# 1. Aplicar permisos globales al grupo
url_permisos = f"https://api.telegram.org/bot{TOKEN}/setChatPermissions"
res_permisos = requests.post(url_permisos, json={
    "chat_id": CHAT_ID,
    "permissions": permisos
}).json()
print(f"Permisos ({accion}):", res_permisos)

# 2. Publicar mensaje con diseño en el tema 15
url_mensaje = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
payload = {
    "chat_id": CHAT_ID,
    "message_thread_id": THREAD_ID,
    "text": mensaje,
    "parse_mode": "HTML"
}

res_msg = requests.post(url_mensaje, json=payload).json()
print(f"Mensaje ({accion}):", res_msg)
