# Pass 3 — Hardcode and fake-data inventory

Scope: `src/` and the API entry points inspected for Passes 0–2. This is a read-only source audit; no source or test files were changed. Each item identifies the hardcoded/default behavior, its effect, and whether that behavior is disclosed to the traveler. Source data's real-world accuracy was not independently checked; where the repository itself marks data unverified, that status is called out explicitly.

## Confirmed inventory

### H1 — Planner data is a small static catalog, with unknown destinations silently replaced by Cairo

**Evidence.** `src/tools/maps.py:11-257` defines `EGYPT_PLACES_DATABASE` in code, with fixed names, USD costs, suggested durations, coordinates, and descriptions for Cairo/Giza, Luxor, Aswan, and Alexandria. `search_local_places` falls back to Cairo when there are no results (`src/tools/maps.py:299-302`). The planner independently falls back to Cairo dining when its selected destination has no restaurants (`src/agents/planner/draft_generator.py:35-43`).

**Trace and effect.** For a destination absent from the catalog (for example, Siwa, Hurghada, or Sharm El Sheikh), the place search returns Cairo entries. The draft keeps the requested destination in its title but builds activities from those Cairo results; there is no warning or destination-mismatch check. The curated values are estimates in code, not fetched or dated prices, hours, or availability.

**Told to user?** No catalog/fallback disclosure is added to the draft. The user sees the requested destination and a cost presented in USD.

### H2 — Travel estimates ignore the requested transport mode

**Evidence.** `calculate_travel_time` accepts `mode` (`src/tools/maps.py:306-309`), but its fixed route table contains one duration/cost per route (`src/tools/maps.py:318-326`) and its generic fallback always returns 25 minutes, 8 km, and USD 5 (`src/tools/maps.py:342-348`). The supplied mode is only copied into the result.

**Trace and effect.** Calling the function for the same origin/destination with driving, walking, bus, or train follows the same route values; an unlisted pair receives the same generic estimate. The itinerary therefore has no mode-specific routing evidence despite its travel-time and transit-cost fields.

**Told to user?** No; costs and durations are shown as itinerary estimates without indicating this fallback.

### H3 — Planner weather is static climate text, not a date-specific forecast, and is discarded

**Evidence.** `src/tools/weather.py:9-64` contains fixed weather values for six destinations. `get_weather_forecast` returns those values for any date, substitutes `"upcoming"` when no date is given, and returns a sunny 28/18°C fallback for unknown destinations (`src/tools/weather.py:67-96`). The draft calls it without a date and assigns the result to `weather` without using it (`src/agents/planner/draft_generator.py:32-33`; the rest of the draft construction does not read `weather`).

**Trace and effect.** No requested travel date or forecast provider affects the returned values, and weather does not change the itinerary or appear in its summary. The function name/docstring describes a forecast, but the output is fixed destination climate text.

**Told to user?** The planner does not show the weather result. It also does not tell the user that weather was omitted from scheduling.

### H4 — Visa answers consume rows explicitly marked unverified

**Evidence.** The visa rules front matter says `verification_status: needs_review`, has an empty `last_verified`, and states the data has not been independently verified (`src/db/visa/visa_rules.md:7-16`). The CSV's first nationality row likewise has an empty `last_verified` and `needs_review` (`src/db/visa/egypt_entry_requirements.csv:1-2`). Yet `load_visa_rows` builds chunks from every row and preserves the status only in metadata (`src/rag/tourist_rag/loader.py:188-207`); the knowledge base indexes every `visa_row` marked as a tourism e-Visa without checking verification status (`src/rag/tourist_rag/kb.py:68-71`). `_visa_row_answer` then says a listed passport is eligible and returns its fee (`src/rag/tourist_rag/answer.py:306-320`).

**Trace and effect.** A nationality lookup reaches a row regardless of its `needs_review` status. The answer-generating text omits that status, so the verifier's context cannot see it; the response asserts eligibility and fees from a row the repository itself says needs review. Some answers do advise the user to confirm on the official portal (`src/rag/tourist_rag/answer.py:327-332`), but they do not disclose the row's unverified status.

**Told to user?** Partially: confirmation is recommended, but the data quality status is not.

