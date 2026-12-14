# tgext.altcha development plan

This checklist records the agreed scope, implementation order and outstanding
verification. Update it as work is completed. The current development tree provides a
working TG2 integration with an internal PoW service, Beaker replay
backend and optional native TW2 field/validator, with measured initial
difficulty, Chromium fixture, Debian 13 uWSGI fixture and Debian package build and
installed core/TW2 test scenarios verified; actual consumer/deployment
and release qualification remain outstanding.

## Agreed baseline and design

- One distribution, `tgext.altcha`, for TurboGears2 and its pluggables:
  ordinary HTML forms, optional TW2 integration, AJAX and custom HTTP clients.
- Python 3 only, with a declared minimum of 3.10; develop and qualify on Python
  3.13, primarily Debian 13 (Trixie). Verify the lower supported Python versions.
  Python 2.7 and any temporary PoW v1 solution for legacy deployments are
  separate projects, not compatibility layers in this package.
- TurboGears2 >= 2.5.0 and tgext.pluggable >= 0.8.5. Prefer their standard
  configuration, lifecycle, URL generation, and resource facilities. Use
  `tgext.pluggable.plugged()` to detect whether the component is plugged.
- Public server API: `create_challenge()` and `verify_solution()`. Keep service
  instance access internal; associate state with the current TG2 application.
  Do not expose redundant initialization or service accessor APIs.
- ALTCHA PoW v2 only: use the upstream Python `altcha` library (baseline 2.5.0)
  without maintaining a parallel cryptographic implementation. No Sentinel.
- Start with deterministic PBKDF2/SHA-256 (default), SHA-384 and SHA-512.
  Difficulty and counter range are configurable; the approved initial profile
  is cost 1000 and inclusive counter range 1000..4000, based on measurements.
- Use the vendored, security-maintained upstream widget: ALTCHA 3.9.0,
  commit 9139b1d851633ee942743789724d8b849df6fc44, with local resources.
  Preserve upstream widget defaults unless explicitly overridden for integration.
- Mandatory signed expiration; default challenge TTL 180 seconds. Optional
  signed application context. Issue dynamically without recording issued
  challenges; consume verified challenges atomically before reporting success.
- Replay storage: Beaker file (baseline 1.13.0) for the first release, then
  Redis/KeyDB, then optional uWSGI native cache. Fail closed; no silent fallback.
- TW2 is an optional `tw2` installation extra, with the field and validator in
  this distribution. No mandatory SQLAlchemy, Redis, uWSGI or TW2.
- Distribute via pip and Debian source/binary packages. Project code is
  LGPL-3.0-or-later; retain third-party licenses and provenance. Alternative
  commercial licensing is a separate arrangement.

## 1. Foundation and packaging

- [x] Establish the supplied Git skeleton as the shared starting point.
- [x] Correct `project.keywords` and use a native PEP 420 `tgext` namespace.
- [x] Declare the Python version, core dependencies and optional TW2 extra.
- [x] Remove the skeleton's demonstration logging and request wrapper.
- [x] Select the upstream PoW implementation and remove the legacy Python
  compatibility requirement.
- [ ] Keep Python metadata and README accurate as the implementation develops.
- [x] Build the foundation wheel and source distribution; verify metadata,
  vendored resources and installations with and without the TW2 extra in
  Python 3.13.5 / setuptools 78.1.1.
- [ ] Qualify the completed package on supported Python versions and actual
  Debian package versions; repeat the artifact and installation tests as new
  modules and resources are added. Account for tgext.pluggable 0.8.5's
  dependency on `pkg_resources` when testing newer setuptools versions.
- [x] Audit the bundled ALTCHA JavaScript, worker and WASM licenses; retain
  original notices and pinned provenance for the identified dependencies.
- [ ] Review non-vendored runtime dependency licensing and consider
  contribution/licensing terms that allow alternative licensing.

## 2. Configuration and PoW adapter

- [x] Define and validate the PoW settings from a TG2 configuration mapping
  using the standard TG2 integer converter. Current keys are
  `altcha.hmac_secret`, `altcha.algorithm`, `altcha.cost`,
  `altcha.counter_min`, `altcha.counter_max`, and `altcha.challenge_ttl`.
  Require a non-empty secret (generate a high-entropy secret for deployment).
  Default to PBKDF2/SHA-256, cost 1000, inclusive counter range 1000..4000
  and a 180-second TTL. Reject invalid explicit overrides.
