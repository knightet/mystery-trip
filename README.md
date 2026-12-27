# Mystery Trip

[![ci](https://github.com/knightet/mystery-trip/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/knightet/mystery-trip/actions/workflows/ci.yml)

**A mystery day trip by bus and train to Korea's shrinking small towns. The AI plans the day, and rule code makes sure it
really works.**

You choose your hours and budget and pick one of three hats. On the way you see only clues and directions. The name of
each place opens when you arrive.

**[Watch the 3-minute demo video](https://www.youtube.com/watch?v=-wv9O_Ql1Do)**

| Pick a hat | Follow the clues | Arrive, and the name opens |
|---|---|---|
| <img src="docs/screenshots/2-hats.png" width="220" alt="Three hats, one for each course"> | <img src="docs/screenshots/4-on-the-way.png" width="220" alt="Map with a red pin, keyword tags and the way to the next place"> | <img src="docs/screenshots/6-arrived.png" width="220" alt="A photo and the name of the place, with optional missions and a stamp"> |

ForgeHacks December 2026, **AI for Social Good** track. Team 태태소: 임소영 (AI and agent), 이태희 (backend, API, data,
deployment), 민태홍 (Android app, UX, demo).

## Links

| What | Where |
|---|---|
| Demo video | [Watch on YouTube](https://www.youtube.com/watch?v=-wv9O_Ql1Do) (3 minutes) |
| Android app (APK) | [Download MysteryTrip-v1.0.apk](https://github.com/knightet/mystery-trip/releases/download/v1.0/MysteryTrip-v1.0.apk) (Android 8.0 or later) · [how to install](https://github.com/knightet/mystery-trip/releases/tag/v1.0) |
| Try it without a phone | [Two minutes in the browser](#try-it-without-a-phone) |
| Live API | [API docs, no login](https://mystery-trip-api.onrender.com/docs) · [health check](https://mystery-trip-api.onrender.com/health) |

The server runs on a free plan and sleeps after 15 minutes without requests. The first request after that can take about
a minute.

## For judges: where to look

| Criterion | What we did | Where to see it |
|---|---|---|
| Real problem and impact | Courses go only to 25 official population-decline areas, without a car | [The problem](#the-problem) |
| Technology and use of AI | The AI proposes from a verified list of places. Rule code checks every course and can refuse it | [How the AI is used](#how-the-ai-is-used) · [`agent/`](apps/api/app/agent) · [`validator/`](apps/api/app/validator) |
| Originality | You choose a hat, not a destination. The server holds back each name until you arrive | [What it does](#what-it-does) |
| Completeness | A Korean and English Android app, a live server and automated tests | [Results](#results-and-limits) · [Try it](#try-it-without-a-phone) |
| Built during the contest | All code was written after the start time | [Before and during the contest](#before-and-during-the-contest) |

## The problem

In Korea, a visitor who stays three hours or more in a day, at least once a month, counts toward a town's "living
population". In the second quarter of 2026, people who stayed in population-decline areas without living there made
35.8% of the card spending of the living population in those areas
([Korea.kr, 2026-10-29](https://www.korea.kr/news/policyNewsView.do?newsId=148974531), in Korean). That figure covers all
such areas in Korea, not only ours.

Without a car, though, a day in a small town is risky. One closed museum or one missed bus can ruin it, so people go
where they always go.

Mystery Trip is for **travellers without a car**. Every course uses public transport only and ends in time for the ride
home. Hiding the destination gives lesser-known towns a fair chance.

<details>
<summary>The 25 areas we send people to</summary>

Designated by the Ministry of the Interior and Safety
([list in force since 2026-10-20](https://www.mois.go.kr/frt/sub/a06/b06/populationDecline/screen.do)):

- **Chungnam:** Gongju, Buyeo, Nonsan, Geumsan, Boryeong, Yesan, Seocheon
- **Chungbuk:** Okcheon, Yeongdong, Jecheon, Danyang
- **Jeonbuk:** Muju, Gimje, Jeongeup, Namwon, Imsil
- **Jeonnam:** Jangseong, Gokseong, Gurye
- **Gyeongbuk and Gyeongnam:** Andong, Yeongju, Cheongdo, Miryang, Haman, Tongyeong

A day can also start or end in 26 other cities and counties, from Seoul and Incheon to Busan, Daegu, Gwangju and Yeosu,
but no course goes there. From an address outside the list, the app names the three nearest places to start from. Daejeon
is the transport hub: when no bus or train runs straight between two regions, the trip changes there. Before it builds a
course, the server checks which regions can be visited and left again that day.

</details>

## What it does

1. **Enter your day.** Date, hours, party size, fare budget, pace, and how much to reveal.
2. **Pick a hat.** Each of the three hats holds a course that has already passed our checks.
3. **Follow the clues.** You see keyword tags and directions to the next stop, but not its name.
4. **Arrive.** Within 100 m, or when you tap "I'm here", the name opens with small missions you can do or skip.
5. **Change your mind.** Type "it's raining, somewhere indoors". The server finds another stop and checks the rest of the
   day again. Nothing changes until you agree.
6. **Get home.** The app tells you when to leave the last place to catch your ride.

<details>
<summary>All nine screens, from one trip to Muju on the live server</summary>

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

</details>

<details>
<summary>More about the app</summary>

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

</details>

## How the AI is used

**The AI proposes. Code decides.**

The app calls an OpenAI model (GPT-6 Luna) through the OpenAI API for the four jobs in the left column.

| The AI | Code |
|---|---|
| Puts courses together, using only place IDs the server hands it | Picks the regions you can reach and leave the same day |
| Writes clues, missions and course titles | Checks every course against six rules and refuses the ones that fail |
| Works out what you mean when you ask to change the plan | Picks the new stop and checks the rest of the day again |
| Judges mission photos, which are then thrown away | Scores quizzes, hides names and puts stops in a shorter order |

The six rules are closed days, opening hours and last entry, the ride home (with a 30-minute margin), the fare budget,
travel time between stops, and no places outside our list.

When a course fails, code first tries a small repair. If that is not enough, the AI gets the reasons and tries again, up
to three rounds in total. The server then checks every course a second time. If the AI takes longer than 20 seconds,
courses built by code and ready-made examples fill the hats, and those pass the same rules.

### A refusal you can check

We put a museum that closes on Mondays into a plan for Monday, 28 December 2026, and ran the server's own code on it.
We did this on purpose. In the app, closed places are removed before the AI sees the list.

```text
PLAN      Literary Museum → Lunch → River cruise → Gungnamji Pond
REFUSED   CLOSED: the Literary Museum is closed on Mon 12/28. Use another place.
REPAIRED  Literary Museum → Subukjeong Pavilion
PASSED    Gungnamji Pond → Subukjeong Pavilion → River cruise → Lunch
```

Names and messages are translated from Korean and shortened. The museum is the Shin Dong-yeop Literary Museum in Buyeo. The code is in [`validator/engine.py`](apps/api/app/validator/engine.py)
and [`agent/repair.py`](apps/api/app/agent/repair.py).

### Architecture

```mermaid
flowchart TB
  app["Android app<br/>Kotlin, Kakao Map"] <--> api["FastAPI server"]
  api --> filter["1. Code picks regions and<br/>places open that day"]
  filter --> ai["2. AI puts courses together"]
  ai --> check{"3. Code checks<br/>six rules"}
  check -->|"fails: repair, or<br/>try again with reasons"| ai
  check -->|passes| again["4. Server checks again"]
  filter -->|"AI is slow or falls short"| backup["Courses built by code<br/>and ready-made examples"]
  backup --> again
  again --> hats["Three hats"]
  api <--> db[("Supabase Postgres<br/>places, timetables, trips")]
```

- **Rules are config.** Limits and margins come from [`rules.json`](packages/contracts/config/rules.json), not from
  the prompt.
- **Names cannot leak.** The server leaves a locked stop's name out of the response, so the app never has it.
- **Prompts are versioned** in [`prompts/`](prompts), and we compared versions on the same test conditions in
  [`eval/report.md`](eval/report.md) (in Korean).

## Results and limits

Counted on 24 December 2026, from our own test runs:

| Result | Number |
|---|---|
| Verified places in the 25 areas, each with a source and the date we checked it | 689 |
| Courses the app planned in population-decline areas, 21 to 24 December | over 1,200 |
| of those, with a local restaurant or café | 100% |
| of those, with three hours or more from the first arrival to the last departure | 90% |
| Automated tests passing (server count updated 27 December) | 1,333 server, 202 app |

The course numbers leave out runs that used ready-made or code-found courses in place of the AI's. They do include
courses that code repaired, and early runs of our code-only planner.

What we cannot claim yet:

- These are **plans, not visits**. We have not measured visitors or spending.
- We completed a full trip in the app on a real phone, but have not travelled a course in person. Most other app testing was on
  an emulator.
- We have no pass rate on held-out conditions. The 20 conditions are written ([`eval/cases.json`](eval/cases.json)) but
  not yet run.
- The nine areas added on 24 December have been tested much less than the others.
- The team entered the bus and train times by hand, so they need regular updates. Most travel times inside a town are
  estimates.

## Try it without a phone

This uses the live server and takes about two minutes. If the first call is slow, the server is waking up.
Right after waking up, the first answer may use ready-made courses. Run it once more to see the AI's own.

1. Open the [API docs](https://mystery-trip-api.onrender.com/docs), choose **POST /api/v1/courses/generate**, then
   **Try it out**. Paste this body and choose **Execute**. The answer usually takes 10 to 25 seconds.

   ```json
   {
     "lang": "en",
     "start_region": "대전",
     "end_region": "대전",
     "trip_date": "2026-12-30",
     "depart_after": "2026-12-30T09:00:00+09:00",
     "return_by": "2026-12-30T20:00:00+09:00",
     "male_count": 1,
     "female_count": 1,
     "budget_per_person": 40000,
     "intensity": "NORMAL",
     "reveal_mode": "PARTIAL"
   }
   ```

   You get three checked courses with the region, the kinds of places, the cost and the rides, but no place names.
   `대전` is Daejeon.

2. Copy the `generation_id` into **POST /api/v1/trips** to start the first course:

   ```json
   { "generation_id": "paste it here", "plan_index": 0, "reveal_mode": "PARTIAL" }
   ```

   Stop 1 has clues and a position but no name. Stops 2 to 4 say only `LOCKED`.

3. Copy the `share_code` into **POST /api/v1/trips/{code}/steps/{seq}/arrive** with `seq` 1 and the body
   `{ "method": "BUTTON" }`. Now the name and the missions open.

This is what we got on 24 December, shortened:

```text
before   tags: Joseon Confucianism, independence movement, lake and river, quiet temple
after    name: Ijidang Historic School · 옥천 이지당
         mission: One photo with a building, gate, or pagoda in frame.
```

## Before and during the contest

ForgeHacks started at 2026-12-21 02:00 KST. All code was written after that.

| Before | During |
|---|---|
| Planning and meeting decisions | All code: app, server, AI pipeline, database, scripts, evaluation, prompts and CI |
| Places and first bus times for the first five regions, researched by hand | Places and timetables for the other 23 regions, and importing everything into the database |
| Design drafts and the working rules for people and coding agents | Deployment and the other docs |

Everything prepared before the contest came in through the first commit (`4aa5392`) or the data import.

<details>
<summary>File by file</summary>

- **Before:** `docs/spec.md`, `docs/decisions.md`, `docs/contract_draft.md`, `docs/schema_draft.md`,
  `docs/rules_defaults.md`, `docs/sample_strings.md`, `docs/db_build_plan.md`, `docs/place_refresh_plan.md`, `AGENTS.md`,
  `CLAUDE.md`, `apps/android/AGENTS.md` and the 10 skills in `.claude/skills/`. Several of these were updated during the
  contest. The first five regions were Daejeon, Gongju, Sejong, Buyeo and Cheongju.
- **During:** `apps/api`, `apps/android`, `packages/contracts`, `db`, `scripts`, `eval`, `prompts`, CI, `docs/deploy.md`,
  `docs/db_usage.md` and `docs/android_build.md`.
- The app was written from scratch. Pre-contest app code was used only as a structural reference (`docs/decisions.md`,
  item 7).

</details>

## How we worked

Each of the three of us worked with Claude Code sessions and owned separate folders: the agent, the API and data, and the
Android app. All sessions followed the same [`AGENTS.md`](AGENTS.md) and 10 task skills in
[`.claude/skills`](.claude/skills).

- **Contract first.** We agreed on the API contract on the first morning, then built the app, the server and the AI
  pipeline in parallel against it.
- **Small pull requests.** Changes go through [pull requests](https://github.com/knightet/mystery-trip/pulls?q=is%3Apr+is%3Amerged),
  and CI checks each one. Those that touch the app or the contract also run the Android tests and a debug build.

## Find your way around

Most documents in `docs/` are in Korean.

| Folder | What is inside |
|---|---|
| [`apps/android`](apps/android) | Android app (Kotlin, Kakao Map) |
| [`apps/api`](apps/api) | FastAPI server: [`agent/`](apps/api/app/agent) for the AI, [`validator/`](apps/api/app/validator) for the rules |
| [`packages/contracts`](packages/contracts) | [API contract](packages/contracts/openapi.yaml), shared models and config |
| [`prompts`](prompts), [`eval`](eval) | Versioned prompts, test conditions and results |
| [`db`](db), [`data`](data), [`scripts`](scripts) | Database schema, place and timetable data, import and check scripts |
| [`docs`](docs) | Specification, decisions, deployment |

## Run it yourself

<details>
<summary>Server</summary>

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

</details>

<details>
<summary>Android app</summary>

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

</details>

<details>
<summary>Endpoints (<code>/api/v1</code>)</summary>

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
| POST | `/trips/{code}/chat` | Ask in your own words to swap or drop a stop. Returns a proposal; nothing changes yet |
| POST | `/trips/{code}/changes/{change_id}/apply` | Accept that proposal |
| GET | `/trips/{code}/summary` | The whole course, after the trip or once it is time to head home |

Every error has the same shape: `{code, message_ko, message_en, request_id}`. The `X-Request-Id` response header
holds the same ID, so you can find the request in the server log.

</details>

<details>
<summary>Environment variables (names only)</summary>

Values go in a local `.env` (never committed) or in the Render dashboard. [`.env.example`](.env.example) lists them.

| Name | Used by |
|---|---|
| `DATABASE_URL` | Server and data scripts (Supabase session pooler) |
| `LLM_API_KEY`, `LLM_MODEL`, `LLM_MAX_OUTPUT_TOKENS` | Course generator. The model name lives only here, never in code |
| `TMAP_APP_KEY` | Optional: travel times for demo legs. Not used so far |
| `KAKAO_REST_API_KEY` | Directions, the search for a start or return point, and the Kakao place id lookup in `scripts/ingest` |
| `TRIP_CHAT` | Turns on changing the plan by chat |
| `DEMO_DATE`, `DEMO_REGION` | Fix the date and region for demos ([docs/deploy.md](docs/deploy.md)) |
| `ADMIN_TOKEN` | Reserved for admin endpoints |
| `TOUR_API_KEY`, `TOUR_API_SEARCH_URL`, `ODSAY_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Local data import scripts only (`scripts/ingest`) |

The app holds only one key, the Kakao native app key. Deployment steps are in [docs/deploy.md](docs/deploy.md).

</details>

## Privacy

- The server never stores the user's location. An arrival check only asks whether you are within the radius, and the
  answer is then discarded.
- Mission photos stay in memory. They are judged and then dropped, never written to disk, the database, logs or
  storage.
- Logs hold the request ID, the route pattern, the status and the error code. They never hold locations, keys or
  share codes.

## Data sources and credits

Tourism data and photos: TourAPI (한국관광공사, Korea Tourism Organization), KOGL Type 1. Map: Kakao Map SDK. Some station
coordinates: © OpenStreetMap contributors, ODbL. The app's AI model is from OpenAI.

<details>
<summary>Every source and how we use it</summary>

| Source | What we use | Notes |
|---|---|---|
| Team place pool (the first five regions researched by hand before the contest, the other 23 added during it, mostly from TourAPI) | Places, categories, opening hours, closed days, fees, missions | Every row has `source_url` and `checked_at`. Only places marked 검증완료 (verified) are used in courses |
| TourAPI, Korea Tourism Organization (한국관광공사), via data.go.kr | Coordinates (`mapx`/`mapy`), place overviews, opening hours, closed days and fees for many places, and photos of 346 places (`data/place_photos.csv`, addresses only, each photo looked at before it was added) | The photos are shown only after arrival, with their source. Credited as "TourAPI (한국관광공사)" under KOGL Type 1 (공공누리 제1유형, attribution) |
| Kakao Local API | Only `kakao_place_id` and `place_url` are stored | Names, coordinates and directions from Kakao are never stored. The search for a start or return point is live and its results are dropped. The map is shown live in the app |
| TMAP public transit (SK open API) | Built as an option for demo legs, but not used so far | Inside a town we use local bus times where buses are rare, and distance estimates everywhere else |
| Kakao Mobility directions (transit and walking) | Directions to the open step, from a starting point to the first bus or train, and from the last one to the return point | Called on the server for each request and never stored. For a hidden stop, its name is never sent and the last stop to get off at is never shown |
| MOLIT nationwide bus stop locations (국토교통부_전국 버스정류장 위치정보, data.go.kr 15067528) | Terminal and station coordinates for Gongju, Cheongju, Ganggyeong, Yeongdong, Muju and Gimje, and the BRT stop in Sejong (`data/terminals.csv`) | Public data. Stop number and collection date are in each row |
| OpenStreetMap | Coordinates for the terminals and stations of the other regions and for the Daejeon departure points, entered by the team (`data/terminals.csv`) | © OpenStreetMap contributors, ODbL |
| Intercity bus booking site (txbus.t-money.co.kr), Korail timetable, Buyeo County website | Bus and train departure times between Daejeon and every other region except Sejong (`db/seed/transit_timetable.json`), and most of those that do not pass through Daejeon (`db/seed/direct_routes.json`) | Entered by the team. Every route has `source_url` and `checked_at` |
| Sejong BRT: Sejong bus information system (bis.sejong.go.kr) and Sejong City Transport Corporation (sctc.kr) | First and last buses, and how often they run | No official ride time is published, so the team timed buses on the live position map on 2026-12-22 |
| Bus timetable site (transportation.asamaru.net) | Ride time from Buyeo to Daejeon (101 minutes) | Not an official value. The note in the data says so |
| Public holidays | Entered by hand (`db/seed/holidays.sql`) | |

</details>
