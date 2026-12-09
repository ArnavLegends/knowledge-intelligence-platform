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

## Maintainer publication

Run these PowerShell commands from the repository root with authenticated Git and GitHub CLI access. Stop if the checkout has changes, the remote is different, or Git reports divergence or an error.

```powershell
git switch release/kip-v2.0
git status --short --branch
git remote get-url origin
gh auth status
git fetch origin --tags
git rev-list --left-right --count origin/release/kip-v2.0...HEAD
git diff --check origin/release/kip-v2.0..HEAD
git log --oneline origin/main..HEAD
git ls-remote --tags origin refs/tags/v2.0.0
```

Confirm that `origin` is `ArnavLegends/knowledge-intelligence-platform`, the remote release branch has zero commits missing locally, and v2.0.0 is available. Push normally and verify the remote branch SHA. Create a PR only if the lookup finds none.

```powershell
git push --set-upstream origin release/kip-v2.0
git ls-remote origin refs/heads/release/kip-v2.0
gh pr list --base main --head release/kip-v2.0 --state open
gh pr create --base main --head release/kip-v2.0 --title "KIP v2.0.0" --body-file docs/RELEASE_NOTES_V2.0.0.md
```

Use the actual PR number in place of `0`. Check the PR and its reviewed head, verify CI passed on that revision, and satisfy any required reviews or branch protections before merging. Use the repository's allowed merge strategy.

```powershell
$pr = 0
$reviewedHead = gh pr view $pr --json headRefOid --jq .headRefOid
gh pr checks $pr --watch --fail-fast
gh pr merge $pr --merge --match-head-commit $reviewedHead
git fetch origin --tags
$releaseCommit = gh pr view $pr --json mergeCommit --jq .mergeCommit.oid
git merge-base --is-ancestor $releaseCommit origin/main
git show "$($releaseCommit):README.md"
gh run list --branch main --commit $releaseCommit
```

Confirm the merge commit is on `origin/main`, its README is the reviewed release README, and CI on the integrated revision is green. Confirm locally and remotely that the tag remains available before creating it.

```powershell
git tag --list v2.0.0
git ls-remote --tags origin refs/tags/v2.0.0
git tag -a v2.0.0 $releaseCommit -m "KIP v2.0.0"
git push origin refs/tags/v2.0.0
git ls-remote --tags origin 'refs/tags/v2.0.0*'
gh release create v2.0.0 --verify-tag --title "KIP v2.0.0" --notes-file docs/RELEASE_NOTES_V2.0.0.md
gh release view v2.0.0 --json url,tagName,isDraft
```

Record the verified merge commit, CI result and release URL as the publication record. [PR checks](https://cli.github.com/manual/gh_pr_checks) · [PR merge](https://cli.github.com/manual/gh_pr_merge) · [Release creation](https://cli.github.com/manual/gh_release_create)
