# Project instructions

Adapted from the maintainer's personal global agent protocol: inspect evidence first, preserve user data, keep one active step, bound work, verify results, and stop repeated failures without new evidence.

- Purpose: experimental, version-specific MHGURecomp / Xianjue interoperability under CrossOver. No game or foresight implementation is reconstructed here.
- Preserve original EXEs, mod binaries, integrity checks, tokens, saves and the existing bottle. No fake snapshots, scene tickets, token spoofing or bypasses.
- User material stays in ignored game-copy/, private-bottle/, runtime/, runs/ and local configuration. Publish only explicitly reviewed source/docs. Never commit credentials, dumps, logs, saved games or vendor binaries.
- One true snapshot and one idle relay; 2 GiB logical guest limit, 128 chunks of 64 MiB, two-second lease, 256 MiB auxiliary budget. Monitoring errors disable capture and keep the interactive source game running.
- Build: python3 build_all.py. Configuration: python3 configure.py --help. Local owned-process regression: ./run-fixture.command. Game smoke: ./run-live.command --smoke, only after the user saves/exits and supplies their own files.
- Before edits to loaded components, request normal save/exit. Do not launch a real quest or suspend unregistered processes for automated tests.
- Validate published changes with Python syntax checks, native/PE compilation and appropriate bounded fixture tests. An engine loaded or pipeline created is not visual battle verification.
- Document what was actually tested; do not infer cross-machine support or attribute simultaneous configuration changes to one cause.
