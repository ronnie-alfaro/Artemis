# Delivery roadmap

## M0 — foundation (implemented)

Architecture/security/roadmap documentation, ADRs, Docker Compose topology, CI scaffolding, quality commands, and the first typed vertical slice.

## M1 — durable core

PostgreSQL models and Alembic, conversation/activity persistence, execution-trace UX, and production migrations.

## M2 — registry and plugins

Signed/trusted manifest discovery, health reporting, agent pages, capability discovery, configuration validation.

## M3 — orchestration

Provider-backed typed planning, DAG dependencies, concurrent scheduling, retries, partial results, synthesis, deterministic tests/evals.

## M4 — tools and approvals

Tool registry, policy evaluator, persisted approval lifecycle, approval UI, audit events.

The Seerr slice demonstrates an optional typed business tool and explicit `WRITE` confirmation. Persistence, tenant identity, season/quality UI, egress allowlisting and a live integration smoke test remain prerequisites for production enablement.

## M5–M7 — useful capabilities

Qdrant-bound Library Agent, provider-agnostic Research Agent, read-only allowlisted Homelab Agent, tracing/metrics/activity UI.

## M8–M10 — extensibility and hardening

MCP client boundary, eval datasets and CI reports, authentication, retention, backups, release/deploy automation, operational runbooks.

## M11 — WhatsApp (initial adapter implemented)

The documented Agent API supports secret-backed authentication, a durable single-poller receive loop, text replies, read/typing status, opaque participant mapping, and deduplication. Next work: media transfer/verification, multi-agent configuration, migrations, rate-limit metrics, and a safely configured live smoke test.

## Pending — per-user Codex and Antigravity sign-in

Start with a private Codex pilot. Add a **Connect Codex** action under user settings that starts device-code sign-in in an isolated runtime. Each user connects their own ChatGPT account without entering an API key. Route each job to its owner's runtime and keep credentials, queue, files, and history isolated. Limit repository access to that user's authorized projects and offer reconnection when the session expires or is revoked.

Evaluate Antigravity separately as a development tool with each user's own Google sign-in. Verify the provider's terms before selecting the integration model, especially for conversational routing and shared deployments.

Before offering the feature as a hosted SaaS, confirm eligibility for the official Sign in with ChatGPT plan-usage integration.
