# Bounded browser research pipeline

```mermaid
flowchart TD
  A[User request] --> B[Intent routing]
  B -->|Local project| C[Filesystem tools]
  B -->|Explicit media| D[Existing YouTube flow]
  B -->|Web research or official written docs| E[Plan objectives and query]
  E --> F[Verified search results or user URLs]
  F --> G[Rank source candidates]
  G --> H[Registry and explicit navigation authorization]
  H --> I[Extract bounded article evidence and same-origin links]
  I --> J{Enough verified evidence?}
  J -->|Steps remain| G
  J -->|Incomplete| K[Partial excerpts and a coverage report]
  J -->|Complete| L[Evidence-based synthesis and inspected source list]
  L -->|Explicit Markdown filename| M[Exclusive creation and independent readback]
```

1. **Routing and plan.** `written_documentation` overrides resource-to-YouTube discovery where the requested medium is written. Clear local-project requests are scoped away from external execution. The research plan asks for separate objectives, optional aliases, a search query and a host preference. The host hint ranks public results and may narrow the search query. It is independent of browser authorization.
2. **Search execution.** `SearchWebTool` uses the controlled Chromium page and checks for consent or verification interstitials. `BrowserContext.discover_search_sources` checks that the actual surface matches the expected search endpoint and query before reading its result anchors. The queue may try DuckDuckGo, Google, or the DuckDuckGo HTML surface. A page with no verified result anchors adds no evidence.
3. **Candidate discovery and ranking.** Result URLs undergo the existing validation, omit private query parameters and cannot turn a search page into source evidence. Candidate identity de-duplicates URL variants. URLs from separate observed origins can compete, while article-discovered links are filtered to eligible same-origin destinations. Ranking uses exact topic links, label/path matches, snippets as a secondary retrieval hint and publisher preference for official docs.
4. **Navigation and extraction.** A selected URL still passes the existing registry and document grant. Redirects keep the existing origin policy. `BrowserNavigation` can identify whether an explicit request passed initial Fetch authorization. The Playwright backend settles an internal error page without repeatedly navigating to a failed or already authorized destination. Extraction preserves URL, title and bounded heading/body passages. Article aliases remain in the focused read. Navigation and raw extraction counts cannot advance accepted-source count by themselves.
5. **Evidence and completion.** Match windows retain excerpt text, topic match status and source identity. The distinct count folds explicit aliases, recognized locale prefixes and identical excerpts across URLs. Unmatched, empty or rejected pages do not count. Partial status includes accepted versus required sources and unresolved topics when applicable. The existing time, page, navigation, evidence and provider budgets remain in effect.
6. **Synthesis and saving.** Partial answers fall back to quoted observations and gaps. Complete synthesis receives extracted evidence and its emitted URLs must match observed sources. The output includes the deterministic accepted-source list. A normal save binds one explicit Markdown basename in the current directory and exact rendered bytes to the registry. Existing confirmation and path checks still run. The separate `read_file` call must return the same text before the CLI says “saved and verified.”

## Context control

The DOM walker bounds nodes, scanned text and output size, excludes hidden/private fields and strips navigation boilerplate from evidence. A focused research section window selects a small set of relevant paragraphs, while follow-up scans retain the existing offset bounds. Research state consumes the bounded raw observation instead of generic chat compaction that could discard URLs, matching paragraphs and discovery metadata. Future conversation history still uses normal compaction. Search titles and snippets support ranking and do not enter the synthesis evidence bundle.

The default limits were not raised. The final live run used 17 remaining iterations out of its configured 24 after one search and three navigate/read pairs.
