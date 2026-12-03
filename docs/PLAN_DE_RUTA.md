# Bot de Recursos del Gremio — Análisis de necesidades y plan de ruta

> Estado: Fases 0–5 implementadas y probadas (2026-12-02) · Pendiente: Fase 6 (CI/CD) y Fase 7 (validación manual en Discord)

---

## 1. Análisis del mensaje original

### 1.1 Necesidades (el "por qué")

| ID  | Necesidad | Origen en el mensaje |
|-----|-----------|----------------------|
| N1  | Coordinar la recolección de materiales para mejorar el gremio dentro del juego. | "necesitamos unos materiales ... para mejorar el gremio" |
| N2  | Saber en todo momento cuánto falta de cada material. | "tener un checklist de cuántos materiales necesito" |
| N3  | Que los miembros puedan registrar sus aportaciones ellos mismos, sin depender de un administrador. | "que la gente se los vaya metiendo, vaya actualizando esa lista" |
| N4  | Reconocer y medir la participación de cada miembro. | "llevar un listado de la participación de cada uno" |
| N5  | Que todo ocurra dentro del servidor de Discord del gremio. | "bot de Discord que funcione en mi servidor" |

### 1.2 Funcionalidades (el "qué")

**F1 — Gestión de objetivos de mejora (administradores)**
- F1.1 Crear un objetivo (ej. "Mejora Sede Nivel 3") con nombre y descripción.
- F1.2 Añadir, editar y eliminar materiales del objetivo con su cantidad requerida.
- F1.3 Cerrar / archivar un objetivo cuando se completa o se cancela.
- F1.4 Poder tener más de un objetivo activo a la vez *(supuesto, ver §2)*.

**F2 — Panel/checklist público (el "estilo encuesta")**
- F2.1 Un mensaje fijo (embed) en un canal que muestra cada material: `aportado / requerido`, barra de progreso y ✅ cuando se completa.
- F2.2 El panel se actualiza automáticamente tras cada aportación o edición.
- F2.3 Progreso global del objetivo (porcentaje total).

**F3 — Registro de aportaciones (miembros)**
- F3.1 Botón "Aportar" en el panel → formulario (modal) con selección de material y cantidad.
- F3.2 Comando slash alternativo: `/aportar material cantidad`.
- F3.3 Validación: cantidad entera positiva, material existente, objetivo abierto.
- F3.4 Confirmación privada (efímera) al usuario con lo registrado.

**F4 — Informes de participación**
- F4.1 Listado por persona: qué materiales y cuántos ha aportado cada miembro.
- F4.2 Ranking de participación del objetivo.
- F4.3 Desglose por material: quién ha aportado a cada material.
- F4.4 Exportación a CSV para archivo externo.

**F5 — Correcciones y auditoría (derivadas de la integridad de datos)**
- F5.1 El usuario puede anular su última aportación (dentro de un margen de tiempo).
- F5.2 Un administrador puede corregir/anular aportaciones de cualquier miembro.
- F5.3 Las aportaciones **nunca se borran físicamente**: se marcan como anuladas, con quién y cuándo. Historial completo.

**F6 — Permisos**
- F6.1 Rol de "Gestor" configurable: crea/edita objetivos y corrige aportaciones.
- F6.2 Cualquier miembro del servidor (o un rol configurable) puede aportar.

### 1.3 Requisitos no funcionales

| ID   | Requisito |
|------|-----------|
| RNF1 | Python 3.14 (disponible en el entorno: 3.14.8). |
| RNF2 | Repositorio Git; flujo de trabajo y despliegue apoyado en GitHub. |
| RNF3 | Token y configuración sensible en `.env`, excluido del repositorio (`.gitignore`) y con un `.env.example` versionado. |
| RNF4 | Integridad de datos como prioridad absoluta: transacciones, sin borrados físicos, copias de seguridad y migraciones versionadas. |
| RNF5 | Código legible y autodescriptivo, sin funciones lambda, con docstrings (normas de `AGENTS.md`). |
| RNF6 | Ningún despliegue a producción por parte del equipo de desarrollo; pruebas solo en entorno de desarrollo (servidor de Discord de pruebas). |

