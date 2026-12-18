# Nexus Security Bot

Bot de Discord para configurar protecciones por servidor mediante paneles privados
de administrador. Cada comando de protección abre su panel; los ajustes se guardan
en SQLite y quedan desactivados inicialmente para evitar cambios inesperados.

## Protecciones

- `/antispam`: detecta mensajes repetidos y aplica un timeout cuando está activado.
- `/antiraid`: avisa al canal de registro de picos de entradas; no expulsa miembros
  ni bloquea el servidor automáticamente.
- `/enlaces`: elimina enlaces que no pertenezcan a los dominios permitidos.
- `/menciones`: elimina mensajes con demasiadas menciones y aplica un timeout breve.
- `/antinuke`: vigila acciones masivas en canales, roles, expulsiones, webhooks,
  emojis/stickers, hilos y ajustes del servidor; permite elegir límites y respuesta.
- `/antinuke-global`: permite al dueño del bot editar la lista blanca global.
- `/registros`: elige un canal existente o crea un canal privado `nexus-registros`;
  permite activar/desactivar los registros y seleccionar sus categorías.
- `/ban`, `/kick`, `/mute` y `/purge`: muestran una confirmación privada antes de
  realizar la acción y verifican permisos y jerarquía de roles.
- `/mensaje`: abre un formulario para redactar y confirmar un mensaje. Se puede
  indicar un ID o enlace de un mensaje del bot para editarlo o publicar el texto
  como mensaje nuevo. Requiere **Gestionar mensajes** o **Administrador**; las
  menciones masivas quedan desactivadas.
- `/updates`: prepara un anuncio con título y texto, más descripción y pie
  opcionales, y muestra una vista previa privada para confirmar su publicación
  como Embed. Requiere **Gestionar mensajes** o **Administrador**, además del
  permiso del bot para insertar enlaces (Embeds) en el canal.

El catálogo web de esta versión está en `docs/index.html`; se puede previsualizar
abriendo el archivo en un navegador o publicar como sitio estático usando GitHub
Pages desde la carpeta `docs` de la rama `main`. El catálogo solo incluye comandos
ya implementados.

El registro usa Embeds y puede incluir entradas/salidas de miembros, cambios de
apodo y roles, mensajes editados/eliminados (sin guardar su contenido), cambios de
canales, hilos y permisos, roles, emojis y stickers, actividad de voz, moderación y
cambios del servidor. Las categorías se pueden seleccionar desde el panel de
`/registros`.

Anti-Nuke requiere **Ver registro de auditoría**. Según el modo elegido también
necesita **Gestionar roles** o **Moderar miembros**; el rol superior del bot debe
estar por encima de los roles que tenga que retirar. El dueño del servidor siempre
queda exento; las listas por servidor se editan en `/antinuke` y la global, que solo
puede editar el dueño del bot, en `/antinuke-global`. Las listas activan la última
defensa al doble del límite. Al detectar un ataque, envía al dueño un DM con
un botón persistente para restaurar los roles y el timeout registrados. Discord no
permite recuperar automáticamente los mensajes, canales u otros objetos que el
atacante haya eliminado.
Los valores iniciales son 3 borrados de canales/roles, 5 expulsiones/baneos o 12
canales creados en 10 segundos; otros cambios usan el límite inicial de 5 en 10
segundos. La respuesta se puede configurar entre cuarentena, timeout o retirar solo
roles peligrosos.
El canal automático oculta su contenido al público y lo permite ver al bot y a los
roles con permisos de administrador, gestionar servidor o gestionar mensajes.

Los comandos y paneles requieren que quien los use sea administrador del servidor.
Los paneles son efímeros y se cierran tras tres minutos. Las protecciones necesitan
los permisos de Discord indicados abajo; si falta un permiso, el bot lo registra y
no oculta el error.

## Requisitos

- Python 3.11 o posterior.
- Una aplicación de bot de Discord y su token.
- Intenciones privilegiadas **Message Content Intent** y **Server Members Intent**
  activadas en el portal de desarrolladores de Discord. Se necesitan para detectar
  enlaces/spam/menciones y registrar eventos de miembros.
- Permisos del bot: ver canales, enviar mensajes, leer el historial, gestionar
  mensajes y moderar miembros. Para crear el canal privado de registros, también
  permitir **Gestionar canales**. Para configurar registros en un canal existente,
  permitir ver y enviar mensajes e insertar enlaces/embeds en ese canal. Para
  Anti-Nuke, permitir **Ver registro de auditoría**, **Gestionar roles** y, si usas
  cuarentena o timeout, **Moderar miembros**.

## Inicio

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Define `DISCORD_TOKEN` en `.env` y ejecuta:

```bash
python -m nexus
```

No publiques ni compartas el token. La base `nexus.db` se crea localmente y no
almacena contenido de mensajes. Los valores predeterminados son conservadores:
las protecciones permanecen desactivadas hasta que un administrador las habilita.

## Seguridad operativa

- Usa un token guardado en variable de entorno, nunca en el código.
- Concede al bot solo los permisos y el rol mínimos que necesite.
- Revisa los permisos del canal de registro y limita su acceso a moderadores.
- La detección de oleadas de entradas solo alerta; un administrador decide si
  activa medidas adicionales.
- La protección de mensajes solo procesa eventos en memoria y no conserva su
  contenido.
