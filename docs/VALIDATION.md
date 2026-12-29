# Validation record

## Original local working baseline

- Apple M3 Max / 128 GB, macOS 26.7.3, CrossOver 26.3.
- Original MHGURecomp 0.24.1 EXE SHA-256: `f32db77cf94732c438ad0f04d41e242186039bb8dcc8de428e920a0c26ce1b1b`.
- Original Xianjue V6.3.3. Single-player gathering-hub Great Maccao quest.
- 1920×1080, 30 FPS, FXAA/FSR/MSAA/HDR off; bounded RenderObserve present.
- User explicitly observed a warning. Original layer logged scene depth, format 130 (D32_SFLOAT_S8_UINT) and multiple effect frames. Model statistics included six show decisions in the sampled session.
- Earlier local 52-check regression exercised real COW, repeated PSS cycles, true clone termination, busy pipe injection, relay mapping constraints and failure containment. A separate earlier monitor soak lasted 250.56 seconds; it predates the final relay-pool implementation and is not proof of a current long-duration soak.
- Auxiliary process memory was about 143–145 MiB in sampled sessions, below the 256 MiB policy. This is an observation on that machine, not a universal requirement.
- Intermittent inference timeout persisted. Long sessions, other machines and rollback of individual successful settings remain unverified.

## Publication copy

Source is copied using an explicit file allowlist. Machine-specific build paths are replaced by local tool discovery and ignored settings. The original game installation is not changed by preparing the repository.

Portable configuration is a newly assembled entry point. Full fresh-machine provisioning and visual revalidation of this publication copy are **not** completed.

Publication-copy checks performed locally on 2026-12-29:

- All Python sources passed syntax compilation; both launch scripts passed `zsh -n`.
- `python3 build_all.py` successfully rebuilt the native Unix-call backend, PE module identity, SnapshotRuntime, fixture, version/PSS shim, ShaderNames, RenderObserve and native launcher using discovered local tool paths.
- `./run-fixture.command` finished with **52/52 checks passed**, no failed checks and no error. This exercised only the fixture process owned by the test, using local ignored runtime dependencies; it did not launch a quest or modify the working game installation.
- The staged Git tree contained 48 reviewed UTF-8 source/documentation files. The publication check found no blocked artifacts or matched personal paths/credentials; `git diff --cached --check` passed.

These checks do not establish new-machine setup, general PSS semantics, visual operation of a freshly provisioned install, or long-duration stability.

No raw game data, logs, snapshots, paths, saved games, credentials or original mod binaries are attached as evidence. Local test output stays under ignored directories.
