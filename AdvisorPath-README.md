# AdvisorPath

A dynamic, profile-matching forecasting platform for college students with focus on CS/STEM
It is a three-agent, database-backed roadmap generator with a real circuit breaker instead of a static form.

## 1. Set up (5 minutes)

```bash
# 1. Install the three packages this needs
pip install -r requirements.txt --break-system-packages

# 2. Copy the env template and add your real Groq key
cp .env.example .env
# open .env and replace your_key_here with your real key from console.groq.com

# 3. Run it
streamlit run app.py
```

That's it — no account to make, no dashboard to configure. The first time
it runs, it creates `advisorpath.db` right next to the code and fills it
with two example schools (Whitman + a generic "Cascade State University")
so you can see the multi-school behavior immediately.

## 2. What's in each file

| File | What it does | Compare to your AI201 project |
|---|---|---|
| `app.py` | The whole UI — onboarding questions, then the dashboard. Run this one. | Your `app.py` |
| `db.py` | Creates and queries the local database (SQLite — built into Python). | Your `embed.py`/local ChromaDB folder, but for structured records instead of embeddings |
| `questions.py` | Decides which onboarding question comes next, based on what's been answered so far. Pure logic, no UI. | — new, but plain functions like the ones you already write |
| `circuit_breaker.py` | Blocks unsafe/off-topic answers; checks the AI's output for made-up links and asks it to fix them. | — new |
| `agents.py` | The three advisor personas, calling Groq. | Your `query.py` (grounded generation — same idea: never let the model answer from outside the data it was actually given) |

Every file except `app.py` was actually run and tested while building this
(you can see the checks yourself — `python3 questions.py` runs a full trace
through the onboarding flow on its own). `app.py` only got a syntax check,
since Streamlit isn't installed in the environment I built this in — but
everything it calls into was already verified separately.

## 3. What's the same as before, just in different tools

- **Three advisors, not one chatbot.** Agent A checks what's unlocked now,
  Agent B finds things to do about it today, Agent C forecasts what opens up
  after. Same as the original design.
- **The AI can't send you a fake link.** Every course or resource it
  mentions has to match something real in `advisorpath.db` — if it makes up
  an id, `agents.py` silently drops that item instead of showing it to you.
  This got its own test (`Test 3` when this was built) proving a made-up
  course id gets thrown away, not displayed.
- **Bad input gets caught before it reaches the AI**, and **bad AI output
  gets a chance to fix itself** before you ever see it — same two-layer
  safety idea as before (`circuit_breaker.py`), just in plain Python.
- **Works for more than one school.** Pick "Cascade State University"
  during onboarding instead of Whitman and Q2 asks about *its* courses, not
  Whitman's — because it's reading from the database, not a hardcoded
  question.

## 4. Making it actually yours

Right now `db.py`'s `seed_if_empty()` function fills in a handful of made-up
courses. To make this real for Whitman:

1. Open `db.py`, find the `seed_if_empty()` function.
2. Replace the `courses` list with Whitman's real catalog (same shape: id,
   institution_id, code, title, description, prerequisites, tags).
3. Replace/add to the `resources` list with real links — this is exactly
   what the CS_Resources data from earlier is for. You don't need the
   Supabase import scripts anymore; just turn each row into a Python tuple
   in this same list.
4. Delete `advisorpath.db` and re-run the app — it'll regenerate with your
   real data.

## 5. Putting this on GitHub

Same idea as before: commit everything except what `.gitignore` already
excludes.

- **Commit:** every `.py` file, `requirements.txt`, `.env.example`,
  `README.md`, `.gitignore`.
- **Never commit:** `.env` (your real key) or `advisorpath.db` (it's just a
  local file that regenerates for anyone who runs the app — like a build
  artifact, not source code).
