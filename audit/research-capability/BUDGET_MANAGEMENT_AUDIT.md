# Research budget audit

Originally, the same navigation wrapper processed searches and article navigation and charged each successful operation against the eight-page allowance. The MERN trace consumed four slots for searches and four for opened pages. At that point 12 request iterations remained, but the same wrapper rejected further search or inspection. Flat objectives also meant there was no allocation for unsigned or unvisited topics.

[`load_settings`](../../app/config.py) supplies these CLI defaults. The independent search and extraction limits are new. The original article, navigation and request ceilings remain.

- `JARVIS_RESEARCH_MAX_SEARCHES=8` caps search queries. Search retries and engine fallbacks consume this allowance.
- `JARVIS_RESEARCH_MAX_PAGES=8` caps successful article opens. `JARVIS_RESEARCH_MAX_NAVIGATIONS=12` caps article attempts and qualifying additional navigation hops.
- `JARVIS_RESEARCH_MAX_EXTRACTIONS=12` caps article content reads, including offsets and focused rereads.
- `JARVIS_RESEARCH_MAX_ITERATIONS=24` caps combined browser work, including search navigation redirects and extractions. Search redirects still obey browser policy.
- `JARVIS_RESEARCH_MAX_EVIDENCE_CHARS=16000` caps stored excerpts and `JARVIS_RESEARCH_MAX_SECONDS=90` caps research. `JARVIS_RESEARCH_MAX_PROVIDER_CALLS=8` caps provider attempts.

[`ResearchBudget`](../../app/research_budget.py) applies search, extraction and browser counters before dispatch. Article failures consume navigation and work, and successful article opens consume page allowance. `SearchLimitReached` allows queued articles to continue without issuing another query. [`BrowserNavigation._reserve`](../../app/browser_navigation.py) accounts for additional document hops based on the existing navigation grant. The search flag changes accounting only. The URL, origin and redirect validations still apply.

The staged executor divides remaining search, article, extraction, navigation, operation and wall-clock allowances among remaining stages. It also apportions remaining evidence space. Unspent capacity is available to later stages or the bounded follow-up pass. A stage checks that it has capacity to open and extract before starting a further article. Redirects, tool latency and extraction failures can still reduce the number of usable pages. Scripted tests keep one article slot available after a search, and the live MERN trace shows separate nonzero search and all eight article slots under the same overall ceilings.
