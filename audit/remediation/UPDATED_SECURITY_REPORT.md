# Updated security report

Original findings remain in [the baseline security audit](../SECURITY_AUDIT.md). This supplement describes defenses verified in disposable fixtures and their limits. It does not establish workstation sandboxing.

## S1 · Exclusive file creation

`CreateFileTool.execute` opens the target in exclusive binary creation mode, reports a collision, rereads capped bytes and compares them before returning verified success. Both empty and populated creation use the same path. E and `test_create_exclusively_verifies_bytes_and_handles_io_failure` establish real bytes, collision preservation and a simulated I/O error. `test_only_one_simultaneous_create_succeeds` exercises two contenders for one path. An I/O interruption after creation can leave an incomplete new file, which produces an error and calls for inspecting the target before retry.

## S2 · Consistent protected paths

`FilesystemBoundary.resolve_tool_path` checks lexical and resolved containment and applies protected components and explicitly protected locations. All registered filesystem actions use it for applicable operands. Listing and traversal omit denied entries. Production config protects the code location's diagnostic directory and the default database path. Tests cover all verbs, both sides of pair operations, original bytes and attempted traversal. Windows file symlink creation was unavailable for the automated alias test. An independent junction fixture resolved to a protected directory and rejected read, list and create requests. Direct filesystem actions still run under the user's OS account. A mutable directory tree, hard links and concurrent renames require stronger file-handle or OS isolation before claiming race-proof containment.

## S5 · Destructive confirmation

Registered delete is HIGH risk and prompts with the exact target. Approval uses an expiring token and original argument fingerprint. A bare approval string cannot create and approve its own token. Verification uses the stored expiry and consumes the token once. J shows decline then explicit approval, with independent absence verification. `test_registered_delete_binds_strong_single_use_approval` covers ordinary approval, refused approval, argument changes, expiration and replay. A stable path string does not pin the file's identity across the user's confirmation wait.

## S3 · Diagnostic minimization and retention

Default audit/metrics events drop arbitrary tool arguments/results, user prompt and final response previews, URL previews, raw quota body and typical exception strings. Audit logs retain structured policy decisions and confirmation state. Metrics retain counters and timing. CLI logger removes exception traceback text from formatted diagnostics and error sites log the class. Audit memory retains the latest 1,000 events. JSONL rotation retains one prior file at an 8 MiB threshold. Tests for tool/exception evidence, task metrics, security canaries and rotation cover the default path. F verifies a document canary. Browser checks verified a real extracted page canary remained absent from default diagnostics, and an injected deletion proposal left the fixture unchanged.

The assistant can intentionally display requested content in a user response or a bounded write preview. `DEBUG_LOG_FULL_PROMPTS` is a deliberate opt-in that can record sensitive data. Existing logs, the users' workspace and external SDK logging settings were outside these changes.

## S4 · Request-scoped authority

`RequestAuthority` is attached to the turn. The registry rejects mutations when the prompt explicitly forbids them and refuses filesystem mutations after browser evidence. After a generic successful file read it blocks browser/network/external app proposals and permits only literal user-named create/write output among filesystem mutations. This rule is checked again during registry execution, independent of the model's published schema. F proves the rejection and a tools-free recovery. I proves a permitted named file can be saved after a read. Browser fixture coverage exercises out-of-scope follow-ups and grant lifecycle.

These controls are incomplete for general tasks. Initial model proposals still have broad capabilities, scope is heuristic and the named-output rule currently matches the basename within the authorized workspace. Other reads inside the root can still be proposed. Authority does not persist as information-flow taint across turns. Configured cloud synthesis may receive user-authorized tool evidence. OAuth/SMTC target caveats from S7 remain.

## S8 · Bounded local work and dependency fixes

The recursive walker, directory listing, file read, text size and write preview now have bounds. When traversal is incomplete, a filename search can return bounded partial results and an ambiguous file lookup fails closed. Ordinary registry actions stop at a cooperative turn deadline; an already-running OS or provider call can continue until its own timeout. Resource coverage includes a real 30-file synthetic workload and controlled low limits. Audit and metrics bounds address linear retention growth.

The isolated remediation environment used `certifi 2026.11.20`, `pyasn1 0.6.5`, `pip 26.3` and `pytest 9.2.0`. Other installed dependency versions were held to the baseline. `pip check` passed and the OSV exact-version batch found **zero matches across 54 distributions**. The existing project virtual environment was left intact. This scan covers installed PyPI versions, without establishing OS, browser binary or hosted-service security. [Certifi](https://github.com/advisories/GHSA-6q48-6c7w-9gw2) · [pyasn1](https://github.com/advisories/GHSA-2qm8-x737-gmw5) · [pip](https://github.com/advisories/GHSA-qwm4-qh6w-59xr) · [pytest](https://github.com/advisories/GHSA-6w46-j5rx-g56g)

## S9 · Network-disabled mode

`JARVIS_OFFLINE_MODE` controls model routing to Ollama. `JARVIS_NETWORK_DISABLED` disables construction of network providers, skips the Ollama startup probe, blocks built-in external tools at the registry and gates the YouTube authorization entry point. The local arithmetic smoke runs with this setting. The application's provider, tool and auth controls do not substitute for an OS firewall. Developer diagnostics that directly instantiate browser or SDK objects can still make requests.

## Remaining risk priorities

1. Bind generic task resources and capabilities to user intent at the first dispatch, across turns and across every workflow.
2. Pin file identities around approval and mutation and use atomic replacement for intentional writes.
3. Introduce context-specific evidence egress restrictions, content inspection and secure telemetry retention across processes.
4. Establish browser regression stability over repeated runs and validate live provider/YouTube behavior separately.
