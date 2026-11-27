# Day 3 Audit: Preference Inversion, Geocoding, and SQLite Insights

This audit documents references to geocoding symbols, 'Location unavailable' leakage, insight embeddings and in-memory stores, and preference extraction/merge entry points.

## location_symbols (64 matches)

```
src/agents/supervisor/graph.py:11:from src.agents.tourist_help.intent_resolver import resolve_location_node
src/agents/supervisor/graph.py:31:    workflow.add_node("resolve_location", resolve_location_node)
src/agents/tourist_help/__init__.py:26:    resolve_location_node,
src/agents/tourist_help/__init__.py:70:    "resolve_location_node",
src/agents/tourist_help/graph.py:14:    resolve_location_node,
src/agents/tourist_help/graph.py:50:      resolve_location_node (Reverse geocodes GPS coordinates into current_location)
src/agents/tourist_help/graph.py:68:    workflow.add_node("resolve_location_node", resolve_location_node)
src/agents/tourist_help/graph.py:78:    workflow.add_edge(START, "resolve_location_node")
src/agents/tourist_help/graph.py:79:    workflow.add_edge("resolve_location_node", "intent_parser_node")
src/agents/tourist_help/intent_resolver.py:9:from src.services.location_services import reverse_geocode
src/agents/tourist_help/intent_resolver.py:117:def resolve_location_node(state: Dict[str, Any]) -> Dict[str, Any]:
src/agents/tourist_help/intent_resolver.py:131:    location_response = reverse_geocode(lat=lat, lon=lon)
src/agents/tourist_help/intent_resolver.py:139:        "current_location": location_response.formatted_address,
src/agents/tourist_help/intent_resolver.py:141:        "location_details": {
src/agents/tourist_help/intent_resolver.py:144:            "formatted_address": location_response.formatted_address,
src/services/__init__.py:1:from .location import LocationResponse
src/services/__init__.py:2:from .location_services import reverse_geocode
src/services/__init__.py:14:    "LocationResponse",
src/services/__init__.py:15:    "reverse_geocode",
src/services/location.py:4:class LocationResponse(BaseModel):
src/services/location.py:7:    formatted_address: str
src/services/location_services.py:3:from src.services.location import LocationResponse
src/services/location_services.py:5:def reverse_geocode(lat: float, lon: float) -> LocationResponse:
src/services/location_services.py:10:    # 1. On error, reverse_geocode returns formatted_address="Location unavailable", which leaks into downstream
src/services/location_services.py:41:        return LocationResponse(
src/services/location_services.py:44:            formatted_address=data.get("display_name", "Unknown location")
src/services/location_services.py:49:        return LocationResponse(
src/services/location_services.py:50:            formatted_address="Location unavailable",
src/state/app_state.py:55:    location_details: Dict[str, Any]    # structured: city, governorate, neighborhood, country_code, lat, lon, error
tests/test_tourist_help.py:31:    resolve_location_node,
tests/test_tourist_help.py:37:from src.services.location import LocationResponse
tests/test_tourist_help.py:250:@patch("src.agents.tourist_help.intent_resolver.reverse_geocode")
tests/test_tourist_help.py:251:def test_resolve_location_node_success(mock_reverse_geocode):
tests/test_tourist_help.py:252:    mock_reverse_geocode.return_value = LocationResponse(
tests/test_tourist_help.py:255:        formatted_address="Tahrir Square, Cairo, Egypt",
tests/test_tourist_help.py:264:    result = resolve_location_node(state)
tests/test_tourist_help.py:266:    mock_reverse_geocode.assert_called_once_with(lat=30.0444, lon=31.2357)
tests/test_tourist_help.py:269:    assert result["location_details"]["city"] == "Cairo"
tests/test_tourist_help.py:270:    assert result["location_details"]["country"] == "Egypt"
tests/test_tourist_help.py:271:    assert result["location_details"]["error"] is None
tests/test_tourist_help.py:275:def test_resolve_location_node_no_coordinates_passthrough():
tests/test_tourist_help.py:281:    result = resolve_location_node(state)
tests/test_tourist_help.py:286:@patch("src.agents.tourist_help.intent_resolver.reverse_geocode")
tests/test_tourist_help.py:287:def test_resolve_location_node_api_error_fallback(mock_reverse_geocode):
tests/test_tourist_help.py:288:    mock_reverse_geocode.return_value = LocationResponse(
tests/test_tourist_help.py:291:        formatted_address="Location unavailable",
tests/test_tourist_help.py:299:    result = resolve_location_node(state)
tests/test_tourist_help.py:303:    assert result["location_details"]["error"] == "Connection timed out"
tests/test_tourist_help.py:402:@patch("src.agents.tourist_help.intent_resolver.reverse_geocode")
tests/test_tourist_help.py:403:def test_tourist_help_graph_recommendations_with_coordinates(mock_reverse_geocode):
tests/test_tourist_help.py:405:    mock_reverse_geocode.return_value = LocationResponse(
tests/test_tourist_help.py:408:        formatted_address="Downtown Cairo, Egypt",
tests/test_tourist_help.py:451:@patch("src.agents.tourist_help.intent_resolver.reverse_geocode")
tests/test_tourist_help.py:452:def test_supervisor_graph_resolves_location_and_routes(mock_reverse_geocode):
tests/test_tourist_help.py:453:    mock_reverse_geocode.return_value = LocationResponse(
tests/test_tourist_help.py:456:        formatted_address="Zamalek, Cairo, Egypt",
tests/test_tourist_help.py:473:@patch("src.agents.tourist_help.intent_resolver.reverse_geocode")
tests/test_tourist_help.py:474:def test_api_supervisor_chat_with_coordinates(mock_reverse_geocode):
tests/test_tourist_help.py:478:    mock_reverse_geocode.return_value = LocationResponse(
tests/test_tourist_help.py:481:        formatted_address="Pyramids of Giza, Giza, Egypt",
tests/test_tourist_help.py:502:@patch("src.agents.tourist_help.intent_resolver.reverse_geocode")
tests/test_tourist_help.py:503:def test_api_tourist_help_query_endpoint(mock_reverse_geocode):
tests/test_tourist_help.py:507:    mock_reverse_geocode.return_value = LocationResponse(
tests/test_tourist_help.py:510:        formatted_address="Tahrir Square, Cairo, Egypt",
```