---

## 2. Puntos a confirmar con el cliente

Estas preguntas afectan al diseño; se proponen valores por defecto para no bloquear el avance.

| # | Pregunta | Valor por defecto propuesto |
|---|----------|-----------------------------|
| P1 | ¿Las aportaciones se registran por confianza o deben ser verificadas por un gestor (ej. tras comprobar el banco del gremio)? | Por confianza + capacidad de corrección por gestores. Verificación opcional en fase posterior. |
| P2 | ¿Se permite aportar más de lo requerido? | Sí, se registra el excedente y se muestra aparte (cuenta como participación). |
| P3 | ¿Varios objetivos activos a la vez? | Sí. |
| P4 | ¿Ranking acumulado histórico (todos los objetivos) además del ranking por objetivo? | Sí, ambos. |
| P5 | **Hosting**: GitHub Actions *no* sirve para mantener un bot encendido 24/7 (los jobs tienen un límite de 6 h y el disco es efímero, lo que destruiría la base de datos). ¿Dónde se ejecutará el bot? | ✅ **Resuelto (2026-12-02): servidor propio del cliente.** GitHub aloja el repositorio y ejecuta CI; el despliegue se hace al servidor propio (ver Fase 6). |

> P1–P4 siguen pendientes de confirmación; mientras tanto el desarrollo avanza con los valores por defecto propuestos.

---

## 3. Decisiones técnicas

| Ámbito | Decisión | Motivo |
|--------|----------|--------|
| Librería Discord | `discord.py` 2.x (slash commands, botones, modales, *persistent views*) | Madura, mantenida, soporta todas las interacciones necesarias. |
| Persistencia | SQLite en modo WAL con `aiosqlite` | Sin servidor extra, transaccional, un único fichero fácil de respaldar. Suficiente para el volumen de un gremio. |
| Configuración | `python-dotenv` + clase `Settings` tipada | `.env` separado según requisito. |
| Gestión de dependencias | `pyproject.toml` + `uv` (o `pip` + `venv`) | Reproducible y fijado a Python 3.14. |
| Calidad | `pytest`, `pytest-asyncio`, `ruff`, `mypy` | Tests y estilo comprobados en CI. |
| CI/CD | GitHub Actions | Lint + tests en cada PR; despliegue manual/controlado (ver Fase 6). |

### 3.1 Estructura del proyecto

```
BotRecursosSAOWorld/
├── .env.example            # Plantilla sin secretos (versionada)
├── .env                    # Secretos reales (NO versionado)
├── .gitignore
├── pyproject.toml
├── README.md
├── docs/
│   └── PLAN_DE_RUTA.md
├── scripts/
│   └── smoke_check.py      # Prueba de arranque contra Discord que se cierra sola
├── src/guild_resources_bot/
│   ├── __main__.py         # Punto de entrada
│   ├── settings.py         # Carga y validación del .env
│   ├── bot.py              # Construcción del cliente, migraciones y carga de cogs
│   ├── app_context.py      # Contenedor de servicios
│   ├── database/
│   │   ├── connection.py       # Conexión única con transacciones serializadas
│   │   ├── migration_runner.py
│   │   ├── backup_service.py
│   │   └── migrations/         # 0001_esquema_inicial.sql, ... (dentro del paquete)
│   ├── domain/             # Entidades y cálculos de progreso/participación
│   ├── repositories/       # Acceso a datos (SQL aislado aquí)
│   ├── services/           # Lógica de negocio (validaciones, transacciones, auditoría)
│   └── discord_ui/
│       ├── cogs/               # Comandos slash
│       ├── panel_components.py # Botones persistentes (DynamicItem) y formulario de aportación
│       ├── panel_manager.py    # Publicación/actualización de paneles
│       ├── embeds.py           # Renderizado del checklist y rankings
│       └── ...
└── tests/
```