- [x] Wrap upstream PoW v2 challenge creation and proof verification, requiring
  secure randomness, authenticated parameters and expiration, and upstream
  constant-time signature verification. No custom cryptography or v1.
- [x] Bound encoded payloads to 8192 bytes and signed metadata to 1024 bytes.
  Reject ambiguous or malformed Base64/JSON, disallowed algorithm and
  parameter ranges, malformed signatures and solutions, missing expiry and
  unsafe key prefixes. Verification enforces the currently configured
  algorithm, cost and counter range; changes may invalidate outstanding
  challenges. Use upstream full verification, not the optional fast path.
- [x] Return internal proof results using a verified challenge's canonical
  HMAC signature as its representation-independent identifier. Context and
  expiry are returned only after successful proof verification. The result
  does not mean the challenge has been consumed.
- [x] Add tests for the three PBKDF2 algorithms, signed parameter tampering
  and expiration, unsafe prefixes and correct derived keys for wrong counters
  (GHSA-rx38-p542-v527). Test expiry binding relevant to GHSA-6gvq-jcmp-8959
  and alternate payload representations. Exercise the vendored PBKDF2 worker
  in Node.js using Web Crypto and the widget's actual Base64 encoding.
- [x] Attach settings and the service to the standard TG2 configuration and
  application lifecycle; distinguish initialization failure from an
  unconfigured consumer. Establish initial cost/range defaults from measurements.
- [ ] Assess the optional upstream fast verification path only if needed.
- [ ] Review widget UTF-8 compatibility with upstream. The 3.9.0 widget uses
  `btoa(JSON.stringify(payload))`, so current signed metadata is restricted
  to a flat record of ASCII text/keys, safe finite numbers, booleans and null.
  This restriction applies to context metadata, not other form data. The
  ASCII restriction is approved for now. Consider proposing an upstream
  patch to encode JSON with TextEncoder and use byte-safe Base64 (a
  compatible btoa byte-string fallback, or Uint8Array.toBase64 when
  supported). Test Unicode keys and values, including supplementary code
  points, and validate browser compatibility and Python interoperability
  before removing the restriction. Avoid a locally diverged widget build.

## 3. Server service and results

- [x] Implement the internal service with a common verification and replay
  consumption path for every future consumer.
- [x] Use mandatory authenticated expiry (default 180 seconds) and optional
  signed context via the upstream `data` field. Expected context is a
  trusted server-side value: None means no requirement; a dictionary
  requires an exact match (JSON booleans are distinct from numbers).
  Context supplied by the client is not authorization.
- [x] Issue challenges without reading or writing replay storage.
  Authenticate and verify proof and context before consumption.
- [x] Return structured validation results with stable reasons for missing
  or invalid payload, invalid signature/solution, expiry, unsupported
  algorithm/parameters, context mismatch, duplicate use and storage failure.
  Expose metadata only after successful cryptographic proof verification.
  Mismatched context does not consume the challenge.
- [x] Report success only after atomic replay consumption completes.
  Application rollback cannot revive the challenge.
- [x] Bind the service to the standard TG2 application lifecycle and provide
  the two package-level public operations. Test unavailable/unconfigured
  service, per-application configuration and real WSGI requests.

## 4. Replay storage contract and Beaker file backend

- [x] Define `consume(challenge_id, expires_at)` with explicit consumed,
  already used and expired results, and StorageError for failures.
  Use the authenticated challenge signature as the stable identity.
- [x] Use Beaker FileNamespaceManager's exclusive namespace lock and atomic
  file replacement. Qualify namespace identifiers by the canonical private
  storage directory to avoid sharing a synchronizer between different apps.
  Compute PoW outside the storage lock; reject any in-process mutex fallback.
- [x] Strictly read and validate the namespace, preserving evidence on
  missing/corrupted data and access errors during normal consumption.
  Initialize absent evidence only on startup; never silently discard
  unreadable existing data. Handle lock, write and release errors fail closed.
- [x] Retain entries until signed absolute expiration and recheck expiry
  under the lock and after writing. Coordinate opportunistic cleanup using
  the last cleanup timestamp persisted in the namespace. Reject wall-clock
  rollback across that timestamp to avoid reviving cleaned-up proofs.