### H5 — Generic visa and emergency fallbacks are literal answers, not query- or evidence-derived

**Evidence.** `src/agents/tourist_help/prompts.py:8-34` hardcodes the emergency directory and a full nationwide emergency response. Lines 37-45 hardcode an advisory fallback that includes the e-Visa portal and a blanket six-month passport-validity statement. The repository's visa rules say they are unverified and that document requirements' applicability varies by nationality/category (`src/db/visa/visa_rules.md:11-16, 43-50`).

**Trace and effect.** When a retrieval/verification fallback selects these strings, the emergency response is the same nationwide contact list regardless of specific location, and the visa fallback states a general rule without knowing nationality. The six-month statement is not qualified by the repository's own caveat that exact applicability was not specified. This establishes that the answer is fixed text; it does not independently establish whether any particular phone number or visa statement is currently accurate.

**Told to user?** The emergency text calls the numbers verified/official; the visa fallback points to official sources, but does not state that its own six-month claim is unverified.

### H6 — Validation is satisfied by fabricated schedule and accessibility metadata

**Evidence.** `advanced_repair_node` fills missing schedule times from fixed slot windows, defaults every activity's opening/closing hours to 08:00–22:00, and adds each requested accessibility need to every activity's `accessibility` list (`src/agents/planner/repairs.py:205-220`). The validators then check the stored times against slot/opening-hour fields and requested strings against that list (`src/agents/planner/temporal_validator.py:26-64, 67-90`).

**Trace and effect.** For an activity with no venue hours or access data, repair writes plausible-looking values instead of looking them up. The next validation pass checks those newly written values, so it can pass without confirming actual opening hours or accessibility. The fixed slot endpoints also stand in for activity duration and actual start/end times.

**Told to user?** No; the resulting itinerary presents the metadata as if it describes the venue.

### H7 — Budget repair substitutes a four-item fixed list and alters route facts to clear checks

**Evidence.** `src/agents/planner/repairs.py:11-53` hardcodes four budget alternatives, with fixed USD prices and travel estimates, all Cairo-specific. `repair_budget_violations` only swaps activities costing at least USD 12, and only while alternatives remain (`src/agents/planner/repairs.py:74-91`). `repair_logistics_violations` changes any leg over 60 minutes to 30 minutes and USD 5 (`src/agents/planner/repairs.py:101-116`).

**Trace and effect.** An over-budget itinerary can receive a Cairo attraction even for another destination; remaining expensive activities are untouched after the four alternatives are exhausted. An overlong leg is made shorter by rewriting its estimate, not by finding a feasible route. The next validator checks the modified estimates.

**Told to user?** The repair message says the itinerary was optimized and reports a new estimated cost; it does not identify substituted Cairo data or an overwritten travel estimate (`src/agents/planner/repairs.py:151-160`).

### H8 — The planner's quality evaluator grades validator passage, not itinerary quality

**Evidence.** The graph enters evaluation only when `is_advanced_valid` is true (`src/agents/planner/graph.py:30-35, 69-73`). The evaluator computes 100 points whenever its supplied error list is empty and labels any score at least 70 “Good” (`src/agents/planner/evaluator.py:10-16`). The evaluation node passes `advanced_errors` and marks a Good plan status `"approved"` (`src/agents/planner/evaluator.py:23-38`).

**Trace and effect.** On the graph's normal evaluation path, strict advanced validation has already found no errors, so evaluation receives an empty list and returns 100/Good without measuring itinerary quality, user preference fit, or data provenance. This also labels the plan `"approved"` before the separate human-approval step.

**Told to user?** Yes, but misleadingly: the user is told the plan passed a final quality evaluation and is ready for execution, though the score is effectively the absence of validator errors.

### H9 — Missing input is filled with inconsistent destinations, durations, and budgets

**Evidence.** `update_session_preferences` assigns Cairo when destination is absent (`src/agents/feedback/profiling.py:120-133`). Its extraction uses an ordered list and substring checks for destinations, and maps any occurrence of `"week"`—including `"weekend"`—to seven days (`src/agents/feedback/profiling.py:25-43`). It assigns USD 250 for the bare word “budget” and USD 1500 for “luxury” (`src/agents/feedback/profiling.py:46-55`). The draft's separate fallback parser picks the first city in a fixed order, defaults to Cairo/3 days/USD 350, and caps durations to 1–14 days (`src/agents/planner/draft_generator.py:158-178`). The Planner API instead defaults to 3 days/USD 500 (`src/api/models.py:7-11`).

