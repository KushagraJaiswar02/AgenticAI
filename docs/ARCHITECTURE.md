# JARVIS architecture

JARVIS is an in-development, Windows-first Python terminal assistant. `app.main` assembles a provider manager, one `ConversationState`, and a policy-enforced `ToolRegistry`; `Orchestrator` handles each turn. The legacy CLI banner says V0.1, while the project describes an incremental V0; there is no authoritative release version.

## Providers and tools

The provider manager tries the preferred provider followed by the configured order (default Gemini, OpenRouter, Groq, Ollama), skipping providers without required configuration. Recoverable failures can move to another provider; tool continuations have an owning provider and special recovery restrictions. Ollama is the local option. Models propose native tool calls; validation, policy, confirmation and execution go through `ToolRegistry`. Existing explicit YouTube search/inspection and narrow local fallback paths predate the conversational tools; the new channel tools use native calls.

## YouTube session

`app/youtube/` contains the channel/playlist service, tool definitions, launcher and structured state. It shares the bounded read-only `YouTubeAPI` client and a per-turn attempt/deadline budget. Channel state holds IDs and ordered visible lists, expiring after ten turns without YouTube activity. A new channel replaces the old state. The existing history redacts YouTube tool events, so structured state is needed for references such as “the second one.” A new CLI session constructs a fresh state.

## Browser authorization

The browser subsystem is separate. Its navigation guard validates an explicit destination and captures a per-turn request; the guard checks main-frame requests before the network and restricts redirects/origins. A successful explicit navigation retains the grant on that controlled page, while failures, retirement or closure clear it. A finished request constrains later navigation. Browser content is untrusted and research scope restricts subsequent tool calls. See [security](SECURITY.md) and [known issues](KNOWN_ISSUES.md); no grant code was changed for YouTube.

## Design decisions and rejected alternatives

- No separate capability router was added for channel tools: model-native tool calling selects them. Existing legacy routing remains for its original purposes.
- `chrome.exe --app=<url>` opens a YouTube app window. The installed PWA app-ID path was rejected after the user observed it ignoring the URL.
- Channel data uses read-only API calls. Latest uploads use the channel uploads playlist and video metadata, avoiding costly `search.list`; name resolution uses search and logs its estimated quota cost.
- Structured session state keeps only needed references instead of relying on redacted history or introducing another memory system. Playlist queue behavior remains unverified.
