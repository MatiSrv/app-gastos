---
title: 'Savings Auth & Access Control'
type: 'feature'
created: '2026-05-02'
status: 'done'
baseline_commit: '5155df5a0b590c93be4dd138295d6b1de6727388'
context:
  - '_bmad-output/project-context.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The app is a single-user personal expense tracker. Adding a group savings feature requires new users (friends) who can self-register but must be restricted to the savings section only — never seeing or touching the gastos data.

**Approach:** Introduce a `user_roles` table (`admin` | `savings`). A DB trigger auto-assigns `savings` to every new signup; Mati's existing row is seeded as `admin` via migration. The backend exposes `/api/users/me` so the frontend can fetch the role post-login, then gates routes and disables nav tabs accordingly.

## Boundaries & Constraints

**Always:**
- DB trigger `on_auth_user_created` auto-inserts `savings` role for every new `auth.users` insert
- Admin role for Mati's existing `user_id` is set in the same migration (upsert)
- `get_current_user()` in `backend/app/auth.py` keeps its current signature — returns `user_id: str`
- All existing gastos routes and RLS policies remain unchanged
- Non-admin users: all gastos nav tabs are visible but disabled (`pointer-events-none opacity-40` + lock icon)
- Non-admin users: redirected to `/savings` on any attempt to access a gastos route

**Ask First:**
- If any requirement surfaces to let the admin promote/demote user roles via UI, halt before building it

**Never:**
- Don't add role checks inside existing service layer functions (`transaction_service.py`, etc.)
- Don't create a custom backend registration endpoint — registration goes through `supabase.auth.signUp()` directly; the DB trigger handles the role row
- Don't modify existing RLS policies on `categories`, `accounts`, `transactions`, `transfers`

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| New user registers | email + password form | Account created, role=savings auto-set by trigger, redirected to `/savings` | Show inline form error (invalid email, weak password, already exists) |
| Savings user logs in | valid credentials, role=savings | Session established, redirected to `/savings`, gastos tabs disabled | Standard login error |
| Admin logs in | valid credentials, role=admin | Full app, all tabs enabled, no restrictions | Standard login error |
| Savings user hits `/transactions` directly | authenticated, role=savings | Redirect to `/savings` | N/A |
| Role fetch fails after login | network error on `GET /api/users/me` | Default to `savings` role (safe fallback), log error | No crash; spinner resolves to savings view |

</frozen-after-approval>

## Code Map

- `backend/app/auth.py` — `get_current_user()` lives here; add `get_user_role()` helper and `require_admin()` dependency
- `backend/app/routes/users.py` *(new)* — `GET /api/users/me` handler
- `backend/app/models/user.py` *(new)* — `UserMeOut` Pydantic model
- `backend/app/main.py` — router registration; add users router here
- `frontend/src/hooks/useAuth.ts` — manages session/user state; extend to fetch and expose `role`
- `frontend/src/lib/api.ts` — all API functions; add `getMe()`
- `frontend/src/lib/types.ts` — shared types; add `UserRole`
- `frontend/src/components/layout/Sidebar.tsx` — static `navItems` array (lines 16-22); extend for Aportes + role-based disabling
- `frontend/src/App.tsx` — route tree + `AuthGuard`; add `/register`, `/savings`, role-based redirect

## Tasks & Acceptance

**Execution:**

- [x] `supabase migration: user_roles` — Create `user_roles(id uuid PK, user_id uuid UNIQUE FK auth.users, role text CHECK IN ('admin','savings') DEFAULT 'savings', created_at timestamptz)`. Enable RLS: users can SELECT their own row (service key bypasses for trigger). Create `SECURITY DEFINER` function + `AFTER INSERT ON auth.users` trigger that inserts `(NEW.id, 'savings')`. Insert/upsert Mati's `user_id` with role `'admin'` in the same migration.
- [x] `backend/app/models/user.py` — Add `UserMeOut(user_id: str, role: str)` with `model_config = {"from_attributes": True}`
- [x] `backend/app/auth.py` — Add `get_user_role(user_id: str) -> str` (queries `user_roles`, returns role; raises `HTTPException(404)` if missing). Add `require_admin(user_id: str = Depends(get_current_user))` — calls `get_user_role`, raises `HTTPException(403)` if role != 'admin'. Do NOT apply `require_admin` to any existing routes.
- [x] `backend/app/routes/users.py` — `GET /api/users/me` with `user_id = Depends(get_current_user)`; returns `UserMeOut(user_id=user_id, role=get_user_role(user_id))`
- [x] `backend/app/main.py` — Import and register users router with prefix `/api/users`
- [x] `frontend/src/lib/types.ts` — Add `export type UserRole = 'admin' | 'savings'`
- [x] `frontend/src/lib/api.ts` — Add `getMe(): Promise<{ user_id: string; role: UserRole }>` calling `GET /api/users/me`
- [x] `frontend/src/hooks/useAuth.ts` — After session loads, call `getMe()` and store `role: UserRole` in state. On error, default to `'savings'`. Expose `role` from the hook.
- [x] `frontend/src/pages/RegisterPage.tsx` *(new)* — Email + password form. On submit: `supabase.auth.signUp()`. On success: `navigate('/savings')`. Include a "Ya tenés cuenta? Iniciar sesión" link to `/login`.
- [x] `frontend/src/pages/SavingsPage.tsx` *(new)* — Placeholder page with empty state (icon + "Aportes — próximamente" text). This is the landing page for savings users.
- [x] `frontend/src/components/layout/Sidebar.tsx` — Add Aportes nav item `{ label: 'Aportes', href: '/savings', icon: PiggyBank }` as the first item. Wrap existing gastos `navItems` with a conditional: if `role !== 'admin'`, render with `pointer-events-none opacity-40` classes and a `Lock` icon suffix.
- [x] `frontend/src/App.tsx` — Add `/register` as a public route (alongside `/login`). Add `/savings` as a protected route rendering `SavingsPage`. In `AuthGuard`: after role loads, if `role === 'savings'` and the current path is not `/savings`, redirect to `/savings`.