## location_unavailable (11 matches)

```
src/agents/tourist_help/emergency.py:42:    # Sanitize location: "Location unavailable" must not leak into the answer header
src/agents/tourist_help/emergency.py:44:    if location == "Location unavailable" or not location:
src/agents/tourist_help/recommendations.py:107:        if loc and loc != "Location unavailable":
src/rag/tourist_rag/answer.py:448:    place = location if location and location != "Location unavailable" else None
src/services/location_services.py:10:    # 1. On error, reverse_geocode returns formatted_address="Location unavailable", which leaks into downstream
src/services/location_services.py:11:    #    nodes causing them to print "Emergency Assistance for Location unavailable".
src/services/location_services.py:50:            formatted_address="Location unavailable",
tests/test_tourist_help.py:291:        formatted_address="Location unavailable",
tests/test_tourist_help.py:301:    assert result["current_location"] == "Location unavailable"
tests/test_tourist_rag.py:221:    res = answer_emergency_query("help", "Location unavailable")
tests/test_tourist_rag.py:222:    assert "Location unavailable" not in res.answer
```

## insights_symbols (38 matches)

```
src/agents/feedback/__init__.py:30:    compute_insight_embedding,
src/agents/feedback/__init__.py:62:    "compute_insight_embedding",
src/agents/feedback/preference_learning.py:25:def compute_insight_embedding(text: str, dim: int = EMBEDDING_DIM) -> List[float]:
src/agents/feedback/preference_learning.py:32:    # compute_insight_embedding uses a hashed bag of n-grams (SHA-256 % dim), which lacks true semantic geometry;
src/agents/feedback/preference_learning.py:86:            embedding=compute_insight_embedding("vegan plant-based dining")
src/agents/feedback/preference_learning.py:97:            embedding=compute_insight_embedding("vegetarian meatless dining")
src/agents/feedback/preference_learning.py:109:            embedding=compute_insight_embedding("halal certified food")
src/agents/feedback/preference_learning.py:122:            embedding=compute_insight_embedding("morning flight schedule departure early")
src/agents/feedback/preference_learning.py:133:            embedding=compute_insight_embedding("evening flight departure night")
src/agents/feedback/preference_learning.py:145:            embedding=compute_insight_embedding("direct nonstop flights")
src/agents/feedback/preference_learning.py:157:            embedding=compute_insight_embedding("window seat airplane")
src/agents/feedback/preference_learning.py:171:            embedding=compute_insight_embedding("luxury 5-star hotel upscale travel")
src/agents/feedback/preference_learning.py:183:            embedding=compute_insight_embedding("budget travel backpacker affordable")
src/agents/feedback/preference_learning.py:212:                embedding=compute_insight_embedding(f"travel interest {interest_name}")
src/agents/feedback/preference_learning.py:225:            embedding=compute_insight_embedding("wheelchair accessible handicap ramp elevator")
src/agents/feedback/preference_learning.py:239:            embedding=compute_insight_embedding(clean_note)
src/db/__init__.py:5:from .profile_store import ProfileStore, cosine_similarity
src/db/__init__.py:9:    "cosine_similarity",
src/db/profile_store.py:18:USER_INSIGHTS_STORE: Dict[str, List[Dict[str, Any]]] = {}
src/db/profile_store.py:21:def cosine_similarity(v1: List[float], v2: List[float]) -> float:
src/db/profile_store.py:75:            cls.store_insight_embedding(user_id, insight)
src/db/profile_store.py:79:    def store_insight_embedding(cls, user_id: str, insight: UserInsight) -> None:
src/db/profile_store.py:81:        if user_id not in USER_INSIGHTS_STORE:
src/db/profile_store.py:82:            USER_INSIGHTS_STORE[user_id] = []
src/db/profile_store.py:86:            i for i in USER_INSIGHTS_STORE[user_id]
src/db/profile_store.py:95:            USER_INSIGHTS_STORE[user_id].append(insight.model_dump())
src/db/profile_store.py:98:    def search_user_insights(
src/db/profile_store.py:107:        from src.agents.feedback.preference_learning import compute_insight_embedding
src/db/profile_store.py:109:        records = USER_INSIGHTS_STORE.get(user_id, [])
src/db/profile_store.py:113:        query_vec = compute_insight_embedding(query)
src/db/profile_store.py:119:                sim = cosine_similarity(query_vec, rec_vec)
tests/test_feedback.py:348:    compute_insight_embedding,
tests/test_feedback.py:356:def test_compute_insight_embedding():
tests/test_feedback.py:358:    vec1 = compute_insight_embedding("I prefer morning flights")
tests/test_feedback.py:359:    vec2 = compute_insight_embedding("I prefer morning flights")
tests/test_feedback.py:360:    vec3 = compute_insight_embedding("I am vegan and eat halal")
tests/test_feedback.py:419:from src.db.profile_store import ProfileStore, cosine_similarity
tests/test_feedback.py:461:    results = ProfileStore.search_user_insights(user_id, query="early flight schedule departure", top_k=2)
```

