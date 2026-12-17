# Engineering principles

Rules that shape how Adrenaline is built. They apply to every capability;
product context is in [product.md](product.md) and [studio.md](studio.md).

## Separate intelligence, generation and composition

These three kinds of work have different natures and stay in separate
components with explicit interfaces between them:

| Component | Nature | Responsibility |
|---|---|---|
| Intelligence | Probabilistic | Understanding, strategy, creative and commercial decisions |
| Generation | Probabilistic | Producing or modifying media through external models |
| Composition | Deterministic | Editing, timing, mixing, text, graphics, rendering |

Creative decisions are expressed as **structured, model-independent
specifications**, not as prompts. Translating a specification into a particular
provider's request is a separate, versioned concern, so creative reasoning never
depends on a model's API and adapters never make creative decisions.

## Provider independence

- Every external model or service sits behind Adrenaline's own interface.
  Changing, adding or combining providers must not change product logic.
- Interfaces describe capabilities, so a provider's distinctive strengths stay
  usable without leaking its API into the rest of the system.
- Knowledge specific to one model is kept apart from general advertising
  knowledge, so moving to a better model doesn't discard what was learned.

## Control of data, money and actions

- Language models interpret and propose; Adrenaline's backend decides and acts.
  Models never touch the database, money or advertising accounts directly; they
  work through typed, validated operations.
- Any action affecting spending or live campaigns passes authorization against
  the merchant's settings and limits, is logged with its reason, and can be
  stopped.

## Traceability from the first generation

- Record what every generation used and produced: inputs and assets, the
  specification, the compiled request, model and version, parameters, outputs,
  evaluations, acceptance, cost and latency.
- Keep the intended creative, what was actually produced, and how it performed
  as separate records.
- Creatives, specifications and strategies are versioned, with lineage to what
  they came from. Strategies are changed deliberately and on evidence; the
  system never rewrites its own prompts or rules after isolated results.

## Evaluation

- Automate objective technical validation and use it to catch and repair defects.
- Subjective creative evaluation is advisory by default. It must not on its own
  trigger rejection and costly regeneration unless it has been shown to agree
  with human judgement for that purpose.
- Run checks cheapest-first, and prefer targeted repair to full regeneration.

## Reliability and cost

- Operations that cost money or affect external systems are idempotent and safe
  to retry.
- Long-running work has explicit states, including failure states; nothing fails
  silently.
- Every production job has a cost budget, and costs are measured per accepted
  result, including retries and repairs.
- Simulated or mocked operations are development tools and must never present
  themselves as real production results.

## International by configuration

Markets, languages, scripts and text direction, currencies, platforms and
integrations are configuration, never hard-coded. Right-to-left text and mixed
languages are supported throughout.

## Build for present needs

Add infrastructure, services and dependencies when a capability actually needs
them, not in anticipation. Prefer a simple, well-structured application over
distributed systems. Learning starts with complete records, rules and statistics;
more sophisticated learning arrives when the data justifies it.
