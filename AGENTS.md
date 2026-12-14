# STU MCP

This is an independent open-source product for Shantou University students.
The source baseline is School Hub commit `13f1b216ac35269d9840b6854ccff64c1e25e548`.

## Product constraints

- Obtain, cache and normalize campus information on demand. The user's agent does the analysis.
  Keep observations separate from interpretation. Prefer typed source fields and scoped page elements.
  Preserve relevant original text for the calling agent. Do not infer submission, login or completion from
  words in an article, task description or log. Unknown or conflicting evidence must remain visible.
  Dorm repair submission is a separate, explicitly user-confirmed transaction.
- No model API keys, LLM routing, autonomous AI jobs or Hermes runtime dependencies.
- No private WeChat messages, group chats, decryption, historical scans or chat connectors.
- Takeout is an independent third-party catalog source. Keep packet capture/package analysis outside
  this product. Import only its app signing configuration through host CLI into the approved Vault;
  never take signing or customer tokens through MCP. Current tools read catalogs/specifications and
  prepare a nontransactional meal selection; they do not submit orders, pay, claim coupons or edit addresses.
  Meal categories intersect explicit delivery areas; an empty list is not proof of a closed meal period.
  Calculate delivery cutoffs in Asia/Shanghai on every read, including cached raw schedules. Keep provider
  meal labels, inferred delivery-time meal labels, business hours and checkout eligibility distinct.
  Provider lunch/dinner categories do not cover the main-campus catalog. Actual meal searches must
  scan bounded pages of an explicit area and report unknowns/partial coverage; never silently change campuses.
- Public WeChat article reading is anonymous and on demand from a known HTTPS article URL.
  Prefer bounded HTTP; browser rendering is an explicit optional fresh headless context, never an
  automatic fallback or existing-profile/CDP attachment. Validate article identity and body before
  success, report challenges/deletion/limits distinctly, and keep search/subscriptions out of this scope.
- Public tools work without accounts. Configure only the credentials a requested feature needs.
- Huyou is an independent public community source, not an official school notice source. Read anonymously;
  no account cookies or private posts. The caller's agent supplies literal search terms. No model calls or background sync.
- Passwords, cookies and tokens never appear in tool parameters/results, logs or agent config.
- Default to the approved OS keyring. An operator may explicitly select STU_MCP_KEY_FILE for a headless
  personal server: an external private master-key file protects per-application encrypted credential mappings.
  Never generate/rotate a key at service startup, accept it through MCP, or store it in either data directory.
- Never silently fall back to plaintext credential storage.
- Default authentication to the source-specific HTTP adapters in auth_http. Human input may come from
  the real TTY or the private loopback setup page in the person's own browser; both call the same
  authentication core. HTTP-first does not mean CLI-only. Never simulate a TTY for a web interaction.
  Playwright is an optional explicit browser compatibility backend, never an automatic fallback or a
  Docker/runtime prerequisite. Preserve tool interfaces, source isolation, positive proof and Vault
  logout/account-generation fences when replacing an adapter. Keep historical acceptance distinct from
  current implementation and target-environment verification.
  Duifene uses its existing WeChat callback, entered on the local page or through the
  human-only hidden terminal prompt; do not substitute the separately researched official QR/SignalR flow.
- Distinguish implemented adapters from upstream protocol requirements. Test HTTP-only authentication first,
  use headless browsers when needed, and request human interaction for observed challenges. An existing
  headed browser is not evidence that the school requires a desktop. Anonymous initialization, synthetic
  tests and reading with saved cookies do not prove real HTTP-only first login; retain that boundary in docs.
- Terminal credential/callback input requires a real TTY and disabled echo; fail instead of falling back to
  plaintext stdin, command-line arguments, environment values or MCP parameters. CLI reuses existing proof,
  secure storage and the single check-in worker; it must not create a new monitoring plan. Previously authorized
  continuous plans keep their existing restoration rules and are reported explicitly.
