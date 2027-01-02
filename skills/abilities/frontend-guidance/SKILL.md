---
name: frontend-guidance
description: Use when designing, building, styling or reviewing frontend interfaces, responsive layouts, component APIs, design tokens or accessibility.
compatibility: The rendered audit requires Node.js 22+, npm and Chromium. From the skill's scripts directory run npm ci and npx playwright-core install chromium once, or supply UX_AUDIT_BROWSER for an existing browser.
---

# Frontend Guidance

## Design

Make the user's next action clear through visual hierarchy, consistent interactions and timely feedback. Follow the project's design system and exercise design judgment where it leaves room.

Prefer native semantics and support keyboard and screen-reader use. Size and space touch targets for comfortable, accurate taps and keep essential interactions available without hover.

## Implementation

Build cohesive components with small APIs and keep business logic out of reusable UI. Prefer composition before introducing variants and avoid premature abstractions.

Reuse semantic tokens. Name new tokens by purpose and reserve global tokens for shared visual roles.

## Rendered audit

The frontend auditor owns this check in the development workflow. Run `node scripts/audit.mjs <url-or-html-file>` on affected rendered states. Use `--scope <selector>`, `--viewports 320,1440` and `--themes light,dark` to match the change. All checks must pass.
