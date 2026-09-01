---
project_name: 'app_gastos'
user_name: 'mati'
date: '2026-05-02'
sections_completed: ['technology_stack', 'language_rules', 'framework_rules', 'quality_rules', 'anti_patterns']
status: 'complete'
rule_count: 38
optimized_for_llm: true
---

# Project Context for AI Agents

_Critical rules and patterns AI agents must follow when implementing code in this project. Focuses on unobvious details agents might otherwise miss._

---

## Technology Stack & Versions

**Frontend**
- React 19.2.4 + React Router DOM 7.14.0 (nested routing via `<Outlet>`)
- TypeScript 5.9.3 — strict mode, target ES2023, moduleResolution: bundler
- Vite 8.0.1 + @vitejs/plugin-react 6.0.1
- Tailwind CSS 4.2.2 via @tailwindcss/vite plugin
- TanStack React Query 5.96.2 (staleTime: 60s default)
- React Hook Form 7.72.1 + Zod 4.3.6 + @hookform/resolvers 5.2.2
- Axios 1.14.0 (custom instance in `src/lib/api.ts`)
- shadcn/ui (Radix UI) — primitives in `src/components/ui/`
- Recharts 3.8.1, Sonner 2.0.7, date-fns 4.1.0, lucide-react 1.7.0
- Path alias: `@/` → `src/`

**Backend**
- FastAPI 0.115.0 + Uvicorn 0.30.6
- Pydantic v2 2.8.2
- python-jose[cryptography] 3.3.0 (JWT via JWKS)
- supabase-py 2.9.1

**Database / Auth**
- Supabase (PostgreSQL + Auth + Row Level Security)
- Service key server-side (`SUPABASE_SERVICE_KEY`); anon key client-side (`VITE_SUPABASE_ANON_KEY`)

---

## Critical Implementation Rules

### Language-Specific Rules

**TypeScript — strict configuration**
- `strict: true` — no implicit `any`
- `noUnusedLocals` + `noUnusedParameters` enforced — every declared variable/param must be used
- `verbatimModuleSyntax: true` — use `import type` for type-only imports
- `erasableSyntaxOnly: true` — do NOT use `enum`; use `as const` objects or union string literals
- Path alias `@/` resolves to `src/` — never use relative `../../` imports
- All shared types in `src/lib/types.ts`; all API fns in `src/lib/api.ts` grouped by resource

**Python — Pydantic v2**
- Use `model_dump()`, NOT `dict()` (deprecated)
- Filter `None` before Supabase: `{k: v for k, v in data.model_dump().items() if v is not None}`
- Convert `date` to `str` before insert: `payload["date"] = str(data.date)`
- Model inheritance: Base → Create → Update → Out
- `Out` models require `model_config = {"from_attributes": True}`

**Python — error handling**
- Raise `HTTPException` from services, not routes
- `404` not-found, `400` business-rule violations, `401` auth errors
- Never re-implement JWT logic — always use `get_current_user()` dependency

### Framework-Specific Rules

**React Query**
- Query keys: `["resource"]` for lists, `["resource", id]` for single items
- After any mutation invalidate: resource + `["accounts"]` + `["dashboard"]` (balance ripple effect)
- Never call API functions directly in components — always via a hook in `src/hooks/`

**React Hook Form + Zod**
- Define Zod schema first, infer TS type with `z.infer<typeof schema>`
- Use `@hookform/resolvers/zod` resolver — no manual `validate` functions
- Form components accept `onSuccess` callback to close dialogs and trigger invalidation

**React Router v7**
- New pages → `src/pages/`, registered as child `<Route>` in the authenticated block in `App.tsx`
- Use `<Navigate to="..." replace />` for redirects

**shadcn/ui**
- Never modify `src/components/ui/` primitives directly — wrap them
- Use `cn()` from `@/lib/utils` for conditional Tailwind class merging
- Dialog pattern: controlled `open` state in parent, form inside `<Dialog>`, close on success

**FastAPI routes**
- Routes are thin: validate params → call service → return result; no business logic in routes
- All routes require `user_id: str = Depends(get_current_user)`
- Router prefix: `/api/<resource>`; register in `backend/app/main.py` via `app.include_router(...)`
- CORS allowed origins hardcoded in `main.py` — add new deployed domains there

### Code Quality & Style Rules

**Naming**
- Pages: `PascalCasePage.tsx` | Hooks: `useResourceAction.ts` | Components: `PascalCase.tsx` grouped by feature
- Backend: snake_case singular — `transaction.py`, `transaction_service.py`, `transactions.py` (route)

**Component structure**
- One component per file; named exports (except `App.tsx` and pages → default export)
- Props typed as `interface`, not `type` unless union/intersection needed
- Tailwind classes only — no inline styles; conditional merging via `cn()`

**Backend service structure**
- One service per resource in `backend/app/services/`
- Every service fn receives `user_id: str` and enforces ownership with `.eq("user_id", user_id)`
- Import Supabase client from `app.config` as `supabase` — never instantiate a new client

**Comments**
- No comments unless the WHY is non-obvious; no docstrings on simple CRUD functions

### Critical Don't-Miss Rules

**Balance consistency — most critical**
- NEVER update `accounts.current_balance` directly
- Always use `adjust_balance(account_id, user_id, delta)` from `account_service.py`
- On UPDATE: revert old effect first (`-delta`), then apply new (`+delta`)
- On DELETE: revert the deleted transaction's effect
- Same pattern for transfers (both `from_account` and `to_account`)

**Auth & ownership**
- Every Supabase query must include `.eq("user_id", user_id)` — RLS is a safety net, not the primary guard
- Validate FKs belong to user before insert (e.g. `get_account(data.account_id, user_id)`)
- Never use the anon key on the backend

**Supabase query patterns**
- `.single()` only when exactly one row is guaranteed — raises on 0 or 2+ rows
- `count="exact"` in `.select()` when pagination total is needed
- Date range from `YYYY-MM`: use `calendar.monthrange()` to compute last day

**Frontend — HTTP client**
- Always use the `http` instance from `src/lib/api.ts` — JWT is attached automatically via interceptor
- Never call `axios.get(...)` directly or set `Authorization` headers manually

**Supabase MCP — direct database access**
- The Supabase MCP is configured in this environment — agents can interact with the database directly via MCP tools (create tables, run migrations, apply SQL, inspect schema, etc.)
- Use `mcp__supabase__execute_sql` for custom SQL and migrations
- Use `mcp__supabase__apply_migration` to apply named migrations
- Use `mcp__supabase__list_tables` to inspect the current schema before making changes
- Always add RLS policies after creating a new table — use `execute_sql` to apply them
- Prefer MCP tools over manual Supabase dashboard steps in agent workflows

**New feature checklist**
1. DB: use Supabase MCP to create table/columns and apply RLS policy
2. Backend: `models/<resource>.py` → `services/<resource>_service.py` → `routes/<resource>.py` → register in `main.py`
3. Frontend: type in `types.ts` → fn in `api.ts` → hook in `hooks/` → component(s) → page → route in `App.tsx`

---

## Usage Guidelines

**For AI Agents:** Read this file before implementing any code. Follow all rules exactly. When in doubt, prefer the more restrictive option.

**For Humans:** Update when stack or patterns change. Remove rules that become obvious over time.

_Last Updated: 2026-05-02_