- [x] Provide replay directory and cleanup interval settings
  (`altcha.storage_dir`, `altcha.storage_cleanup_interval`, default 60
  seconds). Require an application-owned private directory. Document tmpfs,
  POSIX locking, shared local storage and the accepted complete-loss risk
  in `docs/replay-storage.md`.
- [x] Test local thread/process contention, inherited pre-fork storage,
  storage separation, serialization-independent identity, expiry during
  contention and writing, cleanup, corrupted/missing evidence, permissions,
  lock/write/release failures and worker termination before atomic replace.
- [x] Prepare and locally run six real uWSGI qualification profiles: prefork,
  lazy-apps, threads, gevent, recycle, cheaper (spare). Require observed
  independent worker identities, actual same-worker overlap, exactly one
  replay winner, retained independent evidence and lifecycle events.
- [x] Qualify the five non-Gevent profiles with the maintainer's
  Debian/Python/uWSGI packages on a separate development machine.
- [x] Strengthen the qualification runner to detect request-local leakage
  across yields and Python tracebacks after HTTP success. Fix the Gevent
  fixture startup order using early standard monkey patching.
- [ ] Repeat the corrected Gevent qualification on the maintainer's
  Debian/Python/uWSGI packages. The original Gevent HTTP/replay PASS was
  invalidated by registry cleanup errors in the server log.
- [ ] Verify production filesystems and application-specific deployment
  configuration, including busyness cheaper/Emperor if used.

## 5. TG2 integration and HTTP endpoint

- [x] Use TG2's ConfigurationComponent and the compatibility AppConfig
  config_setup hook, with service state in the active app's configuration.
  Fail startup on invalid settings or unavailable replay storage. Use the
  standard plugged() check; protection policy belongs to each consumer.
- [x] Mount under the default appid altcha, supporting the pluggable's
  configured custom mount. Make the existing public directory a package
  discoverable by the standard static adapter.
- [x] Provide a dynamic GET challenge endpoint with no-store/no-cache
  headers, optional bounded client-requested JSON context and no public
  verification or consumption endpoint. Reject malformed input and
  non-GET methods; consumers determine the expected context server-side.
- [x] Test real TG2 WSGI applications with modern and legacy configurators,
  custom nested mount points, SCRIPT_NAME, repeated requests, local
  resources, invalid startup and isolation between multiple applications
  with compatible controller trees. Repeat with TW2 distributions absent
  and installed. Document the public API and standard URL helpers.
- [ ] Track the tgext.pluggable 0.8.5 process-wide controller mount hooks:
  earlier mount adapters can be applied to unrelated roots. ALTCHA rejects
  inactive/foreign mount URLs with a standard plugged()/mount_point()
  guard, but an unrelated root lacking a previous nested parent can still
  fail during upstream mounting. Reproduced with heterogeneous controller
  trees; assess upstream fix/newer releases rather than replacing its
  controller adapter.
- [ ] Qualify real user TG2/TW2 applications and production worker
  configurations with the user.

## 6. HTML, JavaScript and TW2

- [x] Serve the existing widget, worker, CSS and translation resources locally
  through standard tgext.pluggable static middleware and verify sample
  resource URLs and file contents in real WSGI tests.
- [x] Document the 3.9.0 bundle's style nonce mechanism and blob workers.
  Add a candidate CSP scenario with per-response nonce, WSGI header checks
  and browser securitypolicyviolation monitoring; no automatic production
  headers or weakening of a host's CSP.
- [x] Verify browser module loading and candidate CSP in the maintainer's
  localhost Chromium fixture, including manual checkbox, automatic on-submit
  and invisible modes. Preserve upstream defaults and pass only explicit
  or integration-required options. Ordinary intranet HTTP failed the secure
  context check as expected; the mobile benchmark ran in a secure context.
- [ ] Qualify actual HTTPS deployments and host-specific CSP policies;
  do not add cryptographic fallbacks.
- [x] Add an opt-in expiration handler calling the unchanged upstream
  widget's reset() after EXPIRED, restoring UNVERIFIED and clearing its
  payload without solving in the background. Add a Node.js regression
  test for the handler and document the HTML/AJAX integration.
- [x] Exercise TW2 redisplay after validation/consumption failures with
  real WSGI requests, preserving eligible input values and never
  redisplaying a submitted proof.
- [x] The maintainer ran the optional Playwright/Chromium smoke test for the
  three form modes, expiry, no background solving and TW2 redisplay, both
  with and without the candidate enforced CSP; both passed.
