# Next-generation logging design

Goal: a decorator is observational, not a business retry or exception handler.
Keep the common API and readable output; this is a major internal rewrite with
explicit migration notes rather than a wholesale replacement of callers' API.

- Separate call inspection, filter invocation, captured fields and safe emission.
  Inspect signatures at decoration time; bind once per call, including defaults.
  Sync/async wrappers share the same policy. Logger failures must not mask return
  values or original ordinary exceptions; decorated calls execute exactly once.
- Preserve ordinary flat fields; disambiguate argument names that collide with
  event metadata. Add opt-in argument exclusion, error-message exclusion and
  duration, with no new mandatory dependencies. Do not promise nested-field
  secret redaction.
- Honor static/class methods, no_log, and explicit include/exclude consistently.
  Do not inject attributes into unrelated positional arguments.
- Explicit setup owns its handlers/sinks, safely reconfigures and validates
  backend/level; logger retrieval does not configure global application logging.
  Standard logging exposes a structured record property and skips formatting
  disabled levels. Keep Loguru optional.
- Add focused regression tests, backend integration tests, CI matrix and a
  manual tag-based release (no automatic publishing on a plain branch push).
  Keep current version until a release is approved. Document differences and
  build/test locally, no push or publish.

## Implementation plan
1. Add contract tests for retry, collision, filter signatures, logging failures,
   descriptor handling and capture options; verify they fail on the base.
2. Extract call policy, implement sync/async wrappers and class/context handling;
   run regression suite.
3. Add tests for configuration, event formatting, structured record and optional
   backend behavior; implement backend/config changes and run both suites.
4. Add README parity, changelog/migration, CI, explicit release workflow;
   lint, format, build and install the built wheel in a fresh environment.
5. Compare local baseline and refactor hot paths with fixed dummy logger and
   same Python; report actual measurements and limits. Deliver reviewed diff
   and source archive. Do not publish, push or change repository settings.
