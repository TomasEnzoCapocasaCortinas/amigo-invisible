# Amigo Invisible

App local y simple: cargás participantes (nombre + mail), presupuesto y nombre del evento;
hace el sorteo y le manda a cada uno un mail con a quién le regala, su número de participante y el presupuesto.

## Cómo usarla

```powershell
python app.py
```

Se abre `http://localhost:8765` en el navegador. No necesita instalar nada (solo Python).

## Configurar Gmail (una sola vez)

1. Crear (o usar) una cuenta de Gmail para enviar, por ejemplo `amigoinvisible.xxx@gmail.com`.
2. Activar la **verificación en 2 pasos** en esa cuenta.
3. Ir a https://myaccount.google.com/apppasswords y crear una contraseña de aplicación.
4. Copiar `.env.example` como `.env` y completar `GMAIL_USER` y `GMAIL_APP_PASSWORD`.

## WhatsApp

A quien le cargues un WhatsApp (ej. `5491122334455`), después del sorteo le aparece un botón
"Enviar por WhatsApp": abre WhatsApp con un mensaje listo que lleva un link. Al tocarlo, la persona
ve a quién le regala en `revelar.html`, publicada en GitHub Pages (`REVELAR_URL` en el `.env`).
El resultado va codificado dentro del link, así quien organiza no lo ve.

## Modo prueba

Tildando "Modo prueba", no se envía nada: los mails quedan como archivos `.eml` en `prueba/`
(se abren con doble clic en Outlook/Correo).

## Cómo sortea

Mezcla a todos al azar y arma un círculo (cada uno le regala al siguiente), así nadie se toca a sí mismo.
El resultado no se muestra en pantalla; queda un respaldo en `sorteos/` por si hay que reenviar algún mail.
