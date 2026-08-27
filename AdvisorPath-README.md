# AdvisorPath

A dynamic, profile-matching forecasting platform for college students with focus on CS/STEM
It is a three-agent, database-backed roadmap generator with a real circuit breaker instead of a static form.


## 0. Resrouces that have been used:

CodePath's current structure (verified live, since this changes every term)
is organized into **pathways**, each a sequence of 10-week, no-cost, virtual,
instructor-led courses:

| Pathway | Courses | Fit for AdvisorPath |
|---|---|---|
| **Cybersecurity** | CYB101 (open to *all majors*, no prereq) | Feed this to Agent B for any student who flags `cybersecurity` interest but hasn't taken CS 270 yet — it's the on-ramp before your systems course even opens up. |
| **Web Development** | WEB101 (open to all majors) → WEB102 (React) → WEB103-level (Node/Express/PostgreSQL, full-stack) | Great match ladder for the `web-mobile` interest tag — WEB101 for "none" background, WEB102/103 for students who've already shipped something. |
| **Applied AI Engineering** | AI110 (Foundations) → AI201 (Applications) → AI301 (Capstone) | Includes free Claude + Claude Code access, and a real open-source-contribution component — this is your best Agent B match for `ai-ml` and `devops-systems` students, and a natural **Agent C ("Next Horizon")** citation too, since AI301's capstone is explicitly a downstream unlock. |
| **Technical Interview Prep** | TIP101 → TIP102 | Tag this with *every* interest area — it's the one CodePath track that's relevant regardless of what a student picked in onboarding, so it's a good universal Agent B fallback when nothing else matches closely. |

Practical notes that affect how you seed `resources`:
- WEB101 and CYB101 are the only two tracks open to non-CS majors — worth a
  special tag (e.g. `"open-to-all-majors"`) if you want Agent B to surface
  them for STEM-but-not-CS students.
- Applications run on fixed cycles (they were taking Fall 2026 applications
  with a **spring waitlist** if a cycle is closed) — store an `offered_terms`-
  style field on `resources` too if you want the dashboard to show "applications
  open now" vs. "join the waitlist," the same way `courses.offered_terms` works.
- All of this can change term to term. Treat the four rows already seeded in
  `supabase/schema.sql` as a starting point, and re-verify URLs before demo day
  — that's exactly what the `resources.verified` / `last_checked_at` columns
  are there for.

