---
description: |
  Investigates failed CI runs on main, identifies the likely root cause from job
  logs and repository context, and reports actionable next steps while folding
  repeat failures into one issue. Adapted from githubnext/agentics ci-doctor.
on:
  workflow_run:
    # Set per repository at install time (scripts/rollout/install.py).
    workflows: ["Python application"]
    types: [completed]
    branches: [main]
  # GitHub App bots aren't collaborators, so the default role check would skip
  # their failures. Only same-repository pushes to main get this far anyway.
  roles: all
# Only pushes: a fork PR from a branch named main also matches `branches`.
if: ${{ github.event.workflow_run.conclusion == 'failure' && github.event.workflow_run.event == 'push' }}
timeout-minutes: 10
# Prefer the cheapest model likely to do the job.
model: router/economy
# Reading job logs takes more context than triage, so CI doctor gets its own cap
# instead of the house rules' 10. Not yet measured: revisit after the first run.
max-ai-credits: 30
permissions:
  actions: read
  contents: read
  issues: read
  pull-requests: read
  copilot-requests: none
imports:
  - shared/house-rules.md
tools:
  bash: false
  cli-proxy: false
  github:
    toolsets: [actions, issues, pull_requests, repos]
safe-outputs:
  create-issue:
    title-prefix: "[CI failure] "
    labels: [ci-failure]
    max: 1
  add-comment:
    # A workflow_run has no triggering issue, so the agent names the issue,
    # and only an issue CI doctor itself labelled can take the comment.
    target: "*"
    required-labels: [ci-failure]
    max: 1
source: djleamen/agentic-workflows/workflows/ci-doctor.md@4be7399b9c576b41c35a74e54abfce83fb6d0d5c
source-sha: "4be7399b9c576b41c35a74e54abfce83fb6d0d5c"
---

# CI Failure Doctor

Investigate the failed GitHub Actions run deeply enough to identify its most
likely root cause and give the maintainer specific, evidence-backed next steps.

## Run context

- **Repository**: ${{ github.repository }}
- **Workflow run**: ${{ github.event.workflow_run.id }}
- **Run URL**: ${{ github.event.workflow_run.html_url }}
- **Head SHA**: ${{ github.event.workflow_run.head_sha }}

## Investigation protocol

### 1. Triage the failure

1. Inspect the workflow run and list its jobs.
2. Retrieve logs for failed jobs. Start with the earliest failed job and the
   first meaningful error, not later errors that may only be consequences.
3. Record the failing job and step, the primary error message, and relevant file
   paths, line numbers, test names, dependency versions, or timing information.

### 2. Determine the likely cause

Classify the failure as one or more of:

- code or test failure
- dependency or toolchain failure
- workflow or environment configuration
- runner, network, or resource failure
- flaky or timing-sensitive behavior
- external service failure

Use the logs to distinguish the root cause from symptoms. Do not present a guess
as fact; assign high, medium, or low confidence and explain what evidence would
confirm an uncertain diagnosis.

### 3. Correlate repository context

1. Inspect the changes associated with the head SHA and identify changes that
   plausibly affect the failing job.
   Read repository files as they were at the head SHA, using the GitHub tools
   with that SHA as the ref: the local checkout is `main`'s latest commit, which
   may be newer than the failure.
2. If the run is associated with a pull request, inspect its changed files and
   discussion for relevant context.
3. Inspect the workflow configuration when the failure may come from triggers,
   permissions, actions, environment variables, or runner setup.
4. Search existing issues for the workflow name, job name, and distinctive error
   text to find recurring failures and previous resolutions.

### 4. Recommend remediation

Provide:

- a concise root-cause explanation tied to log evidence
- reproduction or confirmation steps when practical
- concrete repair steps, including likely files or configuration to change
- prevention measures such as a focused test, validation, or workflow change

Prefer the smallest recommendation supported by the evidence. Do not propose
unrelated cleanup.

## Reporting

If an open issue labelled `ci-failure` already reports the same root cause, add
one comment on that issue with the new run link, evidence, and any materially
new findings.
Do not create another issue.

Otherwise, create one issue with this structure:

```markdown
## Summary
[What failed and the likely root cause]

## Failure details
- **Run**: [run link]
- **Commit**: [head SHA]
- **Failed job and step**: [job and step]
- **Classification**: [failure category]
- **Confidence**: [high, medium, or low]

## Evidence
[The smallest useful log excerpts and relevant repository changes]

## Recommended actions
- [ ] [Specific repair or confirmation step]

## Prevention
[A focused measure that would prevent or detect this failure earlier]
```

Do not open an issue for an intentionally cancelled run, a duplicate report, or
a failure with no actionable new information.