**Trace and effect.** Missing destination can be treated as Cairo instead of being asked; “weekend” can become a seven-day trip; a bare budget tier becomes a numeric budget without confirmation. API defaults and graph fallback defaults produce different plans for underspecified requests. Because destination matching is English substring/ordered-list matching, a query mentioning Cairo before Luxor can choose Cairo due to list order, and Arabic-only planning text is not extracted by these English patterns.

**Told to user?** No warning says which values were inferred or defaulted. Output summaries present the selected destination, duration, and USD totals as ordinary plan values.

### H10 — Currency and traveler count are not modeled in planner costing

**Evidence.** `TripRequirements` has no currency field and defaults `companions_count` to 1 (`src/state/schema.py:35-42`). Place and route costs are named/stored as USD in the catalog and route function (`src/tools/maps.py:19-30, 318-348`), and the planner formats totals as USD (`src/agents/planner/draft_generator.py:202-211`). The planner only reads destination and duration for draft construction and never uses `companions_count` (`src/agents/planner/draft_generator.py:20-33, 37-125`; repository search found no planner use of `companions_count`).

**Trace and effect.** Parsed amounts have no currency token carried into `TripRequirements`; any matched numeric budget is compared directly to USD estimates. Costs are calculated once per listed activity regardless of party size, so a group receives the same estimate as a solo traveler. The default companion count therefore does not make the itinerary estimate group-aware.

**Told to user?** Totals explicitly say USD, but the system does not confirm the user's input currency or explain that party size is ignored.

### H11 — Feedback can invent a venue, price, hours, and accessibility claims

**Evidence.** `src/agents/feedback/itinerary_update.py:34-140` defines fixed restaurant and attraction replacements with costs, durations, hours, transit, accessibility, and descriptions. If no known replacement matches, the parser creates `Custom: ...` and assigns USD 15 (`src/agents/feedback/itinerary_update.py:213-225`). Adds use fixed 16:00–17:30, 09:00–21:00, 15-minute transit, and wheelchair/step-free tags (`src/agents/feedback/itinerary_update.py:341-355`). Day defaults to 1 when absent (`src/agents/feedback/itinerary_update.py:145-150`); a failed target match replaces the last activity (`src/agents/feedback/itinerary_update.py:275-279`).

**Trace and effect.** An unrecognized requested venue can be inserted as a custom place with a fixed, unverified price and access/hours metadata; a missing day or target can silently alter Day 1 or the last activity. Validation then checks the inserted metadata just like real venue data.

**Told to user?** The confirmation names the replacement and cost but does not mark the venue or attributes as unverified. The day/target fallback is also not identified as an assumption.

### H12 — Booking and calendar integrations report mock results in success-shaped fields

**Evidence.** The booking tool describes itself as a deterministic mock, creates IDs prefixed `mock-`, and returns `status="confirmed"` without contacting a booking provider (`src/tools/booking_mock.py:1-3, 10-46`). The calendar tool locally creates a `google-` event ID and `status="confirmed"` (`src/tools/calendar.py:7-48`). The supervisor prompt promises booking flights, GoBus buses, and ENR trains (`src/agents/supervisor/router.py:54-59`), while the mock accepts only `flight`, `hotel`, and `activity` (`src/tools/booking_mock.py:7`).

**Trace and effect.** A successful call means a deterministic local payload was constructed, not that a reservation or Google Calendar event exists. Bus/train booking is promised by routing instructions but is not a supported mock booking type.

**Told to user?** The implementation labels the service a mock in code, but the result fields say “confirmed”; no explicit user-facing disclosure was found in the execution result fields.

### H13 — Dates and calendar times are absent or timezone-naive

**Evidence.** `GeneratedPlan` has no start/end date fields (`src/state/schema.py:48-59`), and draft activities receive a `day_number` but no date (`src/agents/planner/draft_generator.py:37-125`). Booking uses `activity.date` or `plan.start_date`, both absent in generated plans (`src/agents/execution/booking.py:46-60`). Calendar sync passes only the booking date and does not pass activity start/end times (`src/agents/execution/calendar_sync.py:25-33`). The calendar tool builds `dateTime` as `"{date}T{time}"` without a timezone (`src/tools/calendar.py:31-39`).

