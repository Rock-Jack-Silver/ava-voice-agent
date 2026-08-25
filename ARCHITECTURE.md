# Ava — System Architecture

Ava is a voice-first clinical receptionist. A caller talks to Ava over WebRTC; Ava
triages the call, authenticates or registers the patient, and books an appointment —
all backed by a real MongoDB database, accessed only through a typed MCP tool layer.

Everything below refers to the single backend entry point, [`ava.py`](ava.py), and the
Next.js frontend under [`frontend/src`](frontend/src).

## 1. System Overview

Ava is a **decoupled, four-layer pipeline**:

```mermaid
flowchart LR
  Caller["Caller (browser mic)"]
  Frontend["Next.js Frontend\ncall-center.tsx"]
  SFU["LiveKit SFU\n(WebRTC room)"]
  Worker["Python Worker\nAgentSession + Assistant"]
  MCP["FastMCP Child Process\n(stdio JSON-RPC)"]
  Mongo["MongoDB\npatients / doctors / appointments / emergencies"]

  Caller -->|"mic audio"| Frontend
  Frontend -->|"WebRTC"| SFU
  SFU -->|"audio track"| Worker
  Worker -->|"STT/LLM/TTS"| SFU
  Worker -->|"call_tool(name, args)"| MCP
  MCP -->|"Motor async driver"| Mongo
  Mongo -->|"documents"| MCP
  MCP -->|"text result"| Worker
```

- **Frontend** ([`frontend/src/components/call-center.tsx`](frontend/src/app/../components/call-center.tsx)) fetches a short-lived LiveKit access token from [`/api/token`](frontend/src/app/api/token/route.ts) and joins a WebRTC room via `LiveKitRoom`. It never talks to MongoDB or the LLM directly — it only renders audio and connection state.
- **LiveKit SFU** relays the caller's audio track to the Python worker's room participant and relays Ava's synthesized speech back.
- **Python worker** (`entrypoint`, [`ava.py:1073`](ava.py)) runs an `AgentSession` (Deepgram STT → Groq LLM → Deepgram TTS → Silero VAD) driving an `Assistant` agent with clinic-specific `@function_tool`s.
- **FastMCP child process** (`run_mongodb_mcp_server`, [`ava.py:59`](ava.py)) is a second Python process, spawned per call, that owns the only MongoDB connection and exposes clinic operations as MCP tools over stdio.
- **MongoDB** stores `patients`, `doctors`, `appointments`, and `emergencies` collections. Only *booked* appointments are persisted — free slots are always computed by scanning clinic hours for conflicts, never stored.

**Why split the LLM worker from the DB layer?** The same file (`ava.py`) is re-executed as
a clean child process (`AVA_MCP_SERVER=1`, set in `MCPClinicService.connect`,
[`ava.py:628`](ava.py)) purely to run the MongoDB/FastMCP server. This means:

- LiveKit's imports and event loop never share process state with the Motor/MongoDB driver.
- The MCP boundary is a natural seam for swapping the mock clinic database for a real EHR
  adapter (e.g. EMIS or SystmOne) — see the `FastMCP` server instructions at
  [`ava.py:227`](ava.py) — without touching any LiveKit or LLM code.
- stdout is reserved for MCP's JSON-RPC framing; all logging goes to stderr
  (`logging.basicConfig(stream=sys.stderr, ...)`, [`ava.py:63`](ava.py)), so the two
  processes never corrupt each other's transport.

## 2. The State Machine

Ava's `Assistant` agent (`class Assistant`, [`ava.py:679`](ava.py)) enforces a strict,
sequential state machine, encoded both in its system prompt and in guard clauses inside
each tool:

```mermaid
flowchart TD
  start["Call connects"]
  classify["Classify caller:\nNew / Existing / Emergency"]
  emergency["escalate_to_emergency"]
  endcall["end_call"]
  register["register_new_patient"]
  authenticate["authenticate_patient"]
  authed{"authenticated_patient set?"}
  service["Ask desired service"]
  finddoctor["find_doctor\n(doctor visit only)"]
  bloodstatus["check_blood_test_status\n(blood test only)"]
  availability["check_slot_availability"]
  book["book_appointment"]

  start --> classify
  classify -->|Emergency| emergency --> endcall
  classify -->|New| register --> authed
  classify -->|Existing| authenticate --> authed
  authed -->|"no"| authed
  authed -->|"yes"| service
  service -->|"doctor visit"| finddoctor --> availability
  service -->|"blood test"| bloodstatus --> availability
  service -->|"general checkup"| availability
  availability --> book --> endcall
```

