# Mystery Trip — a mystery day trip around Daejeon

Mystery Trip sends travellers on a day trip without telling them where they are going.
The app shows only a few keyword tags for the next stop. The place name and an optional mission open once you arrive.
Every trip goes to one of 25 population-decline areas. You choose where to start and where to end the day, there or in
26 other cities and counties. Both are in Daejeon unless you change them.
Every course uses public transport only. No car is needed.
The places come from a pool the team built from official sources. An AI puts courses together from that pool, and
rule code checks each course before the user sees it.

**Why (AI for Social Good).** Mystery Trip sends day trippers to smaller towns instead of the usual big cities.
It only makes courses in 25 population-decline areas designated by the Ministry of the Interior and Safety
([list in force since 2026-10-20](https://www.mois.go.kr/frt/sub/a06/b06/populationDecline/screen.do)):

- **Chungnam:** Gongju, Buyeo, Nonsan, Geumsan, Boryeong, Yesan, Seocheon
- **Chungbuk:** Okcheon, Yeongdong, Jecheon, Danyang
- **Jeonbuk:** Muju, Gimje, Jeongeup, Namwon, Imsil
- **Jeonnam:** Jangseong, Gokseong, Gurye
- **Gyeongbuk and Gyeongnam:** Andong, Yeongju, Cheongdo, Miryang, Haman, Tongyeong

A day can also start or end in 26 other cities, from Seoul and Incheon to Busan, Daegu, Gwangju and Yeosu, but no
course goes there. From an address outside the list, the app names the three nearest places to start from. Daejeon is the transport hub: when no bus or train runs straight
between two regions, the trip changes there. Before it builds a course, the server checks which regions can be visited and left again that day.
Hiding the destination lets the app suggest towns that travellers
might not pick on their own. Every course is built for buses and trains, so people without a car can join too.

> Team 태태소 (ForgeHacks, December 2026): 임소영 (AI / agent), 이태희 (backend, API, data, deploy), 민태홍 (Android app, UX, demo).
> This README is being filled in. Sections marked **TODO** are waiting for their owner.

## Links

| What | Where |
|---|---|
| Live API server | https://mystery-trip-api.onrender.com (health check: `/health`) |
| API docs (FastAPI, no login) | https://mystery-trip-api.onrender.com/docs |
| API contract (source of truth) | [`packages/contracts/openapi.yaml`](packages/contracts/openapi.yaml) |
| Architecture diagram | [below](#architecture) |
| Android APK | **TODO** (C) |
| Screenshots | [below](#app-screens-and-flow) |
| Demo video | **TODO** (C) |

The server runs on Render's free plan. It goes to sleep after 15 minutes without requests, so the first request after
that can take about a minute.

## What it does

1. **Input.** The user enters the party size, budget per person, date, the earliest leaving time, the latest return
   time, the pace (5, 4 or 3 places) and how much to reveal (FULL, PARTIAL or RANDOM).
2. **Three course cards.** The server picks the regions, lists the places that are open that day, and lets the AI build
   courses from them. The three cards may share one region, split two and one, or each go to a different region. The
   validator checks every course. A card shows the cost (fares and admission fees) and the time
   you must leave the last place to catch your bus home.
3. **The trip.** Only the next stop's keyword tags and its position are shown. You arrive either by tapping
   "I'm here" or by GPS (within 100 m, which comes from `rules.json`). Then the name and a mission appear. Every
   mission can be skipped. The full course opens at the end, or once it is time to head home.

### App screens and flow

The Android app is in Korean and English, and the language can be switched on the first screen. These screens come from
one Partial reveal trip to Muju, made by the live server.

| 1. Your trip | 2. Three hats | 3. The course |
|---|---|---|
| <img src="docs/screenshots/1-form.png" width="220" alt="Form with the starting point, date, hours, how much to reveal, people and budget"> | <img src="docs/screenshots/2-hats.png" width="220" alt="Three hats, one for each course"> | <img src="docs/screenshots/3-course.png" width="220" alt="Course card with region, kinds of places, time, transport cost and rides"> |
| Choose where to start and end the day, the date and hours, how much to reveal, the people, the transport budget and the pace. | Each hat holds one checked course. Open all three before you choose, or draw again. | See the region, the kinds of places, the time, the transport cost and the rides, but not the place names. |

| 4. On the way | 5. Guidance | 6. Arrived |
|---|---|---|
| <img src="docs/screenshots/4-on-the-way.png" width="220" alt="Map with a red pin, keyword tags and the way to the second place"> | <img src="docs/screenshots/5-guidance.png" width="220" alt="Map turned towards the way ahead, with the next step on top"> | <img src="docs/screenshots/6-arrived.png" width="220" alt="A photo and the name of the place, with optional missions and a stamp"> |
| The next place is only a red pin, a few keyword tags and the way there. | Turn-by-turn directions on screen and aloud. The map turns so that the way ahead points up. | The name and a photo open, with missions you can do for a stamp or skip. |

| 7. Change the plan | 8. The way home | 9. Trip complete |
|---|---|---|
| <img src="docs/screenshots/7-change-the-plan.png" width="220" alt="Chat where the AI understood a request and the app proposes a new secret place"> | <img src="docs/screenshots/8-way-home.png" width="220" alt="When to leave the last place and the ride home"> | <img src="docs/screenshots/9-complete.png" width="220" alt="The places of the day on a map, with stamps and a badge"> |
| Tell the AI what you would like instead. The new place stays secret, and nothing changes until you agree. | When to leave the last place, and which ride takes you home. | Every place of the day, your stamps and a badge for the region. |

Good to know:

- **Start and end anywhere we cover.** Search for a place or an address, use your current location, or choose just a
  region from the list. The day can end somewhere other than where it began.
- **How much to reveal.** Full reveal shows every place name from the start. Partial reveal shows the region and the kinds of
  places. All random shows only the region.
- **Nothing leaks early.** The server does not send the name of a hidden place before you arrive, so the app cannot show it.
  The trip map also hides shop names, so they cannot give the place away.
- **Tickets.** Before the first place, the app lists the rides worth booking, there and back, with a button to the
  official booking site. When a ticket may not be sold online, it says to buy it at the counter.
- **Costs.** The budget covers bus and train fares only. Admission is shown separately, and food is up to you.
- **Arriving.** A place opens by itself when you get close, if you turn location on. You can also just tap "I'm here".
- **Changing your mind.** Once you have reached the first place, you can ask in your own words to swap or drop a place you
  have not visited yet. The server picks the new place from the same pool and checks the rest of the day again.
- **Planning ahead.** You can have more than one trip. The first screen shows today's, and the later ones are in a list by
  date. Swipe a trip to the left to delete it from the phone.
- **Looking back.** Swipe right on the way to the next place to see the places you have already visited. Finished trips
  are kept on the phone, in a calendar on the first screen.
- **The last ride.** The app keeps an eye on the time and tells you when to head home.
- **Privacy.** Your location is only used to find the way and to notice that you have arrived. A mission photo is only
  used to check the mission, and what you write to change the plan is only used to understand it. None of these is stored.

### Build the app

You need Android Studio. From `apps/android`:

```powershell
copy local.properties.example local.properties   # then fill in values; never commit it
.\gradlew.bat assembleDebug testDebugUnitTest lintDebug
```

- The app runs on Android 8.0 or later. The Kakao map needs a phone, or an emulator with Android 11 or later and a
  Google system image.
- Without a server, a debug build answers from the examples in `packages/contracts/examples`. Set `USE_FAKE_API=false` and
  `API_BASE_URL` to use a real one.
- Without `KAKAO_NATIVE_APP_KEY`, the app still runs, with a note in place of the map.
- Signed builds and map key setup are described in [docs/android_build.md](docs/android_build.md) (in Korean).

## Architecture

```mermaid
flowchart LR
  app[Android app<br/>Kotlin + Kakao Map] -->|/api/v1| api[FastAPI server<br/>apps/api]
  api --> filter[Candidate filter<br/>code: open that day, verified places only]
  filter --> gen[Course generator<br/>LLM, apps/api/app/agent]
  gen <-->|tools: list_candidates,<br/>get_travel, validate_plan| tools[Server tools]
  tools --> val[Validator<br/>rule code, no LLM]
  gen --> recheck[Server re-validates<br/>every course]
  recheck -->|pass| cards[3 course cards]
  recheck -->|not enough, or out of time| fallback[Validated example courses,<br/>code-only planner]
  fallback --> cards
  api --> trips[Trip progress<br/>reveal rules, missions]
  api --> db[(Supabase Postgres<br/>place pool, hours, closures,<br/>missions, routes, trips)]
  tools --> transit[Travel time<br/>distance estimate;<br/>TMAP for demo legs]
```

- **Generation engine (A).** An LLM builds a course, but only from place IDs the server hands it. It cannot invent
  places. When validation fails, the engine gets the failure reasons and tries again, up to `max_retries` rounds in
  total.
- **Validation engine (B).** Pure rule code in `apps/api/app/validator`. It checks six things: closed days, opening
  hours and last entry, the return trip (leave at least 30 minutes before the last bus), the budget (public transport
  plus admission), travel legs, and places outside the pool. All numbers come from
  [`packages/contracts/config/rules.json`](packages/contracts/config/rules.json).
- **Server-side checks.** The server validates every AI course a second time. If a region comes up short, it adds
  example courses that pass the same validation (`fallback: true`), then tries another region. If the AI runs out of
  time, example courses and a code-only planner fill the cards, and those are validated too.
- **Hiding.** The server decides what is hidden: a locked step's name and stop are left out of the response entirely.
  This happens in one place, `serialize_public_step` and `serialize_card`.
- **Time.** All dates and times are Asia/Seoul, taken from `app/clock.py` `now_kst()`. `DEMO_DATE` can fix the date
  for demos.

"AI draft → validation failure → re-plan", one real log: **TODO** (A, from the A4 log)

Holdout results (validation pass rate, retries, fallback comparison): **TODO**, numbers will be copied only from
`eval/report.md` (A)

## Server

### Run locally

From the repository root, with Python 3.11:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r apps/api/requirements.txt
.venv\Scripts\python -m pip install -e packages/contracts
copy .env.example .env   # then fill in values; never commit .env
cd apps/api
..\..\.venv\Scripts\python -m uvicorn app.main:app --reload
```

- Open http://127.0.0.1:8000/docs.
- Without `DATABASE_URL`, the server runs on a small fake place list, which is enough to try the API.
- Tests and lint, from the repository root. They need no network and no real database:
  ```powershell
  .venv\Scripts\python -m pytest apps/api -q
  .venv\Scripts\python -m ruff check apps/api scripts eval
  ```

### Endpoints (`/api/v1`)

| Method | Path | What |
|---|---|---|
| GET | `/health` | Server status |
| GET | `/regions` | The 51 regions, which of them are only for starting and ending the day, and whether each of the others has enough verified places to build courses |
| POST | `/courses/generate` | Conditions in, three validated course cards out (60-second limit) |
| POST | `/trips` | Start a trip from a card; returns an 8-character share code |
| GET | `/trips/{code}` | Trip state. Locked steps are hidden |
| POST | `/trips/{code}/steps/{seq}/arrive` | Arrive by button or GPS. The location is checked, never stored |
| POST | `/trips/{code}/steps/{seq}/mission` | Answer, complete or skip a mission. Photo missions accept a jpg or png up to 5 MB, which is judged and then thrown away |
| GET | `/trips/{code}/steps/{seq}/route` | Directions to the open step (Kakao transit and walking routes, fetched per request). There is no name for where it ends and nothing is stored |
| POST | `/trips/{code}/steps/{seq}/route` | The same directions, starting from the phone's current location. The location is sent in the body, used once and never stored |
| POST | `/base-places` | Finds a place to start from or return to, by name, address or current location, and says which region it is in. Nothing is stored |
| POST | `/trips/{code}/departure-route` | Directions from a starting point in the start region (a typed place or the current location) to the first bus or train, or to stop 1 when the course needs no ride. The starting point is never stored |
| POST | `/trips/{code}/return-route` | Directions from where the last bus or train arrives to the chosen return point. The return point is never stored |
| POST | `/trips/{code}/advance` | Skip ahead to the next stop |
| GET | `/trips/{code}/summary` | The whole course, after the trip or once it is time to head home |

Every error has the same shape: `{code, message_ko, message_en, request_id}`. The `X-Request-Id` response header
holds the same ID, so you can find the request in the server log.

### Environment variables (names only)

Values go in a local `.env` (never committed) or in the Render dashboard. [`.env.example`](.env.example) lists them.

| Name | Used by |
|---|---|
| `DATABASE_URL` | Server and data scripts (Supabase session pooler) |
| `LLM_API_KEY`, `LLM_MODEL`, `LLM_MAX_OUTPUT_TOKENS` | Course generator. The model name lives only here, never in code |
| `TMAP_APP_KEY` | Travel times for demo legs |
| `KAKAO_REST_API_KEY` | Directions, the search for a start or return point, and the Kakao place id lookup in `scripts/ingest` |
| `DEMO_DATE`, `DEMO_REGION` | Fix the date and region for demos ([docs/deploy.md](docs/deploy.md)) |
| `ADMIN_TOKEN` | Reserved for admin endpoints |
| `TOUR_API_KEY`, `TOUR_API_SEARCH_URL`, `ODSAY_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Local data import scripts only (`scripts/ingest`) |

The app holds only one key, the Kakao native app key. Deployment steps are in [docs/deploy.md](docs/deploy.md).

### Privacy

- The server never stores the user's location. An arrival check only asks whether you are within the radius, and the
  answer is then discarded.
- Mission photos stay in memory. They are judged and then dropped, never written to disk, the database, logs or
  storage.
- Logs hold the request ID, the route pattern, the status and the error code. They never hold locations, keys or
  share codes.

## Data sources

| Source | What we use | Notes |
|---|---|---|
| Team place pool (the first five regions researched by hand before the contest, the other 14 added during it, mostly from TourAPI) | Places, categories, opening hours, closed days, fees, missions | Every row has `source_url` and `checked_at`. Only places marked 검증완료 (verified) are used in courses |
| TourAPI, Korea Tourism Organization (한국관광공사), via data.go.kr | Coordinates (`mapx`/`mapy`), place overviews, opening hours, closed days and fees for many places, and photos of 209 places (`data/place_photos.csv`, addresses only, each photo looked at before it was added) | The photos are shown only after arrival, with their source. Credited as "TourAPI (한국관광공사)" under KOGL Type 1 (공공누리 제1유형, attribution) |
| Kakao Local API | Only `kakao_place_id` and `place_url` are stored | Names, coordinates and directions from Kakao are never stored. The search for a start or return point is live and its results are dropped. The map is shown live in the app |
| TMAP public transit (SK open API) | Travel times for demo legs | Cached for less than 24 hours. Every other leg uses a distance estimate |
| Kakao Mobility directions (transit and walking) | Directions to the open step, from a starting point to the first bus or train, and from the last one to the return point | Called on the server for each request and never stored. For a hidden stop, its name is never sent and the last stop to get off at is never shown |
| MOLIT nationwide bus stop locations (국토교통부_전국 버스정류장 위치정보, data.go.kr 15067528) | Terminal and station coordinates for Gongju, Cheongju, Ganggyeong, Yeongdong, Muju and Gimje, and the BRT stop in Sejong (`data/terminals.csv`) | Public data. Stop number and collection date are in each row |
| OpenStreetMap | Coordinates for the terminals and stations of the other regions and for the Daejeon departure points, entered by the team (`data/terminals.csv`) | © OpenStreetMap contributors, ODbL |
| Intercity bus booking site (txbus.t-money.co.kr), Korail timetable, Buyeo County website | Bus and train departure times between Daejeon and every other region except Sejong (`db/seed/transit_timetable.json`), and most of those that do not pass through Daejeon (`db/seed/direct_routes.json`) | Entered by the team. Every route has `source_url` and `checked_at` |
| Sejong BRT: Sejong bus information system (bis.sejong.go.kr) and Sejong City Transport Corporation (sctc.kr) | First and last buses, and how often they run | No official ride time is published, so the team timed buses on the live position map on 2026-12-22 |
| Bus timetable site (transportation.asamaru.net) | Ride time from Buyeo to Daejeon (101 minutes) | Not an official value. The note in the data says so |
| Public holidays | Entered by hand (`db/seed/holidays.sql`) | |

## Prepared before the contest vs. built during it

ForgeHacks rules allow code only after 2026-12-21 02:00 KST.

- **Prepared before the contest**
  - Planning: the final plan and meeting decisions, summarized in `docs/spec.md` and `docs/decisions.md`.
  - The place pool for the first five regions (Daejeon, Gongju, Sejong, Buyeo and Cheongju), researched in Notion and
    imported into the database during the contest.
  - Design drafts: `docs/contract_draft.md`, `docs/schema_draft.md`, `docs/rules_defaults.md`,
    `docs/sample_strings.md`, `docs/db_build_plan.md`, `docs/place_refresh_plan.md`.
  - The working rules for people and coding agents: `AGENTS.md`, `CLAUDE.md`, `apps/android/AGENTS.md`, and the
    10 skills in `.claude/skills/`.
  - All of these came in through the first commit (`4aa5392`).
- **Built during the contest (from 2026-12-21 02:00 KST)**
  - All code: `apps/api`, `apps/android`, `packages/contracts` (API contract, config, `agent_io`), `db/migrations`,
    `db/seed`, `scripts`, `eval`, `prompts`, and CI.
  - Place and timetable data for the other 14 regions.
  - The other docs: `docs/deploy.md`, `docs/db_usage.md`, `docs/android_build.md`.
  - The app was written from scratch. Pre-contest app code was used only as a structural reference
    (`docs/decisions.md`, item 7, default option).

## How we built it

Three people each worked with Claude Code sessions, and each person owned their own folders: A owned the agent,
B the API and data, C the Android app. The sessions followed the same `AGENTS.md` and 10 task skills (for example
reveal rules, the validator, the place pool and contract changes).

- **Contract first.** `packages/contracts` (the OpenAPI spec, the shared config and the `agent_io` models) was agreed
  on the first morning. After that, the app, the server and the AI pipeline were built in parallel against it.
- **One prompt, one branch, one pull request.** CI must pass ("api" job) before a merge. Pull requests that
  touch the app or the contract also run the Android tests and a debug build ("app" job).
- **Rules live in code and config.** Numbers come only from config. The validator is plain code. The LLM only puts
  courses together.

More detail on the agent side: **TODO** (A)

## License and credits

Tourism data: TourAPI (한국관광공사), KOGL Type 1. Map: Kakao Map SDK. Project license: **TODO** (to be agreed by the
team).