- [ ] Verify actual consumer forms, passwords and file uploads.
- [x] Implement optional `AltchaField` and `AltchaValidator` over the shared
  service. Use standard TW2 FormField, Validator, JSLink resource,
  compound field names, translation hook and signed context. Leave
  unconfigured widget options at upstream defaults. Support Kajiki,
  Genshi, Mako and Jinja2 templates. Keep TW2 imports out of the core
  service. Document TW2 integration and middleware placement.
- [ ] Test real customized registration (tgapp-registration 0.9.7) and password
  reset forms (tgapp-resetpassword 0.2.7), plus DareProcessFormData as a
  consumer, without copying or changing its proprietary code.
- [x] Provide a reproducible static benchmark using disposable challenges
  and the unchanged vendored widget. Compare equal nominal workloads with
  different cost/counter combinations, record raw browser timings and
  worker settings, and isolate server issuance/verification timings.
  Include development tools and licenses in source distributions; no
  production challenge endpoint or configuration changes.
- [x] Run browser benchmark on desktop and mobile clients (324 successful
  measured cases). Approve and implement initial difficulty defaults.
  Recommend four workers without overriding the upstream widget default.
- [ ] Measure the actual deployment server and investigate slower-device
  latency tails as needed; tune defaults only with additional evidence.

## 7. Release qualification and Debian packaging

- [ ] Document installation, plugging, required configuration, secrets,
  supported algorithms, storage setup/limitations, secure contexts,
  integration examples for HTML, TW2 and AJAX, and verification result handling.
  PoW raises automation costs; it does not prove a human is present and does
  not replace CSRF protection, authentication or authorization.
- [x] Prepare Debian source/binary packaging: source `tgext.altcha`
  (3.0 (quilt), version 0.0.1-1), binary `python3-tgext.altcha`,
  Maintainer NemaChybu team APT archive <maintainers@nemachybu.cz>.
  Use the archive's explicit dependency names, with `python3-tw2.core`
  and `python3-tw2.forms` in Suggests; dynforms is not required.
  Include the local widget resources and licensing notices; build without
  network downloads. Provide orig tarball helper and autopkgtests.
- [x] Maintainer built the actual Debian source and binary packages using
  debuild (including Lintian), signed them and pushed the repository
  to GitHub and the private server. The installed-core and installed-tw2
  scenarios ran against the system-installed package; reported output
  contained only test-fixture messages and upstream TW2 syntax warnings.
- [ ] Verify the actual Debian binary package in a clean core-only installation
  without the suggested TW2 packages. The analogous local Python package
  tests without TW2 have already passed. See docs/debian-packaging.md.
- [ ] Complete practical user-environment tests and the automated regression
  suite; distinguish code inspection, local tests and real deployment results.
- [ ] Review upstream release/advisory status, resolve release blockers and
  produce the first usable release.

## 8. Immediately after the first release

- [ ] Optional Redis/KeyDB backend: native atomic SET NX EX or suitable absolute
  expiry, expiration rounding, fail-closed failures, no early eviction,
  documented shared-instance/failover behavior and optional dependencies.
- [ ] Test Redis/KeyDB concurrency, expiry, unavailable/full stores and
  deployment; update packaging and documentation.

## 9. Deferred work

- [ ] Optional uWSGI native cache backend using conditional cache_set and
  native expiration/sweep_on_full; support master=true/false and Emperor
  vassals without changing Emperor configuration, reject unsafe eviction or
  clearing, and test capacity/failure/recycling behavior.
- [ ] Optional additional algorithms (scrypt, Argon2id) and probabilistic PoW.
- [ ] Challenge issuance rate limiting, form-specific policy, dynamic
  difficulty, security hooks and optional session binding.
- [ ] Inject ALTCHA into existing TW2 forms without redeclaring them.
- [ ] Assess external client components, CORS, authenticated remote
  verification and additional storage backends only if real needs arise.

Explicitly out of scope: PoW v1, Sentinel, issued-challenge history,
long-term replay records or count limits, non-atomic replay protection,
Beaker memory, SQLAlchemy/ORM and migrations, mandatory external services,
automatic protection disabling, background challenge recalculation and
custom cryptographic algorithms.

## Preliminary verification (not release qualification)

- Vendored 3.9.0 assets and license were byte-compared with the upstream tag.
- Upstream Python 2.5.0's complete unittest suite passed (108 tests); a local
  Node.js interop test with that widget's JS library passed for all three
  PBKDF2 variants and both verification paths. These are not yet tests of
  tgext.altcha.
