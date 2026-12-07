# KIP v2.0 frontend architecture

React, TypeScript, Vite and Tailwind provide the shell and design tokens. TanStack Query scopes document, dataset and history queries to the authenticated workspace. Recharts consumes deterministic calculation records. Mermaid renders bounded graphs in strict mode, and Markdown supports GFM and KaTeX with untrusted HTML disabled.

| Area | Implementation |
|---|---|
| Application shell, desktop and mobile navigation, onboarding, system settings | `frontend-web/src/app/App.tsx` |
| Overview activity chart, metrics, recent documents and quick actions | `frontend-web/src/features/Overview.tsx` |
| Chat, agent, analytics and library screens | `frontend-web/src/features/` |
| Shared controls, document scope, citation dialog and response blocks | `frontend-web/src/components/` |
| API client, session restore, workspace selection | `frontend-web/src/services/` |
| API contracts and light/dark theme tokens | `frontend-web/src/types/api.ts`, `frontend-web/src/styles/index.css` |
| Production build and same-origin serving | `docker/Dockerfile`, `backend/app/main.py`, `render.yaml` |

The browser keeps an opaque, HTTP-only session cookie and stores only the selected workspace ID in local storage. The server checks a workspace grant on each request. The original workspace token API remains available. Existing browser token records migrate after successful credential validation. Workspace switches unmount the previous screen, cancel its requests and remove its query data.

Conversation and agent report history is bounded and stored in the workspace SQLite database. Agent citations reference evidence actually passed into synthesis. The passage inspector helps the reader compare the cited text with the claim.

Development forwards `/api` and `/health` through Vite. In the production layout, FastAPI serves the built site and API on one origin. [Deployment guide](deployment.md)

The design refresh draws on the supplied desktop, storyboard and mobile concepts. The overview uses the latest index dates available for current documents. Chat shows source filenames beside answers. Analytics puts dataset and worksheet controls beside the calculation area, and mobile presents the six destinations in a bottom navigation bar.
