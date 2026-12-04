# Virtual Travel Assistant Architecture

This document outlines the system architecture, core workflows, and agent definitions for a multi-agent virtual travel assistant. The system uses a supervisor-routed graph architecture to handle tourist inquiries, generate and validate trip plans, execute bookings, and process user feedback.

---

## Core Flow

The system initiates by loading the user context (including ID, preferences, state, and short-term/long-term memory) before passing the request to the central router.

* `START` ➔ `Load Context`
* `Load Context` ➔ `Supervisor Router`

The **Supervisor Router** evaluates the incoming request using a Large Language Model (LLM) and branches the execution flow into one of four primary subgraphs:

1. **Tourist Help**
2. **Plan Trip**
3. **Existing Trip Change**
4. **Human Approval**

---

## System Subgraphs

### 1. Tourist Help Subgraph

Designed to handle immediate inquiries, recommendations, and emergency information.

* **Trigger:** Supervisor Router.
* **Intent Processing:** Analyzes the request using an LLM (integrates with OpenMap API).
* **Location Resolution:** Converts coordinates to determine the user's current short-term location.
* **TouristRouter:** Directs the query to the appropriate knowledge base or recommendation engine:
* **EmergencyDB:** Retrieval-Augmented Generation (RAG) connection to emergency protocols.
* **TouristRAG:** RAG connection to general tourist information.
* **Places Recommendation:** Suggests relevant locations.

* **HelpVerification:** An LLM validation step that checks the database output before returning the final result to the Supervisor Router.

### 2. Planner Subgraph

Handles the end-to-end generation, validation, and optimization of travel itineraries.

* **Trigger:** Supervisor Router or Feedback Subgraph updates.
* **Input:** Combines user preferences and prior feedback.
* **Candidate Generation:** Generates potential places and activities.
* **Constraint Validation:** Verifies budget and logistical constraints.
* *Invalid:* Routes to `ConstraintRepair`.
* *Valid:* Proceeds to `TemporalValidation`.


* **Temporal Validation:** Checks for scheduling conflicts.
* *Conflict:* Routes to `TemporalRepair`.
* *Valid:* Proceeds to `Accessibility Validation`.


* **Accessibility Validation:** Verifies accessibility requirements via external API.
* *Problem:* Routes to `AccessibilityRepair`.
* *Valid:* Proceeds to `PlanEvaluation`.


* **Plan Evaluation:** Assesses the overall quality of the itinerary.
* *Poor:* Routes to `Fallback`.
* *Good:* Outputs the final executable `Plan`.



### 3. Execution Subgraph

Manages the actual booking and confirmation of a finalized plan. Requires human oversight.

* **Trigger:** Supervisor Router (`HumanApproval` route) when a plan is deemed executable.
* **Execution Agent:** Initiates the booking process via a `SearchBooking` node (utilizing a Mock Booking API).
* **HITL (Human-in-the-Loop) Approval:**
* *Rejected:* Immediately exits the subgraph.
* *Approved:* Proceeds to `Hold` ➔ `Confirm`.


* **Confirm:**
* *Failure:* Loops back to `SearchBooking` (configured to retry up to 3 times).
* *Success:* Routes to `Calendar` (via an Event API) ➔ `EndExecution`.



### 4. Feedback Subgraph

Processes user modifications to existing itineraries and updates long-term preferences.

* **Trigger:** Supervisor Router (`Existing Trip Change` route).
* **Flow:** `Feedback Handler` ➔ `AnalyzeFeedback` ➔ `FeedbackRouter`.
* **FeedbackRouter:** Branches based on the type of feedback:
* *Planning:* Triggers `PlannerUpdate` and sends revised data back to the Planner Subgraph.
* *Preference:* Triggers `PreferenceUpdate` and permanently saves data to the user Profile.



---


## System Data & State Management

Data flows systematically from user interactions into actionable insights and persistent storage (`chat` ➔ `insight` ➔ `store`).

### State Tracking

The system categorizes state variables into short-term (session-based) and long-term (persistent) memory:

* **Global Preferences:** Long-term storage.
* **Generated Plans:** Long-term storage.
* **Current Location (`T current location`):** Short-term storage.
* **Tourist Intent (`T Tourist intent`):** Short-term storage.

---

## Infrastructure Requirements

* **Storage / Databases:** Vector databases for RAG, user profile stores, and general knowledge bases.
* **External Integrations:**
* **Mock Booking API** (Execution subgraph)
* **Event/Calendar API** (Post-confirmation scheduling)