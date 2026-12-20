# Project instructions

## Architecture preferences

User preference, recorded December 20, 2026:

- Recommend established, widely adopted harness architecture patterns first. Prefer the framework's native mechanisms over specialized orchestration or parallel infrastructure.
- For Aster, keep System 1 and System 2 inside the main DeepAgent harness. Use native middleware, tool execution and the shared conversation checkpoint, short-term memory and long-term memory cache.
- Avoid a separate System 1 executor, journal, memory system or orchestration layer when the main harness already provides the required behavior.
- Before recommending a departure, verify the framework's current documented approach and explain the concrete need and tradeoffs. Obtain the user's agreement before implementing a specialized architectural departure.
- Treat architecture questions as discussion unless the user asks for implementation. Do not start changing architecture merely because the user asks whether an approach is possible or preferable.

- Start Aster in Auto GLiNER by default. Keep explicit per-run Auto Laya and LLM-only choices available.