## extracted_symbols (25 matches)

```
src/agents/feedback/preference_learning.py:242:    return ExtractedPreferences(
src/agents/feedback/preference_learning.py:292:        extracted = ExtractedPreferences(**pending)
src/agents/feedback/preference_learning.py:302:    updated_profile = ProfileService.default().apply_extracted(
src/db/profile_store.py:76:        return svc.apply_extracted(user_id, extracted)
src/services/profile_service.py:18:def merge_extracted(p: UserPreferences, ex: ExtractedPreferences) -> UserPreferences:
src/services/profile_service.py:117:    def apply_extracted(
src/services/profile_service.py:123:        """Registered -> persisted via repo.update_profile_atomic (merge_extracted inside).
src/services/profile_service.py:124:        Guest/unknown/empty id -> merge_extracted on `current or guest_profile()`; NO DB access."""
src/services/profile_service.py:131:            return merge_extracted(base, extracted)
src/services/profile_service.py:141:            return merge_extracted(base, extracted)
src/services/profile_service.py:149:            merged = merge_extracted(pref, extracted)
src/services/profile_service.py:157:        return merge_extracted(base, extracted)
src/state/memory.py:25:        svc.apply_extracted(user_id, ExtractedPreferences(interests=new_interests))
src/state/schema.py:89:class ExtractedPreferences(BaseModel):
tests/test_profile_service.py:5:from src.services.profile_service import ProfileService, UnknownUserError, merge_extracted
tests/test_profile_service.py:42:    extracted = ExtractedPreferences(
tests/test_profile_service.py:47:    updated = svc.apply_extracted("user_german", extracted)
tests/test_profile_service.py:161:    ex = ExtractedPreferences(interests=["diving"], travel_habits=["night flights"])
tests/test_profile_service.py:162:    g1 = svc.apply_extracted(None, ex)
tests/test_profile_service.py:166:    g2 = svc.apply_extracted("not-a-user", ex)
tests/test_profile_service.py:219:def test_merge_extracted_parity():
tests/test_profile_service.py:227:    ex = ExtractedPreferences(
tests/test_profile_service.py:233:    merged = merge_extracted(p, ex)
tests/test_profile_service.py:244:    ex = ExtractedPreferences(items=[PreferenceItem(category="interest", value="museums", polarity="avoid")])
tests/test_profile_service.py:245:    out = merge_extracted(p, ex)
```

## search_user_insights Caller Analysis

- Occurrences in src: 1
- Is search_user_insights called anywhere outside tests and its own definition in `profile_store.py`? No.
  (It is only defined in `src/db/profile_store.py` and called in `tests/test_feedback.py`).
