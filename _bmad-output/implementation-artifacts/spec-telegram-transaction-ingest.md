---
title: 'Telegram Transaction Ingest'
type: 'feature'
created: '2026-09-01'
status: 'done'
context: ['{project-root}/_bmad-output/project-context.md']
baseline_commit: '1182084b69bb1f78a0407203eca3d345090dacdf'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Cargar una transacción exige abrir la web y completar un formulario; la fricción hace que se pierdan gastos.

**Approach:** Un bot de Telegram recibe mensajes en lenguaje natural ("gaste 5000 en verduleria", "13000 bar"), los interpreta con Claude Haiku 4.5, arma la transacción con todos sus campos y —tras confirmación explícita del usuario— la inserta reusando el `transaction_service` existente. La vinculación chat↔usuario se hace con un código de un solo uso; la UI de administración queda diferida (`deferred-work.md`).

## Boundaries & Constraints

**Always:**
- Alta de transacciones vía `transaction_service.create_transaction` únicamente — nunca insertar ni ajustar balances a mano.
- Resolver `user_id` desde `telegram_links.chat_id`. Chat sin vincular → responder cómo vincularse y no llamar a Claude.
- El webhook valida el header `X-Telegram-Bot-Api-Secret-Token` contra `TELEGRAM_WEBHOOK_SECRET`; siempre responde HTTP 200 `{"ok": true}` (aun ante error interno) para evitar reintentos de Telegram; los errores se informan al usuario por chat y se loguean.
- Toda inserción pasa por confirmación con botones inline ✅/❌.
- `type` default `expense`; `date` default hoy en `APP_TIMEZONE` (`America/Argentina/Buenos_Aires`).
- Categoría sin match exacto (case-insensitive) contra las del usuario del `type` correcto → repreguntar con teclado inline; nunca crear categorías ni cuentas.
- Estado entre mensaje y confirmación en la tabla `telegram_pending` (serverless = sin memoria de proceso).

**Ask First:**
- Cambiar el modelo de Claude o el mecanismo de vinculación.
- Multi-moneda, o adjuntar fotos/tickets.
- Exponer el webhook sin verificación de secret.

**Never:**
- Editar/borrar transacciones o hacer transferencias desde el bot (solo alta).
- Long polling / worker aparte — el backend corre en Vercel y usa webhook.
- Guardar el parseo pendiente en memoria del proceso.
- UI de settings en el frontend (diferida) — vinculación por Swagger/curl + `/start`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Alta feliz | Chat vinculado envía "gaste 5000 en verduleria"; existe categoría "Verdulería" (expense) | Bot responde resumen (Egreso $5000 · Verdulería · <cuenta default> · hoy) con botones ✅/❌ y guarda fila `awaiting_confirm` en `telegram_pending` | — |
| Confirmar / cancelar | Usuario toca ✅ (o ❌) sobre un pending `awaiting_confirm` | ✅ → `create_transaction` inserta, se borra el pending, se edita el mensaje a "✅ Cargado", balance ajustado por el service. ❌ → se borra el pending, mensaje "❌ Cancelado" | Pending inexistente/expirado (>1 h) → editar a "Expiró, reenviá el mensaje" |
| Categoría ambigua | "13000 bar"; ningún match confiable | Bot responde "¿Categoría?" con teclado inline de categorías `expense`; pending queda `awaiting_category` | — |
| Elegir categoría | Usuario toca una categoría sobre pending `awaiting_category` | Pending pasa a `awaiting_confirm`; se muestra el resumen con ✅/❌ | — |
| Ingreso | "cobré 50000 de sueldo" | `type=income`; categorías/cuentas filtradas por `income`; mismo flujo de confirmación | — |
| Fecha explícita | "ayer 1200 kiosco" / "gasté 3000 el 3" | `date` = fecha resuelta relativa a hoy AR | Fecha futura o no parseable → hoy |
| Sin monto | "compré cosas en el super" | Bot responde "No detecté el monto, indicá el importe"; no se crea pending | — |
| Chat no vinculado | Mensaje desde un chat sin fila en `telegram_links` | Bot responde instrucción `/start <código>`; no llama a Claude | — |
| `/start <código>` | Código válido y no vencido en `telegram_link_codes` | Upsert en `telegram_links` (chat_id ↔ user_id), se borra el código, bot confirma | Código inválido/vencido → "Código inválido o vencido" |
| Secret inválido | POST al webhook sin el header o con valor distinto | HTTP 200 `{"ok": true}`, sin procesamiento | — |
| Claude falla | La API de Anthropic da error/timeout | Bot responde "No pude procesar el mensaje, probá de nuevo"; sin pending huérfano | Error logueado (uvicorn logger) |