### 3.2 Modelo de datos (v1)

```
guild_settings   (guild_id PK, manager_role_id, contributor_role_id, created_at)
goals            (id PK, guild_id, name, description, status[OPEN|COMPLETED|CANCELLED],
                  panel_channel_id, panel_message_id, created_by, created_at, closed_at)
goal_materials   (id PK, goal_id FK, material_name, required_quantity,
                  is_removed, created_at, updated_at)            -- borrado lógico
contributions    (id PK, goal_material_id FK, user_id, user_display_name, quantity,
                  created_at, is_voided, voided_by, voided_at, void_reason)  -- nunca DELETE
audit_log        (id PK, guild_id, actor_user_id, action, payload_json, created_at)
schema_migrations(version PK, applied_at, checksum)
```

Reglas de integridad:
- `CHECK (quantity > 0)`, `CHECK (required_quantity > 0)`, claves foráneas activadas (`PRAGMA foreign_keys = ON`).
- Las cantidades aportadas se **calculan** sumando `contributions` no anuladas; nunca se guarda un contador duplicado que pueda desincronizarse.
- Toda escritura dentro de una transacción explícita; el panel de Discord se actualiza **después** del commit (Discord es una vista, la BD es la fuente de verdad).

---

## 4. Plan de migración y protección de datos

Requisito previo obligatorio antes de escribir código (según `AGENTS.md`).

1. **Migraciones versionadas**: ficheros SQL numerados en `src/guild_resources_bot/database/migrations/`. Un `MigrationRunner` aplica en orden las pendientes, registra versión y checksum en `schema_migrations`, y aborta si el checksum de una migración ya aplicada ha cambiado.
2. **Solo migraciones aditivas por defecto**: añadir tablas/columnas. Renombrados o eliminaciones requieren migración en dos pasos (copiar → verificar → retirar en una versión posterior) y aprobación explícita.
3. **Copia de seguridad automática antes de migrar**: `backup_service` usa la API de backup en caliente de SQLite (`sqlite3.Connection.backup`) y guarda `backups/guild_resources_YYYYMMDD_HHMMSS_pre_vNNNN.db`. Si la copia falla, la migración no se ejecuta.
4. **Copias periódicas**: copia diaria a las 04:00 UTC y comando de gestor `/backup`. Por defecto se conservan todas (`BACKUP_RETENTION_COUNT=0`); si se configura retención, solo afecta a las diarias, nunca a las previas a migraciones ni a las manuales. Cada copia se verifica con `integrity_check`.
5. **Verificación post-migración**: `PRAGMA integrity_check` y `PRAGMA foreign_key_check`; si fallan, el bot no arranca y el log indica la copia `pre_v*` a restaurar. La restauración es manual a propósito: el programa nunca sobrescribe el fichero de datos por su cuenta.
6. **Restauración documentada** en el README (procedimiento paso a paso).
7. **Protección en el propio esquema**: triggers que impiden borrar objetivos, materiales, aportaciones y auditoría, modificar la cantidad/autor de una aportación o reactivar una anulada.
8. **La base de datos nunca se versiona en Git** (`*.db` en `.gitignore`) ni vive en almacenamiento efímero.

---

## 5. Plan de ruta por fases

Cada fase termina con un entregable verificable en el **servidor de Discord de desarrollo**.

### Fase 0 — Cimientos del repositorio (≈ 0,5 días) ✅
- `git init`, rama `main` protegida, flujo de ramas `feature/*` + Pull Request.
- `.gitignore` (`.env`, `*.db`, `backups/`, `.venv/`, `__pycache__/`).
- `.env.example` con: `DISCORD_TOKEN`, `DEV_GUILD_ID`, `DATABASE_PATH`, `BACKUP_DIRECTORY`, `LOG_LEVEL`.
- `pyproject.toml` con `requires-python = ">=3.14"` y dependencias.
- README con instrucciones de instalación y creación de la aplicación en el Discord Developer Portal (intents mínimos, permisos del bot, URL de invitación).
- **Entregable**: repositorio en GitHub con estructura base.

