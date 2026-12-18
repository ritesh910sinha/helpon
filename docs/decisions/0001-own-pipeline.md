# Own RAG pipeline instead of a framework

## Context
LangChain and LlamaIndex can build a basic RAG app in a few lines, but Helpon's hard parts are
store-specific (Magento data, variants, filters, live data, sync), and debugging answers needs every step
to be visible.

## Decision
Build the pipeline from small classes (loader, chunker, embedder, store, retriever, chain) behind
interfaces. Use frameworks where they clearly add value later (e.g. an agent with several tools).

## Consequences
+ every step is inspectable and testable with fakes; + no framework version churn.
− more code to own; ready-made integrations have to be written by hand.