</frozen-after-approval>

## Code Map

- `backend/app/services/transaction_service.py` -- `create_transaction` reusado tal cual para el alta (ya ajusta balance).
- `backend/app/services/account_service.py` -- `list_accounts` / `get_account` para matching y cuenta default.
- `backend/app/services/category_service.py` -- `list_categories` para matching y teclado inline.
- `backend/app/auth.py` -- `get_current_user` para el endpoint autenticado `link-code`.
- `backend/app/config.py` -- agregar `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `ANTHROPIC_API_KEY`, `APP_TIMEZONE`.
- `backend/app/main.py` -- registrar el router nuevo.
- `backend/app/routes/transactions.py` -- patrón de router fino a replicar.
- `supabase/schema.sql` -- estilo de tablas / RLS / trigger `updated_at`.

**Nuevos (esta entrega):**
- `supabase/migrations/telegram_ingest.sql` -- 3 tablas + RLS + índice.
- `backend/app/models/telegram.py` -- `LinkCodeOut`.
- `backend/app/services/nlp_service.py` -- `parse_message` (Claude Haiku, tool forzado).
- `backend/app/services/telegram_service.py` -- wrappers `httpx` de la Bot API.
- `backend/app/services/telegram_ingest_service.py` -- orquestación + helpers puros.
- `backend/app/routes/telegram.py` -- `POST /api/telegram/webhook` y `POST /api/telegram/link-code`.
- `backend/tests/test_telegram_normalization.py` -- tests de helpers.
- `backend/app/config.py`, `backend/app/main.py`, `backend/requirements.txt`, `CLAUDE.md` -- modificados.

## Tasks & Acceptance

**Execution:**
- [x] `supabase/migrations/telegram_ingest.sql` -- crea `telegram_link_codes`, `telegram_links`, `telegram_pending` con RLS `auth.uid() = user_id` FOR ALL e índice en `telegram_pending(chat_id)`. `telegram_pending.id` es `TEXT` (token corto app-generado, entra en los 64 bytes de `callback_data`). **Pendiente: aplicar en Supabase** (MCP no autorizado en esta sesión) vía SQL editor o `apply_migration`.
- [x] `backend/requirements.txt` -- agregado `anthropic==0.69.0`, `httpx==0.27.2`, `pytest==9.1.1`. Ver Spec Change Log: `anthropic` NO se pinnea a la última (1.3.0) porque arrastra `httpx2`/`httpcore2`/`h11 0.16` incompatibles con `supabase-py 2.9.1`.
- [x] `backend/app/config.py` -- 4 variables nuevas con `os.environ.get`; `APP_TIMEZONE` default `"America/Argentina/Buenos_Aires"`. `import app.main` sigue funcionando sin ellas.
- [x] `backend/app/models/telegram.py` -- `LinkCodeOut { code: str; expires_at: datetime }`.
- [x] `backend/app/services/nlp_service.py` -- `parse_message(text, categories, accounts, today) -> dict` con SDK `anthropic`, modelo `claude-haiku-4-5-20251001`, tool único forzado (`tool_choice`). Cliente creado lazy dentro de la función; sin efectos secundarios; propaga la excepción si la API falla.
- [x] `backend/app/services/telegram_service.py` -- wrappers `httpx` de la Bot API: `send_message`, `edit_message_text`, `answer_callback_query`.
- [x] `backend/app/services/telegram_ingest_service.py` -- `create_link_code`, `handle_update` (dispatch `message` vs `callback_query`), helpers puros `normalize_amount` / `resolve_date` / `match_category` / `resolve_account`, armado de `TransactionCreate` + `create_transaction` en la confirmación, ciclo de vida de `telegram_pending` (crear, `awaiting_category`→`awaiting_confirm`, borrar, expirar >1 h), canje de `/start <código>`. `callback_data`: `cfm:<id>` / `cxl:<id>` / `cat:<id>:<category_id>`.
- [x] `backend/app/routes/telegram.py` -- `POST /api/telegram/webhook` (sin auth; valida secret header; siempre 200 `{"ok": true}`) y `POST /api/telegram/link-code` (`Depends(get_current_user)`).
- [x] `backend/app/main.py` -- `app.include_router(telegram.router)`.
- [x] `backend/tests/test_telegram_normalization.py` -- 16 tests de helpers puros (`normalize_amount`, `resolve_date`, `match_category`, `resolve_account`). Pasan.
- [x] `CLAUDE.md` -- documentadas `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `ANTHROPIC_API_KEY`, `APP_TIMEZONE` en la sección env vars del backend.