- Basic Beaker 1.13.0 exclusive-lock tests yielded one winner for 64 attempts
  with 8 threads and, separately, 8 processes; its namespace-keyed synchronizer
  registry was confirmed. The final storage adapter still needs testing.
- Packaging of the baseline after the namespace fix passed with Python 3.13.5
  and setuptools 78.1.1 and with Python 3.12 and setuptools 84.2.1.
  Side-by-side installation/import with TG2 2.5.0 and tgext.pluggable 0.8.5
  passed on Python 3.13.5 with setuptools 78.1.1.
- The foundation wheel and sdist contained all 251 vendored widget files.
  Installation with the declared minimum core dependencies succeeded on
  Python 3.13.5, without TW2; installing the TW2 extra added tw2.core 2.3.0
  and tw2.forms 2.2.6, both importable. Both installations passed pip check.
- The internal PoW adapter and settings regression suite passed (24 tests)
  on Python 3.13.5 using upstream `altcha` 2.5.0, including a Node.js test
  against the unchanged vendored PBKDF2 worker.
- The suite expanded to 59 passing tests on Python 3.13.5 with Beaker 1.13.0
  and upstream altcha 2.5.0. Local threaded and multiprocess storage tests
  each accepted one of 64 competing uses; pre-fork inheritance, lock wait,
  interrupted writes and service-level replay/context handling also passed.
  Browser end-to-end checks and production worker deployment tests remain
  outstanding.
- The suite expanded to 66 passing tests on Python 3.13.5, TG2 2.5.0 and
  tgext.pluggable 0.8.5 (with TW2 packages absent and installed), including
  actual WSGI startup, challenge endpoint, static resources, public API,
  failure conditions, mount/prefix handling and replay. The upstream
  heterogeneous nested controller layout problem is documented separately.

- The suite expanded to 75 passing tests on Python 3.13.5 with tw2.core
  2.3.0 and tw2.forms 2.2.6, including four real TG2 WSGI/TW2 template
  engine tests, validator results and the opt-in expiration handler
  in Node.js. The Playwright browser smoke test was prepared but not
  executed; secure-context, browser/CSP, real consumer and production
  worker qualification remain outstanding.
- Rebuilt wheel and sdist with setuptools 78.1.1: both include all 251
  unchanged upstream files, both integration JS modules and all TW2
  templates. The sdist includes regression tests and docs; the wheel
  excludes those development files. All four WSGI/TW2 scenarios passed
  against the installed wheel. With TW2 removed, 67 tests passed and
  8 optional tests skipped.

- The full suite now has 79 passing tests on Python 3.13.5, including
  three benchmark tests and a real WSGI CSP-header/nonce test. Node.js
  v24.24.0 solved all 27 default-matrix disposable challenges using the
  unchanged single-lane upstream PBKDF2 worker; these are not browser
  timings. On the test AMD EPYC 9V74 host, at one million nominal
  iterations the three-sample median wall times were approximately
  255/203/161 ms for cost 1000/5000/20000 respectively. The corresponding
  20-sample median adapter issuance times were 0.189/0.807/3.296 ms and
  verification times 0.220/0.858/3.318 ms, excluding storage/HTTP.
  These preliminary results illustrate fixed per-attempt overhead and
  increased server cost; they are not production default recommendations.
- Wheel/sdist rebuilt with setuptools 78.1.1: the source distribution
  includes the benchmark files and tests, and a fresh static export
  generated from it passed the Node worker smoke test. The wheel retains
  its runtime assets and excludes the development tools.
- Real browser/CSP execution remains outstanding; Chromium's executable
  was absent in this environment. The benchmark and extended smoke test
  are available for representative browsers and the maintainer's hosts.

- The maintainer measured Speedy (Ryzen 7 5700G, Chrome 158) and Infinix
  Note 30 5G (Dimensity 6080, Chrome 156). All 324 browser cases passed;
  four workers and cost 1000 yielded median 4-million-iteration wall
  times of 507.8/1091.4 ms respectively. Cost 1000 yielded median
  0.217/0.240 ms issuance/verification on Speedy. Initial server defaults
  approved: cost 1000, counter 1000..4000 inclusive, unchanged SHA-256
  and TTL 180. Worker defaults remain upstream; four is recommended.
