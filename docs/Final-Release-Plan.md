# KIP v2.0.0 release checklist

The release branch is `release/kip-v2.0`, and the target is `v2.0.0`. The v1.4.0 engineering baseline was `cdf3067`. The [engineering history](PROJECT_HISTORY.md) records work that followed. The [implementation tracker](IMPLEMENTATION_TRACKER.md) is the evidence and release-closure record.

## Stabilization scope

- Route implicit corpus ranking and distinguish response length from execution diagnostics.
- Continue a stored conversation when authorized corpus membership or generations change.
- Report task status, evidence coverage and citation validity independently.
- Provide immediate single and bulk deletion confirmation and functional workspace access menus.
- Preserve pending ingestion, quota recovery, source versions and durable data. Confirm the active local profile.
- Refresh current documentation while retaining historical research, original artifacts and negative results.

## Acceptance and publication

Verify the full deterministic backend and production-browser checks, and validate the frozen benchmark artifacts, docs links and deployment configuration. Record isolated live Gemini and Docker checks independently. Review the final tree for unintended files and private data. Coverage and capability claims must match the recorded evidence.

Publish through the reviewed release branch and pull request under repository protections. The stable tag belongs on the integrated release commit. Preserve existing history and immutable tags. Record the actual branch, checks, pull request, tag and release state in the tracker. An open cross-workspace defect, broken primary path, lifecycle corruption or required failing test blocks stable publication.

Post-release work follows the [maintenance policy](Maintenance-Policy.md). [Historical v2.0 batch plan](https://github.com/ArnavLegends/knowledge-intelligence-platform/blob/69ed769/docs/Final-Release-Plan.md)
