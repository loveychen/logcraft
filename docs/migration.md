# Migration from 2026.5.18 / 迁移说明

The refactor retains common public functions and normal flat event fields.
The following behavior changes are intentional.

1. **Explicit initialization.** Previously get_logger() configured root logging
   and created files. It now uses existing logging configuration. To get the old
   managed output, call setup_logging() explicitly. Existing outside handlers
   are preserved; for stdlib only, replace_handlers=True opts into legacy
   takeover. Loguru's default sink is application-owned.
2. **Configuration.** Repeated setup reconfigures managed sinks; invalid levels
   and backend names raise. Existing bound adapters retain their backend.
3. **Calls and errors.** A false filter never retries a business call; an ordinary
   logger failure is not raised by a wrapper. If you relied on logging exceptions,
   use explicit logger calls for that purpose. Ordinary business exceptions
   remain visible to the caller.
4. **Fields.** Colliding arguments get arg_ prefixes (including collisions with
   error_type or duration_ms), so result/error metadata is not overwritten.
   If parsing text, migrate to the structured LogRecord fields or Loguru extras.
5. **Filters.** Defaults are applied and positional-/keyword-only arguments
   supported. The virtual func_name refers to the event prefix. A filter is
   allowed to influence logging only; it still receives raw argument values.
6. **Classes.** Explicit exclude overrides include. Explicit include can wrap a
   private method. Class/static descriptors are now logged as well. Use no_log
   or exclude to suppress them. Arbitrary first arguments are no longer mutated.
7. **Privacy.** Capture defaults remain compatible; explicitly disable arguments,
   results and exception text for metrics-only events. Redaction is shallow and
   does not change arguments passed to the business function.

中文概览：原有常用 API 保留。应用入口应显式调用 setup_logging；
默认不覆盖外部日志处理器，get_logger 不创建文件。重复 setup 会更新自有输出。
过滤器不再导致重复执行，日志失败不会掩盖普通业务异常。与元数据冲突的参数
会以 arg_ 加前缀，静态/类方法也可以包装。敏感字段需主动选择不采集或浅层脱敏。

No version has been published as part of this refactor. Test your application
before updating its pinned dependency.
