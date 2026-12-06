# Improve

Run this after the review fixes and before the merge.

1. Look at what went wrong on this change: the review's findings, what the person
   corrected and what the checks caught.
2. Compare each mistake with the log at the end of this file.
   - If it is not in the log, add it as one line.
   - If it is in the log, it has happened twice. Add the correction to `AGENTS.md`, or
     suggest a change to `docs/agents/STANDARDS.md` for the person to make. The review
     reads `STANDARDS.md` and does not read `AGENTS.md`. If a tool can catch it, add it to
     the checks instead. Then remove its line from the log.
3. Remove any instruction that is out of date. Don't remove or weaken a check; ask first,
   as `docs/agents/CHECKS.md` says.
4. Improve this file, so that the next round makes a better change. Keep this as the last
   step.

## Mistakes seen once

Add one line per mistake at the end: the date and what went wrong.

- 2026-12-05: a fix that swapped in the SDK's own HTTP client brought in its default of
  following redirects, which broke the rule of one request per call.
- 2026-12-05: a function's spec named the failure it raises, and one path let another
  exception through (`fetch_engine_load`, a missing gauge).
