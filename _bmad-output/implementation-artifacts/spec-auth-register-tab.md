---
title: 'Auth Register Tab'
type: 'feature'
created: '2026-05-03'
status: 'done'
baseline_commit: '0623345'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The `/register` route and `RegisterPage.tsx` already exist and work, but `LoginPage` has no link or navigation to it — users can't register without knowing the URL directly.

**Approach:** Add Login / Registrarse tabs to the existing login card. Integrate the register form (email + password, RHF+Zod, Supabase signUp) as a second tab inside `LoginPage`. Retire `RegisterPage.tsx` to a redirect so the `/register` URL keeps working.

## Boundaries & Constraints

**Always:**
- Tabs: `defaultValue="login"`; Register tab only visible on `/login` (not shown to already-authenticated users)
- After successful registration: navigate to `"/"` (not `"/savings"`); AuthGuard handles savings-user redirection
- Confirm-email state (when Supabase returns no session after signUp) replaces the tabs with a success screen + "Ir al inicio de sesión" button
- RHF + Zod for the register form (per project-context); login form stays as-is (raw `useState`, no refactor)

**Ask First:**
- If Supabase email confirmation is disabled in the project's Supabase settings (auto-confirm on), the confirmEmail branch is unreachable — acceptable to leave it as dead code

**Never:**
- Do not refactor the login form to RHF+Zod (out of scope)
- Do not add password-confirm field or additional fields to the register form
- No backend changes

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Already authenticated | Any user with active session opens /login | Redirect to "/" (existing behaviour) | — |
| Successful login | Valid credentials → Login tab | Navigate to "/" | toast.error(error.message) on failure |
| Successful registration (email confirm required) | Valid email+password → Register tab | Show confirm-email success screen | — |
| Successful registration (auto-confirm on) | Valid email+password → Register tab | Navigate to "/" | — |
| Duplicate email on register | Email already registered → Register tab | Supabase error shown under form via `setError("root", ...)` | — |
| /register URL visited | Any | `<Navigate to="/login" replace />` | — |

</frozen-after-approval>

## Code Map

- `frontend/src/pages/LoginPage.tsx` — modify: add Tabs (Login | Registrarse), integrate register form logic
- `frontend/src/pages/RegisterPage.tsx` — replace: just `<Navigate to="/login" replace />`

## Tasks & Acceptance

**Execution:**
- [x] `frontend/src/pages/LoginPage.tsx` — add `import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"`; add `import { useForm } from "react-hook-form"`, `import { zodResolver } from "@hookform/resolvers/zod"`, `import { z } from "zod"`; add `import { useNavigate } from "react-router-dom"`; add `import { supabase } from "@/lib/supabase"`; define `registerSchema = z.object({ email: z.string().email(), password: z.string().min(6) })`; add `confirmEmail` boolean state; add `useForm` hook for register; add `onRegisterSubmit` handler (supabase.auth.signUp → navigate("/") on session, setConfirmEmail(true) on email-only flow); wrap card content in `<Tabs defaultValue="login"><TabsList><TabsTrigger value="login">Iniciar sesión</TabsTrigger><TabsTrigger value="register">Registrarse</TabsTrigger></TabsList><TabsContent value="login">…existing form…</TabsContent><TabsContent value="register">…register form…</TabsContent></Tabs>`; when `confirmEmail` is true, skip Tabs and render the confirmation card (same UX as current RegisterPage confirmEmail state)
- [x] `frontend/src/pages/RegisterPage.tsx` — replace entire file content with a component that returns `<Navigate to="/login" replace />`; keep the import of `Navigate` from react-router-dom

**Acceptance Criteria:**
- Given an unauthenticated user on /login, when they click the "Registrarse" tab, then the register form is visible without any page navigation
- Given a user on the register tab submitting valid new credentials, when Supabase requires email confirmation, then the tabs are hidden and a "Revisá tu email" success screen appears
- Given a user navigates directly to /register, when the page loads, then they are redirected to /login
- Given a logged-in user, when they open /login, then they are immediately redirected to "/"

## Design Notes

**Confirm-email screen:** when `confirmEmail === true`, render the card without `<Tabs>` — just the `CardHeader` (icon + "Revisá tu email" title + explanation text) and a `<Button variant="outline">` that resets `confirmEmail` to false (returning to the login tab) instead of navigating to `/login` (since we're already on that page).

**Register form markup** (inside `TabsContent value="register"`):
```tsx
<form onSubmit={handleSubmit(onRegisterSubmit)} className="space-y-4">
  <div className="space-y-2">
    <Label htmlFor="reg-email">Email</Label>
    <Input id="reg-email" type="email" placeholder="tu@email.com" {...registerField("email")} />
    {errors.email && <p className="text-sm text-destructive">{errors.email.message}</p>}
  </div>
  <div className="space-y-2">
    <Label htmlFor="reg-password">Contraseña</Label>
    <Input id="reg-password" type="password" {...registerField("password")} />
    {errors.password && <p className="text-sm text-destructive">{errors.password.message}</p>}
  </div>
  {errors.root && <p className="text-sm text-destructive">{errors.root.message}</p>}
  <Button type="submit" className="w-full" disabled={isSubmitting}>
    {isSubmitting ? "Registrando..." : "Registrarse"}
  </Button>
</form>
```
Note: rename `register` from `useForm` destructuring to `registerField` to avoid shadowing the hook variable.

## Verification

**Commands:**
- `cd frontend && npm run build` — expected: zero TypeScript errors

## Suggested Review Order

**Tab integration & auth flow**

- Tabs wrap CardContent; `defaultValue="login"` sets initial tab; both forms coexist in one card
  [`LoginPage.tsx:96`](../../frontend/src/pages/LoginPage.tsx#L96)

- `onRegisterSubmit`: calls signUp → navigates to "/" on session or sets confirmEmail flag
  [`LoginPage.tsx:50`](../../frontend/src/pages/LoginPage.tsx#L50)

- `confirmEmail` guard: early-return before main render replaces Tabs with success card
  [`LoginPage.tsx:66`](../../frontend/src/pages/LoginPage.tsx#L66)

**Register form (RHF + Zod)**

- `registerSchema`: email + password min 6; `type RegisterFormValues` derived from schema
  [`LoginPage.tsx:17`](../../frontend/src/pages/LoginPage.tsx#L17)

- `useForm` destructuring; `register` renamed `registerField` to avoid shadowing
  [`LoginPage.tsx:31`](../../frontend/src/pages/LoginPage.tsx#L31)

- Register form markup inside TabsContent; `errors.root` surfaces Supabase errors inline
  [`LoginPage.tsx:129`](../../frontend/src/pages/LoginPage.tsx#L129)

**Route retirement**

- RegisterPage reduced to redirect stub; keeps `/register` URL working without dead UI
  [`RegisterPage.tsx:4`](../../frontend/src/pages/RegisterPage.tsx#L4)

## Spec Change Log
