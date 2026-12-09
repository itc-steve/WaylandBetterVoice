# Changelog

## 1.4.3 — Arch packaging and Blackwell CUDA

- Updated the CUDA package to `pywhispercpp` 1.5.2 (`whisper.cpp` 1.8.5). The build still targets Blackwell compute capability 12.0; the new backend emits `sm_120a` kernels.
- Fixed shared-library lookup so the Python extension finds its packaged Whisper libraries after the build directory is removed. It uses the system NVIDIA driver and CUDA runtime.
- Corrected the Arch audio dependency to `pipewire-audio`, which supplies `pw-record`. Dictation and meeting commands are unchanged.

**Upgrade:** Run a full Arch system upgrade before rebuilding the local packages. Rebuild the CUDA backend first when its source, the Python minor version, or a linked library ABI changes. Compatible driver updates normally need only a GPU transcription test.
