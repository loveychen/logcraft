# Changelog

## 2026.12.25

- Fixed sync and async retry-on-filtered-error and reserved-field collisions.
- Separated call inspection and emission policy; inspect signatures once and
  share the same behavior across wrappers.
- Added argument/result/error capture controls, shallow named redaction and
  optional body duration.
- Added class/static descriptor handling and restored bound logger contexts.
- Made configuration explicit, reconfigurable and non-destructive by default;
  added structured stdlib LogRecord fields, safer formatting and optional backend
  coverage.
- Added regression and backend integration tests, Python CI matrix, reproducible
  microbenchmark, explicit tag release workflow and bilingual migration guide.
- Added runnable examples and a sourced comparison of the direct and adjacent
  projects, with an explicit roadmap of features not implemented yet.
