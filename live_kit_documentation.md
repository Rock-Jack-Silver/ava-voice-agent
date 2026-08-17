# Types of Solutions:
To add a stop sequence that ends the session when a user says "thank you" or indicates they are done, you can use LiveKit's pre-built EndCallTool or manually monitor transcript/LLM events. [1, 2, 3] 
Because your agent is running in console mode, triggering a room shutdown or closing the session will gracefully stop the local CLI process. [1, 4] 
------------------------------
## Option 1: Use the Prebuilt EndCallTool (Recommended)
The cleanest way is to provide the agent with LiveKit's native EndCallTool. The LLM will automatically invoke this tool when the conversation reaches its natural conclusion (e.g., when the user says "Thank you, goodbye"). [2, 5] 

from livekit.agents.prebuilt import EndCallToolfrom livekit.agents import Agent
class MyAssistant(Agent):
    def __init__(self):
        # Configure the prebuilt tool
        end_call_tool = EndCallTool(
            extra_description="Only end the call when the user explicitly says thank you, goodbye, or indicates they are finished.",
            delete_room=True,
            end_instructions="Thank the user for their time and wish them a wonderful day before disconnecting."
        )
        
        super().__init__(
            instructions="You are a helpful console assistant.",
            tools=end_call_tool.tools,  # Attach the tool to your agent
        )

------------------------------
## Option 2: Manually Monitor the Chat/Transcript Event
If you want precise programmatic control over specific phrases without relying entirely on LLM tool-calling logic, you can register a callback on the AgentSession or JobContext to look for explicit keywords and invoke ctx.room.disconnect() or a session shutdown. [6, 7] 

from livekit.agents import JobContext, AgentSession, inference

@server.rtc_session(agent_name="my-agent")async def entrypoint(ctx: JobContext):
    
    session = AgentSession(
        stt=inference.STT(),
        llm=inference.LLM(),
        tts=inference.TTS(),
    )
    
    # 1. Listen for user transcription text
    @session.on("user_speech_committed")
    def on_user_speech(msg):
        text = msg.text.lower()
        # 2. Check for your custom stop sequences
        if "thank you" in text or "goodbye" in text:
            print("Stop sequence triggered by user. Shutting down console session...")
            
            # 3. Disconnect the room (which terminates the console run)
            ctx.shutdown() 

    await session.start(agent=MyAssistant(), room=ctx.room)
    await ctx.connect()

## Which one should you pick?

* Use Option 1 if you want the LLM to contextually understand when a conversation is over, ensuring it says its final goodbye natively before hanging up.
* Use Option 2 if you need a strict, hard-coded phrase trigger that cuts off the logic instantly regardless of the LLM's state. [2, 5] 

If you are using Node.js instead of Python or want to see how to structure the full file, let me know your current programming language and LiveKit SDK version!

[1] [https://docs.livekit.io](https://docs.livekit.io/agents/logic/sessions/)
[2] [https://docs.livekit.io](https://docs.livekit.io/agents/prebuilt/tools/end-call-tool/)
[3] [https://docs.livekit.io](https://docs.livekit.io/reference/recipes/interrupt_user/)
[4] [https://docs.livekit.io](https://docs.livekit.io/agents/server/startup-modes/)
[5] [https://docs.livekit.io](https://docs.livekit.io/reference/recipes/sip_lifecycle/)
[6] [https://docs.livekit.io](https://docs.livekit.io/agents/server/job/)
[7] [https://github.com](https://github.com/livekit/agents/issues/1581)



# Livekit Documentation page for even more context

LiveKit docs › Prebuilt components › Prebuilt tools › EndCallTool

---

# EndCallTool

> Provide your agent with a tool that gracefully ends the call and disconnects from the room.

Available in (BETA):
- [x] Node.js
- [x] Python

## Overview

Use `EndCallTool` to provide your agent with a tool that gracefully ends the call and disconnects from the room. The tool automatically handles cleanup, including optionally deleting the room and shutting down the session.

When the `end_call` tool is called:

1. The agent generates a final response (based on `end_instructions`).
2. The session shuts down after the response is complete.
3. If `delete_room` is `True`, the room is deleted, disconnecting all participants.
4. The job process shuts down.

### Basic usage

Add `EndCallTool` (Python) or `beta.createEndCallTool()` (Node.js) to your agent's tools:

**Python**:

```python
from livekit.agents.beta.tools import EndCallTool
from livekit.agents import Agent

class CustomerServiceAgent(Agent):
    def __init__(self):
        end_call_tool = EndCallTool()
        super().__init__(
            instructions="You are a helpful customer service agent.",
            tools=end_call_tool.tools,
        )

```

---

**Node.js**:

```typescript
import { beta, voice } from '@livekit/agents';

const customerServiceAgent = voice.Agent.create({
  instructions: 'You are a helpful customer service agent.',
  tools: [beta.createEndCallTool()],
});

```

The LLM automatically has access to the `end_call` tool and can use it when the conversation is complete.

### Custom implementation

By default, `EndCallTool` uses generic instructions for when and how to end the call. The following example customizes the tool with `extra_description` and `end_instructions` so the agent only ends the call after confirming the customer's issue is resolved and says a custom goodbye message.

**Python**:

```python
from livekit.agents.beta.tools import EndCallTool
from livekit.agents import Agent

class SupportAgent(Agent):
    def __init__(self):
        end_call_tool = EndCallTool(
            extra_description="Only end the call after confirming the customer's issue is resolved.",
            delete_room=True,
            end_instructions="Thank the customer for their time and wish them a good day.",
        )
        super().__init__(
            instructions="You are a technical support agent. Help resolve customer issues.",
            tools=end_call_tool.tools,
        )

```

---

**Node.js**:

```typescript
import { beta, voice } from '@livekit/agents';

const supportAgent = voice.Agent.create({
  instructions: 'You are a technical support agent. Help resolve customer issues.',
  tools: [
    beta.createEndCallTool({
      extraDescription: "Only end the call after confirming the customer's issue is resolved.",
      deleteRoom: true,
      endInstructions: 'Thank the customer for their time and wish them a good day.',
    }),
  ],
});

```

### Parameters

For a full list of Python parameters, see the [EndCallTool reference](https://docs.livekit.io/reference/python/livekit/agents/beta/tools/index.html.md#livekit.agents.beta.tools.EndCallTool). In Node.js, pass camelCase options to `beta.createEndCallTool(...)`.

- **`extra_description`** _(string)_ (optional): Additional description to add to the end call tool description. Useful for providing context-specific instructions.

- **`delete_room`** _(bool)_ (optional) - Default: `True`: Whether to delete the room when the call ends. Deleting the room disconnects all remote users, including SIP callers.

- **`end_instructions`** _(string)_ (optional) - Default: `say goodbye to the user`: Tool output to the LLM for generating the tool response. This is the message the LLM receives after the tool is called.

- **`on_tool_called / onToolCalled`** _(Callable)_ (optional): Callback invoked when the end-call tool is called.

- **`on_tool_completed / onToolCompleted`** _(Callable)_ (optional): Callback invoked after the end-call tool completes.

---

This document was rendered at 2026-08-17T14:24:15.834Z.
For the latest version of this document, see [https://docs.livekit.io/agents/prebuilt/tools/end-call-tool.md](https://docs.livekit.io/agents/prebuilt/tools/end-call-tool.md).

To explore all LiveKit documentation, see [llms.txt](https://docs.livekit.io/llms.txt).