### Fase 1 — Esqueleto del bot y configuración (≈ 0,5 días) ✅
- `Settings` que carga y valida el `.env` (error claro si falta el token).
- Bot conectándose, sincronizando comandos slash en el servidor de desarrollo, logging estructurado.
- Comando `/ping` de verificación.
- **Entregable**: bot en línea en el servidor de pruebas.

### Fase 2 — Capa de datos (≈ 1,5 días) ✅
- Conexión SQLite (WAL, foreign keys), `MigrationRunner`, `BackupService`.
- Migración `0001_esquema_inicial.sql` con el modelo de §3.2.
- Repositorios: `GoalRepository`, `MaterialRepository`, `ContributionRepository`, `AuditLogRepository`.
- Tests unitarios con BD temporal (en memoria o fichero en directorio temporal).
- **Entregable**: tests verdes; migración + backup comprobados.

### Fase 3 — Gestión de objetivos (F1, F6) (≈ 1,5 días) ✅
- `/objetivo crear`, `/objetivo material-añadir`, `/objetivo material-editar`, `/objetivo material-quitar`, `/objetivo cerrar`, `/objetivo listar`.
- `/config rol-gestor` y `/config rol-aportador`.
- Autocompletado de nombres de objetivo y material.
- Registro en `audit_log` de cada acción.
- **Entregable**: un gestor puede montar un objetivo completo desde Discord.

### Fase 4 — Panel checklist y aportaciones (F2, F3) (≈ 2 días) ✅
- `/objetivo publicar` crea el embed del checklist en el canal elegido.
- *Persistent View* con botón "Aportar" que sobrevive a reinicios del bot.
- Modal de aportación (selector de material + cantidad) y comando `/aportar`.
- Actualización del panel tras cada cambio, con control de concurrencia (cola/lock por objetivo para evitar ediciones simultáneas del mensaje y límites de la API).
- Marcado ✅ por material y aviso en el canal al completar el objetivo.
- **Entregable**: flujo completo aportar → panel actualizado.

### Fase 5 — Informes y correcciones (F4, F5) (≈ 1,5 días) ✅
- `/participacion objetivo` (por persona), `/participacion material`, `/ranking` (por objetivo e histórico).
- `/exportar` genera un CSV adjunto.
- `/aportacion deshacer` (usuario, margen configurable) y `/aportacion anular` (gestor, con motivo).
- **Entregable**: listado de participación y correcciones auditadas.

### Mejora 5.1 — Asistente de configuración y color de barras ✅ (2026-12-02)
- `/objetivo crear` abre un formulario (nombre, descripción, materiales en bloque, color) y después un asistente
  privado con botones y menús: añadir uno o varios materiales, cambiar cantidades, quitar (con confirmación),
  elegir color, publicar eligiendo canal y cerrar. Botón **⚙️ Gestionar** en el panel y `/objetivo gestionar`.
- Se retiran `/objetivo material-agregar|material-editar|material-quitar|publicar|cerrar` (sustituidos por el asistente).
- Altas en lote atómicas: si un material de la lista falla, no se guarda ninguno (ni el objetivo al crearlo).
- Barras de progreso con cuadrados de color (visibles igual en escritorio y móvil); la franja del panel usa el mismo color.
- **Migración 0002** (aditiva): columna `goals.progress_bar_color` con valor por defecto `GREEN` y CHECK de valores.
  Copia `pre_v0002` automática al aplicarla. Probada sobre una base de datos v1 con datos.

