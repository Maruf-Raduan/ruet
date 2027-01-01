# Step 5: front end and its API

Can be built in parallel with step 4, in `frontend/` and `backend/app/portal`. Use the frontend-design skill. Officers use it at night under pressure: calm, dense, quick to read. Plain English. Works at 1366 px and on a projector.

## Access, enforced on the server

- Roles: ADMIN and OFFICER (belongs to one bank). Bank status: PENDING, APPROVED, SUSPENDED. Officers of a bank that isn't approved get 403 from every data route.
- Hashed passwords, httpOnly session cookie. The first admin and approved BCB and NEON officers are created from environment variables.
- A bank sees a case if one of its customers or accounts is in it. Of the other bank's side it sees only account id, amount, time and freeze status. Build this as one backend function with tests, and use it in every route.
- Suspending a bank closes its portal only. The AI keeps working.

## Routes

- `POST /api/auth/signup`, `/login`, `/logout`, `GET /api/auth/me`
- Admin: `GET /api/admin/banks`, `POST /api/admin/banks/{id}/approve` and `/suspend`, `GET /api/admin/activity`, `/failures`, `/costs`
- Shared: `GET /api/runs`, `GET /api/cases?run=&status=&flag=`, `GET /api/cases/{id}`, `GET /api/cases/{id}/money-map`, `GET /api/freezes`, `GET /api/documents`
- Bank: `GET, POST, PUT, DELETE /api/notices`, `POST /api/decisions/{id}/corrections`

## Admin pages

Sign in. Banks with status and approve/suspend. Activity across banks and what failed. LLM cost in total and per case.

## Bank pages

1. Sign up, waiting for approval, sign in.
2. Case list: urgent first. Flags: money still moving, temporary freeze ending soon, unsure, failed action.
3. Case page, the most important one. Top: what happened in two sentences, stolen, frozen, lost, outcome, LLM cost as one number. Then the money map. Then a timeline with each step, its time and result. Each decision opens to show reasons for and against, document with the exact passage, evidence and what we were unsure about. Linked cases.
4. Freezes. Documents (read only). Notices (add, replace, remove).

Money map: accounts grouped by bank, arrows with amount and time, frozen part clearly marked, cash-out marked. Show a masked unknown account for a bank that isn't connected.

Officer correction: mark a decision as wrong and say why. Later similar cases retrieve it, use it in the assessment, and show that they used it.

Only real data from our database. Good empty, loading and error states. Refresh live cases every few seconds.
