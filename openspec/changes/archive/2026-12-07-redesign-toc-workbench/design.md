# Design

## Context

See proposal.md and the three spec deltas. The implementation target is toc-portal, not the administrator console. It is a Vite 7 / React 19 client app with one index.html, one application shell, pathname checks for email verification and password reset, and a production base path of /workspace/. The production static server serves the SPA from /workspace/*; customer APIs remain same-origin.

The SpaceDesign prototype has a public home, model service, model detail/experience, key management, and account pages. The user confirmed that this change also adds a public home and a standalone docs page. The live Weelink URL was attempted in both the web reader and a browser; it exposed only a JavaScript loading shell, so the local SpaceDesign prototype is the structural source. The page styling comes from the Claude warm-paper style card, not from the Weelink site or prototype.

The repository already has customer API, auth, model catalog, Key, wallet, usage, quickstart, and security flows in toc-portal/src/App.tsx. The root public/model-icons directory contains brand SVGs copied from @lobehub/icons-static-svg 1.94.0 under MIT; the standalone ToC build does not currently package them. Watermelon search returned the Agndex developer portal. Its grouped developer-product navigation is useful structural reference; its shadcn/Lucide dependencies and demonstration data are not suitable to import into this project.

## Goals / Non-Goals

**Goals:**

- Give the public site, signed-in workspace, model details, and API documentation distinct routes and page compositions.
- Preserve existing customer operations, API contracts, authentication boundaries, one-time Key display, wallet accounting, and history.
- Rebuild the visual system and all customer-facing copy around the supplied warm-paper direction.
- Make available model supplier marks recognizable when a trustworthy brand asset and catalog match exist; retain a consistent MingCute fallback.

**Non-Goals:**

- Change customer or administrator backend behavior, database schema, provider routing, model permissions, billing, or deployment topology.
- Add a browser model playground that sends billable requests or asks customers to paste a business API Key into the browser.
- Rebuild the administrator console, public site root, or payment callback gateway.
- Add testimonials, customer logos, model counts, performance claims, or provider availability claims that the project cannot verify.

## Decisions

### 1. Route the public surfaces inside the existing ToC mount

Use /workspace/ for the public product home, /workspace/app/ for authentication and the customer workspace, /workspace/app/models/{modelId} for model details, and /workspace/docs/ for public documentation. Keep /workspace/verify-email and /workspace/reset-password as the existing email flows. The customer app continues to check the current session at /workspace/app/ and lands authenticated customers on the model catalog.

This uses the already published static mount and its SPA fallback instead of taking over the domain root or adding another service. Keep Vite's /workspace/ production base. Package image assets through Vite so they land under /workspace/assets/ and use the existing static asset route. Update the verification success redirect to /workspace/app/; otherwise the newly public homepage would become the post-verification destination.

Alternatives considered: put the new home at /workspace/home/ and leave the current app at /workspace/. The user chose the public home at /workspace/, so the customer workbench moves to /workspace/app/. Adding a second host or changing the domain root would affect deployment boundaries outside this task.

### 2. Separate page compositions while retaining current API calls

Split the current App composition into public-site, documentation, authentication, workspace-shell, catalog, model-detail, keys, usage, and account-security views. Use the existing React/Vite setup and lightweight pathname/history handling; do not add a routing package for these fixed routes. Direct model-detail links load the existing customer model catalog and resolve the selected public model ID from that response. Unknown or no-longer-open IDs show a not-available state and a return link.

The public home contains a concise product explanation, a live-text API example with placeholders, and links to the workspace and docs. The docs page is independent and public; it documents only existing public interfaces and current model capabilities, with snippets using <YOUR_API_KEY> and model placeholders or IDs from the open catalog. Model detail shows only existing catalog facts, capability limits, prices, and copyable examples. It does not execute a model call.

Inside the signed-in app, replace the current permanent left sidebar plus catalog-and-sticky-detail arrangement with a compact top navigation and page-specific content layouts. Keep the model catalog as the post-login default. Make model detail a separate screen with a direct URL and a return path. Preserve Key creation, one-time secret display and clearing, disable confirmation, wallet balance, reservations, usage filters, pending review, unknown usage, and account logout in their respective flows.

### 3. Apply the Claude warm-paper tokens and restrained motion

Map the style card into named CSS custom properties: warm paper #FAF8F4, white surface #FFFFFF, muted surface #F2EEE6, hairline #E5DFD5, ink #1C1917, secondary text #57534E, terracotta action #B84B2A, and forest-green secondary state #2F6F5B. Use Georgia / Songti SC for display headings and the existing system CJK sans stack for body and controls. Keep the palette in tokens, use sentence-case labels, and remove tracked-capital eyebrows.

Use the warm gradient scene only as a restrained landing-page visual, with no violet tint. Motion uses short CSS transform/opacity transitions and a single spring-like response on meaningful selection or entry. Do not add timed tabs, parallax, scroll-linked reveals, or an always-running card loop. Honor prefers-reduced-motion. Every control keeps visible focus, keyboard access, and a minimum 44px pointer target; data pages keep readable table/list density and explicit loading, empty, error, and full states.

Alternatives considered: install a motion library or copy the Watermelon dashboard stack. CSS already covers the requested small spring transitions, avoids another dependency, and the supplied style needs no dark dashboard theme. The Watermelon source uses shadcn components, Lucide icons, and demo values that would add dependencies and conflict with the requested MingCute set.

### 4. Use MingCute for interface icons and licensed supplier marks for models

Use MingCute line icons at rest and filled variants for selected navigation states. Include its Apache-2.0 notice in the ToC bundle. For model cards and details, map the public catalog's manufacturer/model identity to locally bundled supplier brand SVGs only when the match is clear. The existing repository SVGs come from LobeHub Icons, so retain their MIT attribution and trademark notice; use a verified first-party asset when one is available for a required supplier. Do not call a third-party icon-library file an official first-party asset. Fall back to a MingCute modality icon when no reliable brand match exists. Do not fetch logos from a runtime CDN.

### 5. Add a character mark as an optional companion to the wordmark

Keep the existing product name 星辰模型开放平台. Replace its current sparkle glyph only after the user chooses one generated character candidate. Propose these three directions, each emerging from the lower-left:

- 圆润星核 — connects to the existing 星辰 product name — a soft, rounded star-like body without pointed tips and one broad orbit feature.
- 安静小机器人 — connects to API access and account security — a compact rounded head with one broad visor.
- 发芽的种子 — connects to model creation — a seed-shaped body with one large rounded sprout.

The image-generation plan is six independent 1:1 candidates: A1/A2 for the star, B1/B2 for the robot, and C1/C2 for the seed. Use a warm-paper background and two clearly separated subject colors; keep the character readable at 32 × 32 with no text, scenery, texture, frame, or external shadow. Preserve all six outputs and wait for the user's selection before integrating one. This asset generation is deferred to the implementation stage because this OpenSpec proposal workflow is planning-only.

### 6. Rewrite all visible copy from product facts

Use humanizer-zh on every ToC surface, including the landing page, auth screens, documentation, catalog, detail, keys, wallet/usage, and account security. Start from existing route behavior, backend/CLIENT_API.md, and the available catalog contract; keep security notices and legal meaning intact. Remove decorative English eyebrows, redundant microcopy, placeholder marketing claims, fake customers, invented model examples, and metrics. Code samples are instructional content and retain exact syntax, paths, and security placeholders.

### 7. Planned file boundaries

- Keep toc-portal/src/App.tsx as the pathname/session entry and compose page owners rather than keeping all page markup in one component.
- Add toc-portal/src/landing-page.tsx, toc-portal/src/developer-docs-page.tsx, toc-portal/src/auth-panel.tsx, toc-portal/src/workspace-shell.tsx, toc-portal/src/marketplace-page.tsx, toc-portal/src/model-detail-page.tsx, toc-portal/src/keys-page.tsx, toc-portal/src/usage-page.tsx, and toc-portal/src/account-security-page.tsx.
- Add MingCute React SVG components under toc-portal/src/icons/ and only the required supplier marks under toc-portal/src/assets/model-icons/. Bundle asset URLs through Vite and retain the relevant Apache-2.0 and MIT/trademark notices in toc-portal.
- Rebuild toc-portal/src/styles.css around the page tokens and page-specific compositions. Update toc-portal/index.html metadata, toc-portal/src/App.test.tsx route/flow coverage, toc-portal/vitest.config.mjs with a same-origin JSDOM URL for browser storage assertions and direct-path tests, toc-portal/README.md, and the ToC section of README.md.
- Keep toc-portal/src/api.ts, backend files, deploy/volcengine routing files, package.json, and package-lock.json unchanged unless route verification demonstrates a concrete incompatibility. No dependency or API change is planned.

### 8. Keep the branch isolated from the current dirty worktree

The current checkout is on codex/redesign-admin-console and contains uncommitted administrator-console, backend, and test changes. Do not branch in that checkout. After this proposal is approved for implementation, create an isolated worktree under /Users/huangbing/.codex/worktrees/redesign-toc-workbench/star_proxy on branch codex/redesign-toc-workbench, attach it to the chat, and carry only this approved change's planning artifacts into it.

### 9. Follow current official React and Vite guidance

Keep React's component, conditional rendering, and event-state patterns aligned with the official React Quick Start: https://react.dev/learn. Keep the nested production path aligned with Vite 7's official build/base-path guide: https://v7.vite.dev/guide/build. Do not upgrade the locked React or Vite versions as part of this UI change.

## Risks / Trade-offs

- **[Risk] Existing bookmarks to /workspace/ now open the public home** → Put a prominent workspace entry in the public header and hero; document /workspace/app/ and mark the route change as breaking.
- **[Risk] Email verification could return a customer to the public home** → Keep verification/reset routes intact and change only the successful verification redirect to /workspace/app/.
- **[Risk] Model catalogue can change after a detail link is shared** → Resolve every detail URL against the current customer catalog and show an unavailable state instead of stale or guessed data.
- **[Risk] Supplier names may not map to a local logo** → Use brand SVGs only for clear matches and fall back to MingCute modality icons.
- **[Risk] The generated mascot could be hard to read at small sizes or alter the existing brand** → Generate the six approved variants as separate assets, keep the wordmark, and integrate only after the user selects one.
- **[Risk] New route handling may break static deep links or email flows** → Check each route through the existing Vite dev server and production Nginx fallback, including direct loads and refreshes.
- **[Risk] A visual rebuild could weaken authentication or one-time-secret behavior** → Keep API calls and credential state in the existing auth/Key owners and validate the current auth and Key regression flows.

## Migration Plan

1. Implement and review the site in the isolated ToC worktree; keep the administrator-console worktree untouched.
2. Update the ToC source, route entry points, bundled icon assets, README guidance, and existing frontend regression coverage.
3. Verify local build and customer flows, then verify production-style static routes for /workspace/, /workspace/app/, /workspace/app/models/{modelId}, /workspace/docs/, email verification, password reset, /health, /api/*, /api/internal/*, and console routes.
4. Do not deploy as part of this change. If the new build must be rolled back, restore the prior ToC frontend artifact and deployment config; no database or backend migration is planned.

## Open Questions

None that block planning. The six mascot candidates and final mascot selection are design-stage choices; the app can retain its existing wordmark until one is selected.