### Mejora 5.2 — Color propio por material ✅ (2026-12-02)
- Cada material tiene su color de barra. Los nuevos reciben automáticamente el primer color libre de la secuencia
  🟩🟦🟧🟪🟨🟥🟫⬜; se puede cambiar en el asistente (🎨 Color → elegir barra → elegir color).
- El color del objetivo queda para la barra total y la franja lateral del panel.
- **Migración 0003** (aditiva): columna `goal_materials.progress_bar_color` con CHECK; a los materiales existentes
  se les asigna color por orden de creación dentro de su objetivo. Solo escribe en la columna nueva.
- `scripts/apply_migrations.py`: aplica migraciones sin arrancar el bot y verifica que ninguna tabla pierde filas.

### Fase 6 — CI/CD con GitHub hacia servidor propio (≈ 1 día)
- Workflow `ci.yml`: en cada push/PR → `ruff`, `mypy`, `pytest` sobre Python 3.14 (runners de GitHub).
- **Ejecución en el servidor**: servicio `systemd` (`guild-resources-bot.service`) con usuario dedicado sin privilegios, reinicio automático y `WorkingDirectory` fijo.
- **Directorios persistentes fuera del código desplegado**: `/var/lib/guild-resources-bot/data` (BD) y `/var/lib/guild-resources-bot/backups`. Un despliegue nunca toca estos directorios.
- **`.env` en el servidor** (`/etc/guild-resources-bot/.env`, permisos `600`), creado una sola vez a mano por el responsable. No pasa por GitHub.
- Workflow `deploy.yml` (manual, `workflow_dispatch`, *environment* `production` con aprobación obligatoria):
  - Recomendado: **GitHub self-hosted runner** instalado en el servidor propio → no hace falta abrir SSH a internet. Requiere que el repositorio sea **privado** (un runner propio en un repo público permite ejecutar código ajeno vía PR).
  - Alternativa: despliegue por SSH con clave guardada en GitHub Secrets.
  - Pasos: copia de seguridad de la BD → actualizar código a la etiqueta/commit aprobado → instalar dependencias en un venv nuevo → reiniciar el servicio → comprobar que arranca; si falla, volver a la versión anterior.
- Copias de seguridad replicadas fuera del servidor (otro disco o almacenamiento externo) para cubrir un fallo de hardware.
- Nota: el equipo de desarrollo no ejecuta el despliegue a producción; se entrega el pipeline listo para que lo lance el responsable.
- **Entregable**: CI verde en cada PR, unidad systemd y pipeline de despliegue documentados.

### Fase 7 — Endurecimiento y documentación (≈ 1 día)
- Manejo de errores homogéneo y mensajes de usuario claros.
- Pruebas manuales guiadas en el servidor de desarrollo (checklist de aceptación).
- Guía de uso para los miembros del gremio y guía de operación (backups, restauración, actualización).
- **Entregable**: versión 1.0 lista para despliegue.

**Estimación total**: ≈ 9–10 días de desarrollo.

---

## 6. Criterios de aceptación (v1.0)

- [ ] Un gestor crea un objetivo con N materiales y lo publica en un canal.
- [ ] Un miembro aporta desde el botón o con `/aportar` y el panel refleja el cambio en segundos.
- [ ] El panel sigue funcionando tras reiniciar el bot.
- [ ] `/participacion` muestra correctamente quién aportó qué y cuánto.
- [ ] Una aportación anulada deja de contar pero sigue visible en el historial y la exportación.
- [ ] Antes de cada migración se genera una copia de seguridad válida.
- [ ] Ningún secreto aparece en el repositorio (`git log -p` limpio de tokens).
- [ ] CI verde en Python 3.14.

## 7. Evolución futura (fuera de alcance v1)

- Verificación de aportaciones por gestor (estado PENDIENTE → CONFIRMADA).
- Plantillas de objetivos reutilizables (mismos materiales por nivel de mejora).
- Recordatorios automáticos de materiales pendientes.
- Panel web de estadísticas.