If your resource document turns out to be something more specific (a CodePath
fellow packet, a specific Whitman chapter's course list, etc.), upload it and
I'll turn it directly into more `resources` seed rows instead of the four
generic ones above.

---

## 1. From zero to running

```bash
# 1. Scaffold-in-place: unzip/copy this folder, then install deps
cd advisorpath
npm install

# 2. Create a free Supabase project at https://supabase.com/dashboard
#    Project Settings → API gives you: Project URL, anon key, service_role key

# 3. Run the schema (Supabase dashboard → SQL Editor → paste the whole file)
#    supabase/schema.sql — this creates courses/resources/student_profiles/
#    roadmap_items, sets Row Level Security, and seeds a handful of Whitman-
#    style CS courses plus the four CodePath tracks above.

# 4. Get an Anthropic API key at https://console.anthropic.com

# 5. Copy the env template and fill in all five values
cp .env.local.example .env.local

# 6. Run it
npm run dev
# open http://localhost:3000
```

Walk the demo yourself once: answer the onboarding questions, watch the
three-lane dashboard populate, click "Claim waypoint" on an item, refresh —
it's still claimed, because it's a real row in Supabase, not client state.

**Before you present:** replace the six seed courses and four seed resources
in `supabase/schema.sql` with Whitman's real CS/STEM catalog and real,
freshly-checked links (CodePath, specific open-source repos your department
points students to, actual internal opportunities). The whole architecture
is designed so that swapping seed data is the *only* thing you need to touch
to make every recommendation real — no code changes required.

---

## 2. How each requirement maps to the code

### 1 — Dynamic Onboarding Engine
`components/onboarding/questionBank.ts` is a **pure function**,
`getNextStep(answered)`, that takes the whole conversation-so-far and returns
the next question or `null`. `OnboardingFlow.tsx` holds that conversation as
a single array (`answered`) and re-derives the current step from it every
render — there's no separate "step index" state to drift out of sync.

- **Q1 (broad):** year + interest areas, `STEP_YEAR` + `STEP_INTERESTS`.
- **Q2 (dynamic):** `getTopInterest()` picks the highest-priority interest the
  student selected, and `BACKGROUND_STEP_BY_INTEREST` branches to a
  CS-270-specific question for cybersecurity, a math/ML question for AI, etc.
- **Q3:** prior project/internship experience, always asked.
- **Q4 (conditional):** only appears if they said "internship" — a real
  example of the question count varying (3 or 4) based on prior answers,
  matching the spec's "3-4 sequential questions."

### 2 — Global Circuit Breaker & Local Error Correction
`lib/circuitBreaker.ts`, used in two places:

- **Input screening** — `screenInput()` runs client-side on every answer as
  it's typed (`OnboardingFlow.tsx`) for instant feedback, *and* again
  server-side in `app/api/onboarding/route.ts` on the full compiled payload,
  since a client-only check can be skipped by hitting the API directly. A
  match on the academic-dishonesty / illegal / prompt-injection pattern sets
  and renders `SAFE_FALLBACK_CARD` instead of continuing the state machine.
- **Output verification + repair loop** — `verifyAgentOutput()` parses each
  agent's raw JSON and flags any string field containing a bare
  `http(s)://` URL, or a `resourceToken` that isn't shaped like
  `[[RESOURCE:id]]`. `lib/agents/orchestrator.ts` calls this after every
  Claude response; on failure it builds a repair prompt with
  `buildRepairPrompt()` and re-calls the model (capped at
  `MAX_REPAIR_PASSES = 2`), falling back to an empty result rather than ever
  showing an unverified item.

### 3 — The Three-Agent Backend
`lib/agents/orchestrator.ts` → `generateRoadmap(profile, studentId)`:

1. `fetchCandidates()` queries Supabase for the *only* courses/resources each
   agent is allowed to cite, filtered by the student's interests.
2. Agent A / B / C (`lib/agents/prompts.ts`) run **in parallel** via
   `Promise.all`, each with a system prompt that hard-bans raw URLs and
   invented ids.
3. Every returned item goes through `resolveAgainstCandidates()` — a second,
   independent check that looks the cited id up in the *exact* candidate list
   that was served to the model. If it doesn't match a real row, the item is
   dropped before insert, no matter what the model printed. **This is the
   actual mechanism that makes link hallucination impossible** — it doesn't
   rely on the model following instructions, it relies on the server
   refusing to trust anything it can't verify against Supabase.
4. Verified rows are inserted into `roadmap_items` with `resolved_url` copied
   straight from `resources.url` — the frontend never renders a URL that
   didn't come from that lookup.

### 4 — Database Schema & Frontend Interface
`supabase/schema.sql` — `courses`, `resources` (the only table allowed to
hold a real URL), `roadmap_items`, `student_profiles`, RLS policies that make
`courses`/`resources` public-read but leave `student_profiles`/
`roadmap_items` with **no anon policy at all** — the browser only ever
reaches them through the API routes using the service-role key, so no
student can query another student's roadmap by guessing a UUID.

Frontend: `app/page.tsx` swaps between `OnboardingFlow` and
`RoadmapDashboard` on one boolean phase flag. The dashboard
(`RoadmapDashboard.tsx` + `LaneColumn.tsx` + `TimelineSpine.tsx`) resolves the
"Timeline, Academic, Professional" lane spec as: **Timeline** is a horizontal
spine summarizing claimed/total progress across the three horizons
(Now Open / Active Contribution / Next Horizon); **Academic** and
**Professional** are the two content lanes, each internally grouped by those
same three horizons — so Agent C's "Next Horizon" forecast shows up as the
final band in *both* lanes rather than needing a fourth column. Clicking
"Claim waypoint" calls `POST /api/roadmap/claim`, which flips `claimed` in
Postgres — refresh the page and it's still there.

The visual identity (`tailwind.config.ts`, `ContourBackground.tsx`) runs on a
topographic trail-map motif — contour lines, "waypoints," "Claim waypoint" —
which ties the AdvisorPath name, Whitman's Walla Walla Valley/Blue Mountains
setting, and the three-horizon roadmap structure into one consistent
signature instead of a generic dashboard look.

---

## 3. Multi-institution model

AdvisorPath isn't Whitman-only anymore. `institutions` is a new table;
`courses` and `student_profiles` are scoped to one via `institution_id`,
while `resources` (CodePath, open-source, etc.) stays global on purpose —
none of that is tied to a single school.

**To add a new school:** insert one row into `institutions`, then add rows to
`courses` tagged with its `institution_id` (prefix course ids with the
school's slug, e.g. `cascade-cs101`, so two schools can each have their own
"CS 101" without colliding). That's it — no code changes. The onboarding
flow fetches the institution list live (`components/onboarding/OnboardingFlow.tsx`),
and Q2's background-check question is generated from *that school's* real
course codes (`questionBank.ts`'s `buildBackgroundStep`), not a hardcoded
one — if a school has nothing tagged for a given interest yet, it degrades
to a generic phrasing instead of naming a course that doesn't exist there.

The seed data now includes two institutions on purpose: Whitman as the
flagship (replace with the real catalog before demo day) and a second,
deliberately generic "Cascade State University" so you can show the same
onboarding flow asking a *different* Q2 for a different school, live.

Two things this pass didn't touch, on purpose — they were separate menu
items: (1) a self-serve CSV→SQL flow for a new school's *own* course catalog
(same pattern as `resources_csv_to_sql.py`, just pointed at `courses`), and
(2) widening `resources.type` to include YouTube-style self-study
alternatives alongside formal courses.

## 4. Suggested next passes (good hackathon-judging talking points)

- **Prereq-aware filtering:** `fetchCandidates()` currently filters courses by
  interest tags only. Add a filter that drops any course whose
  `prerequisites` aren't a subset of `profile.completedCourses` — turns Agent
  A's "Now Open" claim into something mechanically verified, not just
  model-asserted.
- **Auth:** add Supabase Auth and real per-user RLS policies (the schema has
  a comment showing exactly where) so a student's roadmap survives across
  devices without you needing to pass a raw `studentId` around.
- **Freshness checks:** a small cron/Edge Function that periodically HEAD-
  requests every `resources.url` and flips `verified` to `false` on a broken
  link, so the dashboard can visually flag stale opportunities instead of
  silently showing them.