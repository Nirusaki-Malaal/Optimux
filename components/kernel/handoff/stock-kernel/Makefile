obj-m += optimus_registry.o
optimus_registry-y := registry.o mode.o
obj-m += optimus_authority_probe.o
optimus_authority_probe-y := authority_probe.o
ifneq ($(shell grep -c '^struct drm_atomic_commit {' $(srctree)/include/drm/drm_atomic.h),0)
ccflags-y += -DOPTIMUS_HAS_ATOMIC_COMMIT
endif
ifdef OPTIMUS_PAIR_PROBE
obj-m += optimus_pair_probe.o
optimus_pair_probe-y := pair_probe.o
endif
