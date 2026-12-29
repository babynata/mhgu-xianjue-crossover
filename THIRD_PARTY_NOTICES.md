# Third-party material

## MHGURecomp engine-module API

`engine_module_api.h` was copied from MHGURecomp for its public extension ABI, pinned source revision `87100e4d8a715a6116c56eaab943a5f0033284ca`.

- Upstream: https://github.com/morerokk/MHGURecomp
- Copyright (c) 2026 Rokk
- License: MIT, reproduced in `third_party/MHGURecomp-LICENSE.txt`.

This attribution is for the header only; no game binary, generated game code, ROM data, shaders from a protected work, assets or upstream build output is included.

## External local dependencies (not distributed)

CrossOver/Wine, Windows Python, LunarG Vulkan Runtime, LLVM/Clang, and the original Xianjue distribution are supplied separately by the user under their own terms. The build copies the user's installed CrossOver `version.dll` into ignored `lookup-stage/` for local forwarding. It must not be added to a source archive.

The native enrollment/Unix-call code and the PE identity stub in this repository are project source, not copies of CrossOver DLL binaries. Windows API declarations in `win_abi.h` describe the required ABI subset.

Before any future binary release, review all included files and required notices independently. This source publication does not grant rights to redistribute third-party components.