**Acceptance Criteria:**
- Given a user submits the register form, when signup succeeds, then they land on `/savings` and the DB has a `user_roles` row with `role='savings'`
- Given a savings user views the sidebar, when the page renders, then the Aportes tab is enabled and all gastos tabs are visually disabled (grayed, no hover, lock icon visible)
- Given a savings user types `/transactions` in the address bar, when the route resolves, then they are immediately redirected to `/savings`
- Given the admin logs in, when the app loads, then all nav items are fully interactive with no role-based restrictions
- Given Mati's existing account, when he logs in after the migration runs, then `GET /api/users/me` returns `role: 'admin'`

## Design Notes

- Role is fetched from the backend (not decoded from the JWT) so it can be changed in the DB without forcing token refresh.
- The `SECURITY DEFINER` on the trigger function is required — it needs to bypass RLS to insert the `user_roles` row for the new user who doesn't yet have a session.
- `require_admin()` is intentionally built but not wired to existing routes. It will be used in Goal B for savings-admin-only endpoints (loading TNA, marking fund entries).
- For the disabled tab visual: use `cn()` from `@/lib/utils` to conditionally merge the `pointer-events-none opacity-40` classes. Do not conditionally unmount the tab elements — they must remain in the DOM as visible but inaccessible.

## Verification

**Commands:**
- `cd frontend && npm run build` — expected: zero TypeScript errors, zero unused variable warnings
- `cd frontend && npm run lint` — expected: no ESLint errors

**Manual checks:**
- Register a new user → lands on `/savings`, `user_roles` row has `role='savings'`
- Log in as new user → sidebar shows gastos tabs grayed with lock icon, Aportes tab is active
- Log in as admin (Mati) → full app works, no restrictions
- New user navigates to `http://localhost:5173/transactions` → redirected to `/savings`

## Suggested Review Order

**Auth context & race-condition fix**

- Single shared context; `onAuthStateChange` sets `loading=true` before role fetch — eliminates redirect race.
  [`useAuth.ts:1`](../../frontend/src/hooks/useAuth.ts#L1)

- `AuthProvider` wraps entire app; `useAuth()` throws if called outside — safe guard.
  [`App.tsx:14`](../../frontend/src/App.tsx#L14)

**Route gating & layout**

- `AuthGuard` role check: savings users redirected to `/savings`; `loading` covers role fetch.
  [`App.tsx:20`](../../frontend/src/App.tsx#L20)

- `/savings` nested inside `AppLayout` route — savings users get sidebar + sign-out.
  [`App.tsx:45`](../../frontend/src/App.tsx#L45)

**Navigation & disabled tabs**

- `savingsNavItems` always enabled; `gastosNavItems` get `pointer-events-none opacity-40` + Lock for non-admin.
  [`Sidebar.tsx:11`](../../frontend/src/components/layout/Sidebar.tsx#L11)

**Registration flow**

- `signUp()` result checked: auto-confirm → navigate; email-confirm required → show message (no emoji).
  [`RegisterPage.tsx:40`](../../frontend/src/pages/RegisterPage.tsx#L40)

**Backend role layer**

- `get_user_role` returns `'savings'` as safe default when no row found — no 404 on missing role.
  [`auth.py:64`](../../backend/app/auth.py#L64)

- `GET /api/users/me` thin route — delegates to `get_user_role`.
  [`routes/users.py:1`](../../backend/app/routes/users.py#L1)

**DB migration**

- `user_roles` table, RLS SELECT policy, `SECURITY DEFINER` trigger, admin seed.
  Migration: `create_user_roles` (applied via Supabase MCP)

**Types & API wiring**

- `UserRole` union type; `getMe()` API call.
  [`types.ts:3`](../../frontend/src/lib/types.ts#L3)
  [`api.ts:76`](../../frontend/src/lib/api.ts#L76)