**Trace and effect.** Generated booking records have no date; calendar creation rejects missing dates. If a date/time is supplied by another caller, the mock event has no timezone offset/zone. A `day_number` is not converted into a real date.

**Told to user?** Failures are returned as calendar errors, but the generated itinerary does not warn that it has no bookable dates or timezone.

### H14 — Shared API identity defaults and nationality defaults mask omitted identity data

**Evidence.** `TouristHelpRequest.user_id` defaults to `"traveler_101"` (`src/api/tourist_help.py:16-20`); feedback defaults to `"test_user"` (`src/api/feedback.py:18-22`) and uses it to load/create a profile (`src/api/feedback.py:49-55`). Registration defaults nationality to `"Egyptian"` (`src/api/models.py:41-45`). Planner API constructs a fixed `"api_user"` profile with nationality `"unknown"` for every request (`src/api/planner.py:17-20`).

**Trace and effect.** Requests that omit `user_id` are tagged with fixed identities; the feedback API uses its default to load/create a profile, so callers omitting the ID share that profile. A registration that omits nationality becomes Egyptian rather than unknown. Planner API calls also do not identify a real user, so preferences are not individualized there.

**Told to user?** No response indicates an identity or nationality default was substituted.

### H15 — Confidence and retry thresholds include unused or duplicated literals

**Evidence.** Feedback defines `CONFIDENCE_THRESHOLD` from an environment variable but explicitly does not use it to route the decision (`src/agents/feedback/router.py:39-41, 183-197`). The supervisor has a separate 0.65 threshold that is enforced (`src/agents/supervisor/router.py:111, 420-435`). Planner retry routing hardcodes three attempts in both graph and validator (`src/agents/planner/graph.py:22-35`; `src/agents/planner/constraint_validator.py:64, 95-107`); budget repair additionally has a USD 12 swap threshold and four alternatives (`src/agents/planner/repairs.py:11-53, 82-91`).

**Trace and effect.** Low-confidence feedback decisions still route according to their category instead of falling back/asking for clarification. The retry value is repeated rather than shared, while repair coverage is capped by the four hardcoded alternatives and cost threshold.

**Told to user?** No confidence/default threshold disclosure; repair attempts are mentioned, but the fixed coverage and unused confidence gate are not.

### H16 — Keyword extraction loses polarity and uses fixed English vocabularies

**Evidence.** The feedback interest extractor adds an interest whenever any keyword is a substring of the input (`src/agents/feedback/preference_learning.py:186-205`), without checking negation. The existing Pass 2 probe for “I hate museums” yielded `liked_interests=['museums']` (`docs/audit/scratch/state-feedback-shortcuts.txt`; finding F9 in `docs/audit/02_findings.md`). Profiling and planner requirement extractors use English city/number/unit patterns (`src/agents/feedback/profiling.py:25-55`; `src/agents/planner/draft_generator.py:158-178`).

**Trace and effect.** A negative preference can be stored positively; non-English planning input can miss destination/duration/budget extraction and fall through to the defaults in H9. These are semantic effects of keyword/substring matching, not style issues.

**Told to user?** No polarity confirmation is requested, and no warning says extraction was skipped or defaulted.

## Unverified suspicions

- The static attraction prices, coordinates, venue descriptions, replacement listings, emergency directory, and exact climate values may be stale or inaccurate. The code proves they are hardcoded, but this audit did not independently verify each real-world fact.
- The FCDO advisory source metadata in `src/db/egypt_travel_advisories.md:1-12` has `verification_status: needs_review`; the loader reads the front matter and `as_of` value but does not pass verification status into the RAG chunk (`src/rag/tourist_rag/loader.py:145-174`). Whether every advisory statement is stale or materially wrong requires source-by-source comparison.
- Booking/calendar result payloads are demonstrably local mocks. Whether a particular UI screen makes that clear to end users should be confirmed by tracing the current rendered confirmation path; this inventory only confirms the success-shaped backend result.

