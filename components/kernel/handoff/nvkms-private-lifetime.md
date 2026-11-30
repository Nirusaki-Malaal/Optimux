# NVKMS lifetime

The NVIDIA endpoint reserves private NVKMS resources in addition to DRM files,
framebuffers and runtime PM. A DRM allocation reference alone does not keep
NVKMS state available during device retirement.

A reservation captures lifecycle generation before sleeping PM work and checks
it again after wake. New borrowers are rejected once retirement or suspend
admission closes the gate.

Teardown unpublishes discovery, closes admission and drains retained borrowers
before freeing private state. System suspend validates all devices before
mutation. Resume republishes fresh endpoint identities only after restoration
succeeds; failed restoration leaves admission closed.

The enlarged callback table is version-checked before registration. All paired
NVIDIA modules must use the same private interface. Module and runtime versions
are checked by the session launcher.

Concurrency helpers cover admission and reference handling. Reset, suspend and
removal behavior still needs acceptance on every supported hardware/runtime
combination.