**Acceptance Criteria:**
- Given un chat vinculado y la categoría "Verdulería" (expense), when el usuario envía "gaste 5000 en verduleria" y toca ✅, then se crea una transacción `expense` de 5000 con esa categoría, la cuenta por defecto y fecha de hoy, y `accounts.current_balance` baja 5000.
- Given un mensaje sin categoría con match, when el usuario elige una del teclado inline y confirma, then la transacción se inserta con esa categoría.
- Given un POST al webhook con secret inválido, when se procesa, then responde 200 `{"ok": true}` sin crear pending ni transacción.
- Given un chat no vinculado, when envía cualquier mensaje, then el bot responde cómo vincularse y no invoca a Claude.
- Given la API de Anthropic falla, when llega un mensaje, then el usuario recibe aviso de error y no queda pending huérfano.
- Given `python -c "import app.main"` con las env vars nuevas ausentes, when se ejecuta, then importa sin error.

## Spec Change Log

- **2026-09-01 — `anthropic` pin.** El task pedía "pin a la última estable". La última (`anthropic==1.3.0`) migró a `httpx2` / `httpcore2` y fuerza `h11>=0.16`, lo que rompe `httpcore 1.0.7` (usado por `httpx 0.27.2` → `supabase-py 2.9.1`). Se pinnea `anthropic==0.69.0` (última línea con `httpx<1`), que acepta cualquier string de modelo, incluido `claude-haiku-4-5-20251001`. `httpx==0.27.2` (el que ya trae la stack de supabase).
- **2026-09-01 — `telegram_pending.id` = `TEXT`.** El task lo describía como `uuid default gen_random_uuid()`, pero las Design Notes exigen que el id entre en el `callback_data` (≤64 bytes). Se usa un token corto app-generado (`_token(10)`); la migración ya estaba escrita así.
- **2026-09-01 — helpers de `nlp_service`.** El tool declara `category_name` / `account_name` / `date` como opcionales (se omiten si no hay match) en vez de `string|null`, para evitar los union-types en el JSON schema de la tool. El backend igual revalida el match.
- **2026-09-01 — patches del review (step-04).** Sin hallazgos `intent_gap` / `bad_spec` (sin loopback). Aplicados como patch:
  - `tzdata` agregado a `requirements.txt` — `ZoneInfo(APP_TIMEZONE)` falla en runtimes sin base tz del sistema.
  - `_confirm_pending` reclama la fila `telegram_pending` con un `DELETE ... WHERE state='awaiting_confirm'` atómico antes de insertar → un doble tap en ✅ no puede crear dos transacciones ni duplicar el ajuste de balance.
  - `_confirm_pending` envuelve el `create_transaction` en try/except (cuenta/categoría borrada entre el mensaje y la confirmación) → edita el mensaje a "No pude cargar la transacción, reenviá el mensaje" en vez de fallar en silencio.
  - `_choose_category` hace el cambio de estado con guard `eq("state","awaiting_category")` (idempotente ante doble tap).
  - `answer_callback_query` pasa a best-effort (try/except) para que un fallo del ACK no aborte la acción cfm/cxl/cat.
  - Defers (no de esta story) → `deferred-work.md`: sweeper de pendings abandonados, `.gitignore` de `__pycache__`, matching de cuentas más flexible.

## Design Notes