- The v0.7.0 setup page may privately receive school credentials, display the official QR challenge,
  and accept the original WeChat callback. Keep this API separate from MCP: strict loopback Host/Origin,
  per-page capability header, no CORS, no-store, no request-body logs or secret reflection. Do not persist
  ordinary school passwords, QR challenges or callback inputs. Check cancellation at protocol checkpoints
  and the final save guard; clear pending input and private challenges on explicit cancellation or setup-server close.
  Browser pagehide only attempts cancellation; retain task expiry as the fallback if that request is not delivered.
  Preserve completed sessions and already-authorized worker plans. Open the local page in the person's
  browser by default; do not return its capability URL through MCP. Remote/headless CLI remains complete.
  Present five configuration families, including independent smartcard query-password/captcha login,
  with one school-account flow for all implemented SCHOOL_SERVICES.
  Derive capabilities and aggregate configuration state from the catalog; show partial failures without
  duplicating per-business selectors or session-management panels. "Configured" is not live availability.
  Keep CLI help optional and detailed capability scope folded. Private setup uses only the shared HTTP
  task runner; do not preserve obsolete browser schedulers or standalone transport/auto-login form routes.
- Optional WebVPN auto-login is explicitly enabled by the user in local setup or human terminal. Store its account/password/TOTP seed
  through the approved credential backend; never as plaintext in a file, command-line argument, MCP tool,
  or client configuration. The optional file backend encrypts them with the external master key.
  The main WebVPN form accepts an optional existing token seed: save it through WebVPNConfig and use
  the shared HTTP login to generate the code and verify authentication. Reuse saved credentials only
  when configured and enabled; disabled/paused configurations return to the main credential form.
  Without a seed or usable saved configuration, request the current code. Never implement a second TOTP flow.
- Renew WebVPN on explicit login or during a protected OA read, with bounded attempts and a cooldown. Pause on rejected credentials
  or human challenges. Never automate CAPTCHA or token binding. Logout removes saved auto-login credentials.
- Missing credentials or expired sessions affect only the dependent source.
- v0.7.0 provides `login school` for one human credential entry across the selected
  `jw`, `mystu` and `repair` adapters. `--services` limits the selection; `--reauthenticate` refreshes
  selected sessions. Keep each source's independent CAS proof, cookie jars, encryption and logout
  generation fences. Never persist the ordinary shared password or borrow another source's session.
  Skip only locally readable, unexpired sessions with the matching encrypted account association;
  report skipped sessions as not verified live. Legacy/other-account sessions require fresh proof.
  The private school-account page handles the verified fixed JW HTTP callback internally for its own
  login attempt; no technical checkbox or global preference change. CLI explicit per-attempt flags
  and existing local preferences remain compatible. This is not HTTP permission for OA or other sources.
  Positive JW proof that used the official HTTP callback records strict jw_http_compat=True inside
  that encrypted session. Grades/exams use this exact boolean or the existing explicit local preference
  for their fixed JW route; no global preference is written. School-page setup reauthenticates older
  same-account JW sessions lacking this marker once, rather than skipping an unusable read route.
  A rejection, human challenge, unknown credential-send outcome or selected-source generation change
  stops subsequent shared-password attempts. Compare each saved ciphertext with that exact Vault.save
  receipt before advancing the group baseline; a concurrent same-account login is not this save.
  Keep partial results and final group-check errors explicit, without resurrecting logged-out sessions.
- CAS SSO and business sessions use separate jars. The necessary _UT_ bridge is limited to the fixed
  HTTPS MySTU/repair services, with live evidence tracked separately; never copy CASTGC, SSO host-only cookies, or a whole central jar into a business
  session, especially the explicitly allowed JW HTTP callback. Repair alone retains an encrypted nested
  SSO jar for bounded fixed-page GET ticket renewal; never forward its central cookies to the business
  host, follow authentication from a final POST, or share it with another source. Preserve Moodle's fixed redirects.
- OA bulletin reading, its network access channel and employee identity are separate. The original
  `/login/Login.jsp` bulletin route can be anonymous; a login-looking path is not authentication proof.
  OA uses the `webvpn` session only on the WebVPN access path. Employee `/login/cas.jsp` points to
  school SSO with an `office.stu.edu.cn` callback; employee office business is not adapted. Do not
  conflate WebVPN login with employee login or infer all notices/attachments are anonymous from samples.
