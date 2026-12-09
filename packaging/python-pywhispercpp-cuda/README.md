# python-pywhispercpp-cuda (Blackwell / sm_120)

WaylandBetterVoice needs `python-pywhispercpp`. This PKGBUILD builds it with CUDA kernels
for compute capability **12.0 (`sm_120`)**, for an RTX PRO 6000 Blackwell.
Upstream specializes this target to `sm_120a`; no other GPU architectures are built.

Upstream: <https://github.com/Absadiki/pywhispercpp>, stable **v1.5.2**, pinned to
`41dea836b0d318318e472fa55f0b30cddc2793f8` (including its submodule revisions).
Native Arch CMake/Ninja replace upstream's pip wrappers; Windows-only wheel repair
is omitted. Remaining Python build requirements are still validated.

## Build

```bash
# Keep large build artifacts off /tmp and outside the checkout.
work=$(mktemp -d "$HOME/.cache/pywhispercpp-build.XXXXXX")
cp packaging/python-pywhispercpp-cuda/PKGBUILD "$work/"
cd "$work"
# Upstream forwards environment variables to CMake: do not expose credentials.
env -i HOME="$HOME" PATH=/usr/bin:/bin LANG=C.UTF-8 \
  CMAKE_GENERATOR=Ninja CMAKE_BUILD_PARALLEL_LEVEL=4 MAKEFLAGS=-j4 \
  makepkg --cleanbuild --force
```

This builds a package only; it does not install it or change the running app.
When ready to install, run manually from the same build directory:

```bash
sudo pacman -U "$(makepkg --packagelist)"
```

The package uses the system NVIDIA driver, never a bundled `libcuda`. ELF
validation covers the extension and every packaged shared library; relative
RPATHs resolve packaged siblings rather than the disposable build directory.

## When to rebuild

`sm_120` is a hardware capability, not a CUDA or driver version: keep it for this
GPU. Rebuild after a pywhispercpp source upgrade, a Python minor-version ABI
transition, or an incompatible change to linked libraries (for example a CUDA
SONAME change). Python patch releases and compatible CUDA/driver updates normally
need only a GPU inference retest, not a rebuild. Matching the NVIDIA kernel module
to the running kernel/driver is a separate system-maintenance concern.

## Different GPU

Change `local cuda_archs="120"` in `PKGBUILD` to your GPU's compute capability, then
rebuild. Find it with:

```bash
nvidia-smi --query-gpu=name,compute_cap --format=csv
```