- **Vinculación:** `POST /api/telegram/link-code` (autenticado) genera código corto (~8 chars base32), upsert en `telegram_link_codes` con `expires_at = now() + 15 min`. El usuario manda `/start <código>` al bot; el webhook lo canjea (crea `telegram_links`, borra el código). `chat_id` es unique → un chat mapea a un solo usuario. La UI para obtener el código está diferida; por ahora se llama desde Swagger/curl.
- **Estado pendiente:** serverless en Vercel = sin memoria entre invocaciones, por eso `telegram_pending`. `callback_data` ≤ 64 bytes.
- **Prompt a Claude:** system con fecha de hoy (AR) + lista de nombres de categorías (con su `type`) y de cuentas. El tool exige `category_name` ∈ lista o `null`; el backend revalida el match (exacto, case-insensitive) y, si falla, dispara `awaiting_category`.
- **Cuenta default:** `telegram_links.default_account_id`; si es `null`, primera cuenta activa ordenada por nombre (igual criterio que `list_accounts`).
- **Registro del webhook (una vez, manual):** `curl "https://api.telegram.org/bot<TOKEN>/setWebhook" -d url=<BACKEND_URL>/api/telegram/webhook -d secret_token=<TELEGRAM_WEBHOOK_SECRET>`.

## Verification

**Commands:**
- `cd backend && python -m pytest tests/ -q` -- expected: pasan los tests de normalización.
- `cd backend && python -c "import app.main"` -- expected: importa sin error con las env vars nuevas ausentes.

**Manual checks:**
- Vincular vía `POST /api/telegram/link-code` (Swagger) + `/start <código>` al bot → confirma vinculación.
- Enviar "gaste 5000 en verduleria", confirmar, y verificar la transacción en `/transactions` y el balance en `/accounts`.
- Enviar "13000 bar" → aparece el teclado inline de categorías.
- POST manual al webhook sin `X-Telegram-Bot-Api-Secret-Token` → 200 y sin efectos.

## Suggested Review Order

**Punto de entrada — contrato HTTP**

- Webhook sin auth: valida el secret header y SIEMPRE responde 200 `{"ok": true}`; canje de `/start` + link-code autenticado abajo.
  [`telegram.py:16`](../../backend/app/routes/telegram.py#L16)

**Orquestación — dispatch y flujo de mensaje**

- Único try/except que traga errores inesperados (el webhook nunca debe fallar); separa `message` de `callback_query`.
  [`telegram_ingest_service.py:115`](../../backend/app/services/telegram_ingest_service.py#L115)
- Camino feliz: chat no vinculado corta antes de Claude; monto/ cuenta / categoría → pending `awaiting_confirm` o `awaiting_category`.
  [`telegram_ingest_service.py:126`](../../backend/app/services/telegram_ingest_service.py#L126)
- Confirmación: reclamo atómico de la fila (anti doble-tap) + `create_transaction` envuelto (cuenta borrada) — nunca inserta a mano.
  [`telegram_ingest_service.py:251`](../../backend/app/services/telegram_ingest_service.py#L251)
- Elegir categoría: transición de estado con guard idempotente.
  [`telegram_ingest_service.py:295`](../../backend/app/services/telegram_ingest_service.py#L295)
- Canje de `/start <código>`: valida vigencia, limpia links ajenos del chat, upsert por `user_id` preservando `default_account_id`.
  [`telegram_ingest_service.py:219`](../../backend/app/services/telegram_ingest_service.py#L219)

**Interpretación en lenguaje natural**

- Tool único forzado (`tool_choice`), modelo `claude-haiku-4-5-20251001`, cliente lazy; el error de la API se propaga.
  [`nlp_service.py:46`](../../backend/app/services/nlp_service.py#L46)

**Helpers puros (cubiertos por tests)**

- `normalize_amount` — "5k", "13.500", "1.234,50", números; `resolve_date` — default hoy, futura→hoy.
  [`telegram_ingest_service.py:24`](../../backend/app/services/telegram_ingest_service.py#L24)

**Periféricos**

- Migración: 3 tablas + RLS `auth.uid() = user_id` + índice `telegram_pending(chat_id)`. **Aplicar manualmente en Supabase.**
  [`telegram_ingest.sql:8`](../../supabase/migrations/telegram_ingest.sql#L8)
- Wrappers httpx de la Bot API.
  [`telegram_service.py:19`](../../backend/app/services/telegram_service.py#L19)
- Config: 4 env vars nuevas con `os.environ.get` (dev local no se rompe).
  [`config.py:11`](../../backend/app/config.py#L11)
- Router registrado.
  [`main.py:27`](../../backend/app/main.py#L27)
- Tests de helpers.
  [`test_telegram_normalization.py:1`](../../backend/tests/test_telegram_normalization.py#L1)
