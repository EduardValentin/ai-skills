---
name: writing-tests
description: >-
  Use when writing, configuring, or maintaining backend or frontend tests, or
  choosing between unit, integration, and end-to-end coverage.
---

# Writing Tests

Test current, observable behavior through public boundaries. Follow the testing pyramid, balancing confidence, execution speed and maintenance cost.

## General principles

- Follow Arrange-Act-Assert. Keep assertions in the Assert phase.
- Cover one scenario per test and parameterize equivalent scenarios with different inputs.
- Keep tests focused, independent and deterministic. Each test must pass alone and in any order.
- Favor dependency injection and naturally testable designs.
- Reuse the project's testing infrastructure and conventions. Avoid unnecessary duplication, abstraction and coupling to implementation details.

## Testing layers

**Unit tests** verify individual responsibilities and edge cases in isolation, mocking external dependencies.

**Integration tests** exercise application entry points with real dependencies and infrastructure, without mocks.

**Frontend tests** keep isolated unit tests separate from UI integration tests. Exercise real component interactions and intercept external requests at the network boundary.

**End-to-end tests** protect important user journeys and business-critical behavior.
