# Ra7al — Egypt Travel Concierge

Ra7al is an AI-powered travel assistant for discovering and planning trips in Egypt. It helps travelers create personalized itineraries, get practical local guidance, and manage trip changes through a conversational interface.

## What it does

- **Plan itineraries:** Generate and refine day-by-day plans based on a traveler’s destination, budget, preferences, and travel constraints.
- **Answer travel questions:** Provide Egypt-focused guidance on local transport, entry requirements, safety, and emergency information.
- **Recommend local places:** Offer destination-aware suggestions for attractions, dining, and activities.
- **Learn from feedback:** Use traveler preferences and feedback to personalize future recommendations and update existing plans.
- **Support trip execution:** Provide approval-gated booking and calendar workflows, so actions are not taken without the traveler’s confirmation.

Ra7al uses specialized AI workflows to route requests to the appropriate planning, tourist-help, execution, or feedback capabilities. The application includes a Streamlit user interface and a FastAPI backend, with LangGraph-based workflows and retrieval-augmented generation for travel information.

## Technology

- Python
- Streamlit and FastAPI
- LangChain and LangGraph
- SQLite and vector search
- OpenStreetMap-based geocoding
