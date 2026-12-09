# KIP v2.0 frontend architecture

The primary client is React and TypeScript built with Vite, Tailwind styles and TanStack Query. Recharts and Mermaid render typed charts and diagrams. The production bundle runs from FastAPI on the same origin. A Vite proxy targets loopback FastAPI in development.

| Area | Implementation |
| --- | --- |
| Application shell, onboarding, settings and workspace menus | [App.tsx](../frontend-web/src/app/App.tsx), [WorkspaceControls.tsx](../frontend-web/src/components/WorkspaceControls.tsx), and [WorkspaceMenu.tsx](../frontend-web/src/components/WorkspaceMenu.tsx) |
| Stable routes and browser history | [navigation.ts](../frontend-web/src/app/navigation.ts) |
| Product screens | [Overview, Chat, Agent Studio, Data Intelligence and Library](../frontend-web/src/features) |
| Shared provenance and response rendering | [UI components](../frontend-web/src/components) and [response blocks](../frontend-web/src/components/ResponseBlockRenderer.tsx) |
| API, authorization and persistent job control | [Services](../frontend-web/src/services) and [typed API contracts](../frontend-web/src/types/api.ts) |
| Responsive layout and semantic themes | [Styles](../frontend-web/src/styles/index.css) |

Browser navigation and draft state preserve the selected workspace and conversation across refresh. React uses same-origin HTTP-only session grants for workspace access and scopes data queries by workspace. A reconnect is required when access is invalid or revoked. Transient server failures can be retried without clearing the session. Workspace recovery is controlled from Settings and the workspace menus.

Knowledge Chat restores and searches paginated conversations, reconciles explicit document selections, streams real processing phases and renders the validated final turn with evidence and coverage. Source inspection uses readable names and locators. Document Library tracks stable IDs across pages and filters. A visible confirmation precedes deletion, with pending state and individual failure handling when deleting multiple files. Status and Settings surface queue and storage issues with the effective deployed profile.

The [browser acceptance suite](../frontend-web/e2e/workspace.spec.ts) uses the production bundle and an isolated FastAPI backend, SQLite state and Chroma index. Scripted providers exercise integration without a network provider. The [demo guide](DEMO_GUIDE.md) uses synthetic workspace material. The [legacy Streamlit client](deployment.md#legacy-streamlit-client) remains available for older workflows.