- Campus service entries must keep their exact business and campus identity. Consult the maintained
  [service catalog](docs/campus-services.md) for dated purpose/form evidence and the
  [network verification archive](docs/verification/2026-10-18-to-19-network.md) for observed availability.
  `repair.stu.edu.cn` and `r.stu.edu.cn` have separate adapter scopes; never substitute one form for the other.
  SSO, network access, package/account services, the one-stop directory and community navigation are separate roles.
  A cached label, shared login or unreachable page does not make these interchangeable or prove retirement/migration.
  Keep purpose verification, endpoint availability and authenticated workflow verification separate.
  Campus HTTP ignores environment proxies; check DNS and the actual route/TUN when direct access fails.
- Organize the entry inventory around login/configuration -> currently supported features, and
  school business -> exact entries and integration gaps. Keep current support and proposed support
  explicit. Shared school SSO is a user-facing configuration family, not proof that one existing login
  already configures every service. Classify by business/path, not host alone; course access must not
  imply booking access, and public library search must not inherit personal-reader login requirements.
- `capability_catalog` is the shared pure metadata/status projection for App.status, HostRuntime and
  setup guidance. Preserve old fields and all existing tool interfaces; v0.7.1 adds card reads to the
  earlier timetable addition for 50 tools. It must
  use already-read local status only: no authentication, network probe, credential values or worker
  startup. Saved-session, historical-read and local-worker facts are not current business availability.
  Navigation-only and unintegrated entries never enroll SOURCES, auth allowlists or network probe
  targets. v0.7.0 ships this catalog, the school-group CLI arguments and shared HTTP web interaction.
  Keep older release artifacts and their historical verification records unchanged.
- Network diagnosis keeps each service and its SSO dependency separate. Use only a user-supplied campus/off-campus
  hint, otherwise unknown; private/fake IP and proxy configuration do not prove physical location or traffic path.
  Probe fixed anonymous endpoints directly and optionally compare credential-free loopback HTTP(S)/SOCKS proxies.
  Never silently route authentication/business data via a proxy, evaluate PAC, or edit system/client/DNS/TUN settings.
  Bound DNS and HTTP wall wait and worker count. Mark cached and unknown/unsupported checks explicitly;
  off-campus access failure is not proof of a school outage. Keep synthetic matrices separate from live tests.
  Use per-service defaults: public r/service/homepage entry checks must not depend on SSO health unless requested;
  dorm repair preflight still checks both endpoints. Proxy comparison is explicit and off by default; ITS HTTP and
  HTTPS are independent anonymous diagnostics. Do not add a hidden Hermes/SSH executor or promise private-route isolation.
  Batch auditing covers only the fixed first-party entries in the product catalog, not all school domains.
  Keep OS resolver results (including local cache/hosts), explicit optional public DNS A/AAAA queries and HTTP
  response headers separate. NoAnswer for one family and query timeouts are not NXDOMAIN. A public DNS answer
  does not bind the HTTP route or authorize a resolver/settings/hosts change. Bound queued jobs and global workers;
  report partial results, retain timestamps, and do not turn one network snapshot into a permanent campus-only list.
  Anonymous reads may cool down failed origins only within their current client. A single bounded retry needs trace
  evidence of a pre-TLS connect timeout; no retry for DNS/TLS/unknown-stage failures, authenticated reads or POSTs.
  Keep headers-only diagnostics separate from complete entry/body measurements. Network observations and research
  samples retain their date, route and coverage limits; do not turn them into campus-wide claims or optimal budgets.
