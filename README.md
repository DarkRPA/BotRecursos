# Bot de Recursos del Gremio

Bot de Discord para coordinar la recolección de materiales del gremio: checklist de materiales
necesarios, registro de aportaciones de cada miembro e informes de participación.

Plan completo y estado del proyecto: [docs/PLAN_DE_RUTA.md](docs/PLAN_DE_RUTA.md).

## Requisitos

- Python 3.14
- [uv](https://docs.astral.sh/uv/) (recomendado) o `pip` + `venv`

## 1. Crear la aplicación en Discord

1. Entra en el [Discord Developer Portal](https://discord.com/developers/applications) → **New Application**.
2. Pestaña **Bot** → **Reset Token** y copia el token (solo se muestra una vez).
   No hace falta activar ningún *Privileged Gateway Intent*.
3. Pestaña **OAuth2 → URL Generator**:
   - Scopes: `bot`, `applications.commands`
   - Permisos: `View Channels`, `Send Messages`, `Embed Links`, `Attach Files`, `Read Message History`
4. Abre la URL generada e invita al bot a tu servidor de pruebas.

## 2. Configuración

```bash
cp .env.example .env
```

Edita `.env` y rellena como mínimo `DISCORD_TOKEN`. Para desarrollo, rellena también `DEV_GUILD_ID`
(clic derecho sobre el servidor → *Copiar ID del servidor*, con el modo desarrollador de Discord activado)
para que los comandos aparezcan al instante.

> El fichero `.env` contiene secretos y está excluido de Git. Nunca lo subas al repositorio.

## 3. Instalación y ejecución

```bash
uv sync
```

```bash
uv run python -m guild_resources_bot
```

Comprueba en Discord que `/ping` responde.

Al arrancar, el bot crea la base de datos (si no existe), aplica las migraciones pendientes
(con copia de seguridad previa si ya hay datos) y sincroniza los comandos.

## 4. Uso en Discord

### Flujo típico

1. Un gestor escribe `/objetivo crear` y rellena el formulario: nombre, descripción, color de la barra total
   y, si quiere, la lista de materiales de golpe (uno por línea):
   ```
   Madera: 5000
   Piedra: 2000
   Lingote T4: 300
   ```
2. Se abre el **asistente** (un mensaje que solo ve el gestor) con la vista previa del panel y botones para
   ➕ añadir material, 📋 añadir varios, ✏️ cambiar cantidad, 🗑️ quitar, 🎨 color, 📌 publicar y 🔒 cerrar.
   Cada material recibe automáticamente un color distinto; con 🎨 se puede cambiar el de cualquier barra.
3. Con **📌 Publicar panel** se elige el canal en un menú y el panel aparece allí.
4. Para volver a configurarlo: botón **⚙️ Gestionar** del panel o `/objetivo gestionar`.
5. Los miembros pulsan **📦 Aportar** en el panel, eligen el material y escriben la cantidad.
   El panel se actualiza solo y avisa cuando se completa un material o el objetivo entero.
6. Consulta quién ha aportado: botón **📊 Participación** o `/informe participacion`.

### Comandos

| Comando | Quién | Qué hace |
|---|---|---|
| `/objetivo crear` · `/objetivo gestionar` (o botón ⚙️ del panel) | Gestores | Crear y configurar objetivos con el asistente |
| `/objetivo lista` · `/objetivo ver` | Todos | Consultar objetivos |
| `/aportar` | Aportadores | Registrar una aportación sin usar el panel |
| `/aportacion deshacer` | Aportadores | Deshacer la propia última aportación (15 min por defecto) |
| `/aportacion anular` | Gestores | Anular cualquier aportación indicando el motivo |
| `/aportacion historial` | Todos | Ver aportaciones con su número `#` |
| `/informe participacion` · `material` · `ranking` | Todos | Listados de participación (privados o públicos) |
| `/informe exportar` | Gestores | CSV con todas las aportaciones, incluidas las anuladas |
| `/config ver` · `rol-gestor` · `rol-aportador` | «Gestionar servidor» | Elegir roles |
| `/backup` | Gestores | Copia de seguridad inmediata en el servidor del bot |

Son gestores quienes tienen el permiso «Gestionar servidor» o el rol configurado con `/config rol-gestor`.
Si no se configura `/config rol-aportador`, cualquier miembro puede aportar.

## 5. Datos y copias de seguridad

- Al quitar un material desde el asistente se retira del panel, pero sus aportaciones se conservan.
- Ningún dato se borra: las aportaciones erróneas se **anulan** (quedan en el historial y en el CSV).
- Copia diaria automática a las 04:00 UTC en `BACKUP_DIRECTORY` y copia previa a cada migración.
- **Restaurar una copia**: detén el bot, guarda aparte el fichero actual (`DATABASE_PATH`, junto con sus
  ficheros `-wal` y `-shm` si existen), copia el fichero de la copia elegida en `DATABASE_PATH` y arranca el bot.

### Aplicar migraciones (actualizar la base de datos)

El bot aplica las migraciones pendientes al arrancar. Para hacerlo por separado (por ejemplo, en el servidor
de producción antes de arrancar una versión nueva), con el bot **parado**:

```bash
uv run python scripts/apply_migrations.py
```

Hace una copia `pre_vNNNN` en `BACKUP_DIRECTORY`, aplica cada migración en una transacción y comprueba que
ninguna tabla pierde filas.

## Desarrollo

```bash
uv run pytest
```

```bash
uv run ruff check src tests scripts
```

```bash
uv run mypy
```

Prueba de arranque real contra Discord, que termina sola y no deja el bot conectado. Inicia sesión,
migra la base de datos, carga los módulos y sincroniza los comandos. Con las variables indicadas usa
una base de datos temporal y no toca la de desarrollo:

```bash
DATABASE_PATH=/tmp/smoke/bot.db BACKUP_DIRECTORY=/tmp/smoke/backups uv run python scripts/smoke_check.py
```

### Normas de código

- Código legible y autodescriptivo, con docstrings en funciones y clases.
- Prohibido el uso de funciones `lambda`.
- Ningún cambio en la base de datos sin migración versionada y copia de seguridad previa
  (ver §4 del plan de ruta).
