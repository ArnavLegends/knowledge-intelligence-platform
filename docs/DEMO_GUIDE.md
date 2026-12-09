# KIP v2.0 demonstration

Start the [React application](deployment.md#windows-development) and use a new synthetic workspace. Use the browser fixture for repeatable UI acceptance and the configured model for a live run. Provider keys and recovery files belong outside screenshots and shared exports.

## Walkthrough

1. Inspect the Overview and create a workspace named **Library Planning**. Download a recovery file only if you intend to test reconnect.
2. In Document Library, upload short synthetic documents such as `library-access.txt`, `reading-room.md`, `volunteer-plan.txt` and `bookmobile-plan.txt`. Give each a distinct objective, date and recommendation. Observe the queue and wait for the files to be indexed.
3. In Knowledge Chat, ask “What changed in the reading-room plan?” Open a citation. Ask “Which proposal stands out across all the documents and why?” and inspect coverage. Follow up on the selected document, remove an unrelated source, and continue in the same thread.
4. In Agent Studio, choose comparison or evidence brief. Select two or more ready documents and inspect the trace and evidence beside the report.
5. Upload the sample below as `quarterly-revenue.csv`. In Data Intelligence, run a sum over `revenue` (66), then group by `quarter` to see the per-quarter results. Export the output if useful.
6. Open Settings or the workspace menu to inspect providers, storage profile, theme and workspace access. Check the same flow in a narrow browser viewport.

```csv
quarter,revenue
Q1,12
Q2,15
Q3,18
Q4,21
```

## Reproduce browser acceptance

Build the production frontend before running the Playwright suite. It launches FastAPI against isolated SQLite and Chroma storage and uses fixture providers. Set `KIP_SCREENSHOT_DIR` to a local output directory to request screenshot artifacts. [Browser tests](../frontend-web/e2e/workspace.spec.ts)

## Screenshots

These captures show the production build running against a synthetic demonstration workspace during Chrome acceptance.

![Knowledge Chat with a cited synthetic answer and a follow-up](assets/release/chat.webp)

| Workspace controls | Light mobile view |
| --- | --- |
| ![Workspace menu with switch and recovery actions](assets/release/workspace-menu.webp) | ![Knowledge Chat in a light mobile viewport](assets/release/mobile.webp) |

| View | Capture |
| --- | --- |
| Overview | [Indexed documents and activity](assets/release/overview.webp) |
| Knowledge Chat | [Cited answer and coverage follow-up](assets/release/chat.webp) |
| Agent Studio | [Six-document report and citation map](assets/release/agent-studio.webp) |
| Data Intelligence | [Computed quarterly comparison and chart](assets/release/data-intelligence.webp) |
| Document Library | [Processing queue and indexed inventory](assets/release/library.webp) |
| Workspace access | [Workspace menu](assets/release/workspace-menu.webp) |
| Settings | [Light appearance and system configuration](assets/release/settings.webp) |
| Mobile | [Knowledge Chat in a narrow viewport](assets/release/mobile.webp) |