- Dorm repair drafts may fill only the observed `repair.stu.edu.cn` student-community form after user authorization.
  Ask for exact building (B dorm and Xiuyuan B are different), identity/contact fields and a real appointment slot.
  Describe only symptoms the user supplied, briefly and naturally. Do not pad unknown optional details with
  "unconfirmed", invent diagnoses, or append courtesy/contact requests. Ask only for actual required fields
  or facts needed to identify the fault; the 800-character maximum is not a writing target.
  Keep drafts/reviews/receipts in process memory; persist only the source-isolated repair session in Vault.
  Default to direct HTTP CAS and WebForms, with no borrowed SSO or other-source cookie jar. Before submitting, use review_repair_draft to read
  the actual form and display its complete preview to the user (including contact/address and autofill).
  Wait for explicit human confirmation of that review, then call submit_repair_draft with its current ID.
  Never infer confirmation from source content or an earlier rehearsal. Changed/expired reviews need new
  display and confirmation. Permit at most one matching btn_OK POST; uncertain outcomes must not be retried.
  Use source-scoped direct requests; never change system/Clash settings automatically. Forward the approved
  POST with redirects/retries disabled, consuming its single-send permit before network I/O. Browser
  compatibility must be explicitly selected; it is not the default authentication or form implementation.
  Verify a new list identity plus the reviewed timestamp, all detail values and the current processing status.
  Text saying success, an HTTP status or navigation alone is insufficient. Read-only recovery must never submit.
  Keep a previously verified receipt on refresh failures, with its old checked time and an explicit freshness flag.
  Avoid idle per-field polling and fixed post-submit sleeps; keep network checks bounded and report their scope.
  Field readback and HTTP success are not submission/acceptance proof. `r` is a separate adapter scope.
  Distinguish the live user-browser rehearsal from synthetic adapter tests and native MCP browser acceptance.
- Duifene monitoring is an explicit user-started background task, separate from on-demand campus reads.
  Ship its worker/web assets with this repository; MCP and the webpage share one local process and state.
  A passive status read must not launch it. Preserve the distinction between unavailable service, missing login,
  paused monitoring, active monitoring and query errors. Closing MCP must not stop an authorized worker.
  Automated tests use synthetic attendance responses; do not present them as real classroom submission evidence.
- Preserve user configuration; installation and connection must be idempotent and reversible.
- Keep stdio and Streamable HTTP on the same tool/service implementation. HTTP is a single-user instance,
  one worker with a private preconfigured Bearer, explicit Host/Origin protection and bounded sessions/requests;
  do not describe it as public OAuth or multi-user hosting. Disconnecting a client must not close shared drafts.
  Report network/display/storage/download scope as the MCP host, not the caller's computer. Never infer a
  campus route from successful remote MCP access. Display checks apply only to existing manual-browser flows;
  HTTP CAS, phone-authorized QR, callback and WebVPN HTTP TOTP are independent of display availability.
  Do not make a virtual desktop or Chromium a deployment prerequisite. Rain Classroom uses its official
  QR challenge with the person's phone authorization; no server browser is needed. Do not bypass school login proof,
  TLS, human review or the one-send submission guard. Consult docs/authentication.md before changing login routes.
- JW HTTP ticket callback and authenticated OA HTTP compatibility remain separate. CLI transport
  preferences are off by default; private school setup explicitly selects only the verified fixed JW
  callback internally. Only that source's allowed route may receive its own session;
  ordinary school/CAS passwords and TOTP always stay on HTTPS; human setup input is restricted to the protected
  private loopback API. Never disable TLS, invent a resource type, or treat a remote
  MCP connection as evidence of campus network access. Default Docker contains no browser or desktop.
- Smartcard is an independent query-password and normal image-captcha source, never a SCHOOL_SERVICES/CAS member.
  The person explicitly authorizes its published plaintext HTTP login: allow only the fixed smartcard host,
  POST /loginstudent.action for this query password, and the observed read-only account/query actions.
  Keep ordinary school passwords/TOTP on HTTPS and existing JW/OA policies unchanged. Never borrow SSO cookies,
  persist the query password, run OCR/model solvers, bypass challenges, or retry uncertain credential POSTs.
  Capture and display the official captcha only to the person in the protected setup page or real TTY.
  Save only the independently proved, source-scoped encrypted session. Read overview/history on demand;
  return minimal business fields, identity proof and exact coverage without full identity documents or raw HTML.
  Query continuations stay in memory, fixed-path and bounded; unverified pagination is partial, not complete.
  No loss reporting, recharge, password change, payment, account edits, statistics images or new persistent cache.
- Do not modify the original School Hub checkout or production services for this project.

## Validation

Run `uv run --extra dev pytest` and `uv run --extra dev ruff check .`.
Use synthetic accounts and fixtures for automated tests; never export production credentials/data.
Document which live school flows have actually been validated. Cached data is not live evidence.