- The maintainer reported both Chromium Playwright smoke checks passed
  (CSP=False and CSP=True). This qualifies the localhost fixture, not
  the actual consumer HTTPS/CSP deployment. A legacy empty tgext initializer
  from python3-tgext.command masked source-tree namespace imports; extending
  the namespace with pkgutil.extend_path resolved the development invocation.
  No shared initializer is added to the tgext.altcha runtime.
- The full Python 3.13.5 regression suite passed 86 tests with TW2
  installed; with TW2 removed, 77 passed and nine skipped. The wheel
  retained all 263 runtime resources and excluded the nested uWSGI test
  fixture; the sdist includes the qualification tools and tests.
- Local real uWSGI 2.0.31 compiled with Python 3.12.16 and Gevent 26.9.0
  passed all six profiles. Each same-proof burst had one winner; all
  independent proofs remained consumed. The recycle test observed a
  new PID in the originally accepting worker slot rejecting replay.
  Cheaper stats observed one worker, three concurrent workers at peak,
  then one again, with final replay rejection.
- The maintainer's separate Debian 13 development machine reported PASS
  on all six HTTP/replay profiles with 2.0.28-debian, Python 3.13.5 and
  Gevent 24.11.1. Each accepted one of 24 competing submissions, all 12
  distinct proofs and rejected their replays. Recycle replaced all four
  workers and rejected 24/24 replays; Cheaper scaled 1 -> 3 -> 1. Five
  non-Gevent logs were clean. Gevent logged 68 TG2 registry cleanup
  AssertionErrors after HTTP success, so its original PASS is invalid.
- Reproduced the Gevent registry problem by importing TG2 before calling
  gevent.monkey.patch_all() on Python 3.13.5/Gevent 24.11.1. Real local
  uWSGI 2.0.28/Python 3.12.16/Gevent 24.11.1 reproduced 66 tracebacks
  using the original fixture. Early monkey patching before TG2 import
  fixed it locally: all request-local markers, replay checks and Gevent
  overlap passed, zero tracebacks. No monkey patching in the runtime
  package; production Gevent apps must patch before TG2 imports.
  The strengthened runner without early patching failed on request-local
  context changes; with both fixes, all six real local uWSGI 2.0.28
  profiles passed with zero Python tracebacks. The Python 3.13.5 regression
  suite passed 89 tests with TW2 and Gevent installed; without those
  optional dependencies, 79 passed and ten skipped.
- The maintainer repeated the corrected Gevent profile on Debian 13
  (uWSGI 2.0.28-debian, Python 3.13.5, Gevent 24.11.1): both workers
  had active monkey patching; request markers and overlap passed,
  one of 24 competing uses succeeded, all 12 independent proofs passed,
  all replays were rejected, and the complete server log contained zero
  Python tracebacks. All six Debian fixture profiles are now qualified.
  Actual consumer deployments, filesystems and configuration remain to
  be qualified. See docs/uwsgi-qualification.md.
- Debian source format was verified by constructing and extracting a
  3.0 (quilt) source package. The Debian 13 dh-python 6.20250414 pybuild
  PEP 517 build, test and staged-install phases passed in an isolated
  Python 3.13.5 environment using setuptools 78.1.1 (89 tests, including
  TW2 and Gevent). Tests passed with a simulated regular tgext parent
  masking the namespace. Staging contained all 275 runtime resources
  including 251 unchanged upstream assets and 12 separate license notices,
  and no test bootstrap or development tools.
- The maintainer reported a successful signed Debian 13 source and binary
  build with debuild and Lintian. The installed-package scripts reported
  tgext.altcha 0.0.1 from /usr/lib/python3/dist-packages/tgext/altcha;
  the core WSGI scenarios and optional Kajiki/TW2 scenario emitted no
  failure or traceback in the supplied output. Messages about missing
  app_globals/helpers belong to the minimal TG2 fixture. SyntaxWarnings
  for old regular expressions and literal identity checks originate in
  the installed TW2 packages, not tgext.altcha. A clean Debian installation
  with no TW2 packages and actual consumer qualification are still pending.

## Development workflow

Use small, single-purpose commits with conventional prefixes, authored as
`ByCzech <byczech@malyjarda.cz>`. Deliver standard Git mbox patches
(`.patch.sh` suffix), and a cumulative mbox preserving individual commits
for multi-patch batches. Verify application against the agreed Git baseline
before delivery. Do not build on patches not yet confirmed applied.
