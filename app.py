"""Amigo Invisible: sorteo + envío de mails por Gmail.

Sin dependencias externas: solo la biblioteca estándar de Python.
Uso:  python app.py   ->  abre http://localhost:8765
"""

import base64
import json
import os
import random
import re
import smtplib
import ssl
import webbrowser
from datetime import datetime
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

BASE = Path(__file__).resolve().parent
PORT = 8765
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------- configuración (.env) ----------

def cargar_env():
    env = {}
    archivo = BASE / ".env"
    if archivo.exists():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# ---------- sorteo ----------

def sortear(personas):
    """Devuelve lista de (da, recibe) donde nadie se regala a sí mismo.

    Mezcla al azar y arma un único círculo: cada uno le regala al siguiente.
    Así nunca hay autoregalos ni parejas cerradas (A->B y B->A) con 3+ personas.
    """
    orden = personas[:]
    random.SystemRandom().shuffle(orden)
    return [(orden[i], orden[(i + 1) % len(orden)]) for i in range(len(orden))]


def validar(datos):
    personas = datos.get("personas") or []
    if len(personas) < 3:
        return "Hacen falta al menos 3 personas."
    nombres, mails = set(), set()
    for i, p in enumerate(personas, 1):
        nombre = (p.get("nombre") or "").strip()
        email = (p.get("email") or "").strip().lower()
        telefono = solo_digitos(p.get("telefono"))
        if not nombre:
            return f"Falta el nombre de la persona #{i}."
        if not email and not telefono:
            return f"A {nombre} le falta un mail o un WhatsApp."
        if email and not EMAIL_RE.match(email):
            return f"El mail de {nombre} no es válido."
        if telefono and len(telefono) < 10:
            return f"El WhatsApp de {nombre} es muy corto: poné código de país y área (ej. 5491122334455)."
        if nombre.lower() in nombres:
            return f"El nombre '{nombre}' está repetido."
        if email and email in mails:
            return f"El mail '{email}' está repetido."
        nombres.add(nombre.lower())
        if email:
            mails.add(email)
    return None


# ---------- WhatsApp ----------

def solo_digitos(s):
    return re.sub(r"\D", "", str(s or ""))


def codificar(datos):
    """Codifica los datos para el link (base64 al revés): no es legible a simple vista,
    así quien organiza no ve el resultado al mandar el mensaje."""
    crudo = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(crudo).decode().rstrip("=")[::-1]


def link_whatsapp(url_revelar, evento, presupuesto, fecha, da, recibe):
    codigo = codificar({"e": evento, "d": da["nombre"], "r": recibe["nombre"],
                        "p": presupuesto, "f": fecha, "n": da["numero"]})
    texto = (f"¡Hola {da['nombre']}! 🎁\n"
             f"Ya se hizo el sorteo del amigo invisible \"{evento}\".\n\n"
             f"Tocá este link para ver a quién le tenés que regalar (¡es secreto! 🤫):\n"
             f"{url_revelar}#{codigo}")
    return f"https://wa.me/{da['telefono']}?text={quote(texto)}"


# ---------- mails ----------

def armar_mail(remitente, evento, presupuesto, fecha, da, recibe):
    msg = EmailMessage()
    msg["Subject"] = f"🎁 {evento}: ya tenés a tu amigo invisible"
    msg["From"] = f"Amigo Invisible <{remitente}>"
    msg["To"] = da["email"]

    linea_presupuesto = f"\nPresupuesto: {presupuesto}" if presupuesto else ""
    linea_fecha = f"\nFecha del intercambio: {fecha}" if fecha else ""
    texto = (
        f"¡Hola {da['nombre']}!\n\n"
        f"Se hizo el sorteo de \"{evento}\".\n\n"
        f"Tu número de participante es el #{da['numero']}.\n"
        f"Te toca regalarle a: {recibe['nombre']} (participante #{recibe['numero']})"
        f"{linea_presupuesto}{linea_fecha}\n\n"
        "¡Es secreto, no se lo cuentes a nadie! 🤫\n"
    )
    msg.set_content(texto)

    presupuesto_html = (f"<p style='margin:4px 0'>💰 Presupuesto: <b>{esc(presupuesto)}</b></p>"
                        if presupuesto else "")
    fecha_html = f"<p style='margin:4px 0'>📅 Fecha: <b>{esc(fecha)}</b></p>" if fecha else ""
    msg.add_alternative(f"""\
<div style="font-family:Arial,sans-serif;max-width:480px;margin:auto;border:1px solid #eee;border-radius:12px;overflow:hidden">
  <div style="background:#c0392b;color:#fff;padding:20px;text-align:center">
    <div style="font-size:40px">🎁</div>
    <h2 style="margin:6px 0">{esc(evento)}</h2>
  </div>
  <div style="padding:20px;color:#333">
    <p>¡Hola <b>{esc(da['nombre'])}</b>! Tu número de participante es el <b>#{da['numero']}</b>.</p>
    <p>Te toca regalarle a:</p>
    <p style="font-size:26px;text-align:center;margin:16px 0"><b>{esc(recibe['nombre'])}</b>
       <span style="font-size:14px;color:#888">(#{recibe['numero']})</span></p>
    {presupuesto_html}
    {fecha_html}
    <p style="margin-top:20px;color:#888">¡Es secreto, no se lo cuentes a nadie! 🤫</p>
  </div>
</div>""", subtype="html")
    return msg


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def enviar(mensajes, env, modo_prueba):
    """Envía los mails. En modo prueba los guarda como .eml en /prueba."""
    resultados = []
    if modo_prueba:
        carpeta = BASE / "prueba"
        carpeta.mkdir(exist_ok=True)
        for f in carpeta.glob("*.eml"):
            f.unlink()
        for i, (da, msg) in enumerate(mensajes, 1):
            (carpeta / f"{i:02d}_{da['nombre']}.eml").write_bytes(bytes(msg))
            resultados.append({"nombre": da["nombre"], "ok": True})
        return resultados

    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=30) as smtp:
        smtp.login(env["GMAIL_USER"], env["GMAIL_APP_PASSWORD"].replace(" ", ""))
        for da, msg in mensajes:
            try:
                smtp.send_message(msg)
                resultados.append({"nombre": da["nombre"], "ok": True})
            except Exception as e:  # sigue con el resto aunque falle uno
                resultados.append({"nombre": da["nombre"], "ok": False, "error": str(e)})
    return resultados