**How the DB is guarded.** Every booking-adjacent tool
(`find_doctor`, `check_blood_test_status`, `check_slot_availability`, `book_appointment`)
starts with the same check:

```887:897:ava.py
    async def find_doctor(self, context: RunContext, doctor_name: str) -> str:
        ...
        if not self.authenticated_patient:
            return "Please authenticate or register the patient before looking up a doctor."
```

`self.authenticated_patient` ([`ava.py:748`](ava.py)) is only ever set inside
`authenticate_patient` or `register_new_patient` on a `SUCCESS` MCP response, and is reset
to `None` on any failure. This means the state machine is enforced in code, not just in the
prompt — even if the LLM tries to skip a step, the tool itself refuses to touch appointment
data for an unauthenticated caller.

**Authentication → Check → Book, safely.** `book_appointment` never trusts that
`check_slot_availability` was actually called — it re-runs the same overlap query
(`_find_overlapping`, [`ava.py:169`](ava.py)) inside `book_appointment` on the MCP server
side ([`ava.py:424`](ava.py)) before inserting a document, returning `CONFLICT` if the slot
was taken in the meantime. This closes the race between "check" and "book" without needing
distributed locks, since MongoDB is only ever driven by one child process per call.

**Emergency vs. New Patient.** Emergencies short-circuit the entire state machine: the
prompt (and `escalate_to_emergency`'s docstring, [`ava.py:1022`](ava.py)) instruct the LLM to
call `escalate_to_emergency` and then `end_call` immediately, skipping authentication and
booking entirely. The tool logs the escalation, writes a document to the `emergencies`
collection ([`ava.py:539`](ava.py) MCP tool), and speaks a non-interruptible reassurance
(`allow_interruptions=False`) before Ava hangs up — because a caller in a medical emergency
must never be talked over or left in silence.

## 3. Tool Reference

All tools below are `@function_tool`-decorated methods on `Assistant`
([`ava.py:679`](ava.py)). Each one validates its own inputs, calls exactly one MCP tool via
`self.mcp_service.call_tool(...)`, and translates the MCP result into either updated agent
state or a plain-English string for the LLM to speak.

| Tool | Line | Why it exists | MCP interaction |
|---|---|---|---|
| `get_current_date_and_time` | [1073](ava.py) → 771 | Lets Ava answer "what time is it" without hallucinating a date; deliberately has **no** MCP call since the clock is local, not clinical data. | None |
| `authenticate_patient` | [781](ava.py) | Looks up an existing patient (or dependent) by name + DOB and sets `self.authenticated_patient`, the single gate that unlocks every booking tool. | `authenticate_patient` MCP tool ([59-547](ava.py)'s server, def at 238) queries `patients` by `name_lower` + `dob`. |
| `register_new_patient` | [824](ava.py) | Onboards a brand-new patient (or dependent) with first/last name, DOB, and age, then authenticates them for the rest of the call. | `register_new_patient` MCP tool (253) upserts into `patients` and mints a sequential NHS-style number. |
| `find_doctor` | [887](ava.py) | Verifies a named doctor is actually on the roster *before* Ava asks for a day/time, avoiding a wasted round-trip on a typo'd name. | `find_doctor` MCP tool (283) does an exact + soft substring match against `doctors`. |
| `check_blood_test_status` | [911](ava.py) | Prevents double-booking blood tests and correctly branches on "awaiting results" vs. "already booked" vs. "clear" before offering a new slot. | `check_blood_test_status` MCP tool (307) reads the patient's latest `blood_test` document from `appointments`. |
| `check_slot_availability` | [931](ava.py) | Confirms a requested date/time is inside clinic hours and free, and offers concrete alternatives on conflict — Ava is never allowed to invent a free slot. | `check_slot_availability` MCP tool (335) parses the date/time, checks clinic hours, and calls `_find_overlapping` / `_suggest_slots`. |
| `book_appointment` | [978](ava.py) | Persists the actual booking once availability is confirmed; re-checks for conflicts server-side to close the check/book race. | `book_appointment` MCP tool (424) re-validates hours/overlap, then inserts into `appointments` with a generated confirmation number. |
| `escalate_to_emergency` | [1022](ava.py) | Immediately routes life-threatening symptoms to the duty team, bypassing authentication/booking entirely, and logs the escalation for the Admin Dashboard's "Emergency Escalations" view. | `escalate_to_emergency` MCP tool (540) inserts a `reason` + timestamp document into `emergencies`. |
| `end_call` | [1054](ava.py) | Hangs up the LiveKit room only after Ava's goodbye has finished playing — see §4 for why this needs `add_done_callback`. | None (session/job lifecycle only). |
| `_speak_filler` (helper, not a tool) | [750](ava.py) | Fires a short, varied acknowledgement (`context.session.say(...)`) immediately before every MCP-backed tool call, because MongoDB round-trips are unpredictable and Ava must never fall silent mid-turn. | N/A — pure TTS side effect. |

**Error handling.** `MCPClinicService.call_tool` ([`ava.py:639`](ava.py)) is the single choke
point all of the above go through. It wraps the MCP RPC in `try/except`, catching transport
failures, timeouts, or a dead child process, and always returns a string — it never raises
into the LiveKit turn. On success it also checks the MCP result's `isError` flag. Either
failure mode is normalized to an `"MCP_ERROR: ..."` prefixed string, which every tool checks
for and turns into the same caller-facing message: *"The clinic records system is
temporarily unreachable."* This guarantees a transient MongoDB or process issue degrades
gracefully into a spoken apology instead of a dropped call.

## 4. LiveKit Implementation

The audio pipeline is a standard LiveKit `AgentSession` ([`ava.py:1073`](ava.py)):
Deepgram `nova-2` STT transcribes the caller's WebRTC audio track in real time, the
transcript plus conversation state is sent to Groq's `openai/gpt-oss-120b` LLM
(`parallel_tool_calls=False` so clinic tools always run one at a time, preserving the
state machine's ordering guarantees), and Deepgram's `aura-2-theia-en` TTS synthesizes
Ava's replies back onto the room's audio track, gated by Silero VAD for turn detection.
The frontend never sees any of this directly — it only renders the negotiated WebRTC
audio track through `BarVisualizer` and `RoomAudioRenderer`.

**Why `end_call` needs `add_done_callback`.** When the LLM decides the call is over, the
`end_call` tool ([`ava.py:1054`](ava.py)) returns the instruction *"Say a brief, warm
goodbye to the caller now"* — the goodbye itself is spoken by a normal TTS turn *after* the
tool returns. If the tool shut the room down synchronously, that shutdown would race the
in-flight TTS audio and could cut Ava off mid-sentence. Instead, `end_call` registers a
callback on the current `SpeechHandle`:

```1054:1071:ava.py
    async def end_call(self, raw_arguments: dict[str, Any], context: RunContext) -> str:
        ...
        def _shutdown_when_done(_speech: Any) -> None:
            context.session.shutdown()
            get_job_context().shutdown(reason="end_call")

        context.speech_handle.add_done_callback(_shutdown_when_done)
        return "Say a brief, warm goodbye to the caller now."
```

`add_done_callback` defers the `AgentSession.shutdown()` and `JobContext.shutdown()` calls
until *after* the speech handle for Ava's next utterance reports completion — non-blocking,
because the tool call itself returns immediately rather than awaiting the entire goodbye
playout. This is also what prevents deadlock: awaiting playout synchronously inside the tool
call would block the same event loop turn that LiveKit needs to actually stream the audio
out, so the callback pattern is required, not just preferred.

## Related Documents

- [`README.md`](README.md) — setup and running instructions.
- [`frontend/src/lib/clinic-data.ts`](frontend/src/lib/clinic-data.ts) — mock data model
  backing the Admin Dashboard's Patients / Schedules / Emergency Escalations views (client-side
  only; not connected to the real MongoDB instance described above).
