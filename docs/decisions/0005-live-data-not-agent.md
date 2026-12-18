# Live price/stock as a fixed step, not an agent

## Context
Indexed prices and stock are snapshots. An agent that decides when to call a "check stock" tool
needs extra LLM round-trips and is less predictable; shop chat has to be fast.

## Decision
After retrieval, always fetch live price, special price and stock (and in-stock variants of
configurables) for the top 3 products, in parallel with a timeout and a 60 s cache. The prompt marks
it as overriding catalog data.

## Consequences
+ predictable latency; no extra LLM call; failures fall back silently.
− fetched even when the question isn't about price or stock. An agent with several tools stays an
option for later (e.g. order status for logged-in customers).