def procesar_sorteo(datos):
    error = validar(datos)
    if error:
        return 400, {"error": error}

    env = cargar_env()
    modo_prueba = bool(datos.get("prueba"))
    personas = [
        {"numero": i, "nombre": p["nombre"].strip(), "email": (p.get("email") or "").strip(),
         "telefono": solo_digitos(p.get("telefono"))}
        for i, p in enumerate(datos["personas"], 1)
    ]
    hay_mails = any(p["email"] for p in personas)
    if hay_mails and not modo_prueba and not (env.get("GMAIL_USER") and env.get("GMAIL_APP_PASSWORD")):
        return 400, {"error": "Falta configurar GMAIL_USER y GMAIL_APP_PASSWORD en el archivo .env"}

    evento = (datos.get("evento") or "").strip() or "Amigo Invisible"
    presupuesto = str(datos.get("presupuesto") or "").strip()
    fecha = (datos.get("fecha") or "").strip()
    remitente = env.get("GMAIL_USER", "prueba@localhost")
    url_revelar = env.get("REVELAR_URL") or f"http://localhost:{PORT}/revelar.html"

    parejas = sortear(personas)
    mensajes = [(da, armar_mail(remitente, evento, presupuesto, fecha, da, recibe))
                for da, recibe in parejas if da["email"]]
    whatsapp = [{"nombre": da["nombre"],
                 "link": link_whatsapp(url_revelar, evento, presupuesto, fecha, da, recibe)}
                for da, recibe in parejas if da["telefono"]]

    try:
        resultados = enviar(mensajes, env, modo_prueba) if mensajes else []
    except smtplib.SMTPAuthenticationError:
        return 400, {"error": "Gmail rechazó el usuario/contraseña. Revisá que sea una "
                              "'contraseña de aplicación' (no la contraseña normal)."}
    except Exception as e:
        return 500, {"error": f"No se pudieron enviar los mails: {e}"}

    # Respaldo del sorteo por si hay que reenviar algún mail (no se muestra en pantalla).
    carpeta = BASE / "sorteos"
    carpeta.mkdir(exist_ok=True)
    nombre = datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ("_prueba" if modo_prueba else "") + ".json"
    (carpeta / nombre).write_text(json.dumps({
        "evento": evento, "presupuesto": presupuesto, "fecha": fecha,
        "asignaciones": [{"da": d["nombre"], "recibe": r["nombre"]} for d, r in parejas],
        "whatsapp": whatsapp,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    return 200, {"resultados": resultados, "whatsapp": whatsapp, "prueba": modo_prueba,
                 "respaldo": f"sorteos/{nombre}", "revelar_local": "localhost" in url_revelar}


# ---------- servidor web ----------

class Handler(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        ruta = self.path.split("?")[0].split("#")[0]
        if ruta in ("/", "/index.html", "/revelar.html"):
            body = (BASE / ("revelar.html" if ruta == "/revelar.html" else "index.html")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/estado":
            env = cargar_env()
            self._json(200, {"remitente": env.get("GMAIL_USER") if env.get("GMAIL_APP_PASSWORD") else None})
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/api/sortear":
            return self.send_error(404)
        try:
            largo = int(self.headers.get("Content-Length", 0))
            datos = json.loads(self.rfile.read(largo) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "Datos inválidos."})
        code, obj = procesar_sorteo(datos)
        self._json(code, obj)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    url = f"http://localhost:{PORT}"
    print(f"Amigo Invisible corriendo en {url}  (Ctrl+C para cerrar)")
    if not os.environ.get("NO_BROWSER"):
        webbrowser.open(url)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
