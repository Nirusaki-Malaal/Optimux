// SPDX-License-Identifier: GPL-2.0-only
#include <kunit/test.h>
#include <linux/fdtable.h>
#include <linux/shmem_fs.h>

/* Compile the production control path directly. No display hardware is
 * modeled here: these cases only test fd rejection and ticket admission.
 */
#define DMUX_MANUAL_TEST
#include "dmux_manual.c"

static void manual_reject_bind(struct kunit *test)
{
	struct dmux_manual_bind request = { .abi = DMUX_MANUAL_ABI, .generation = 1,
		.drm_fd = { -1, -1 } };

	KUNIT_EXPECT_EQ(test, bind_native(&request), -EBADF);
	request.padding = 1;
	KUNIT_EXPECT_EQ(test, bind_native(&request), -EINVAL);
	request.padding = 0;
	request.reserved[3] = 1;
	KUNIT_EXPECT_EQ(test, bind_native(&request), -EINVAL);
	request.reserved[3] = 0;
	request.generation = 0;
	KUNIT_EXPECT_EQ(test, bind_native(&request), -EINVAL);
	KUNIT_EXPECT_PTR_EQ(test, manual_provider, NULL);
}

static void manual_reject_non_drm(struct kunit *test)
{
	struct dmux_manual_bind request = { .abi = DMUX_MANUAL_ABI, .generation = 1 };
	struct file *file;
	int fd;

	file = shmem_file_setup("dmux-nondrm", PAGE_SIZE, EMPTY_VMA_FLAGS);
	KUNIT_ASSERT_FALSE(test, IS_ERR(file));
	fd = get_unused_fd_flags(O_CLOEXEC);
	if (fd < 0) {
		fput(file);
		KUNIT_FAIL(test, "failed to reserve fd");
		return;
	}
	fd_install(fd, file);
	request.drm_fd[0] = fd;
	request.drm_fd[1] = fd;
	KUNIT_EXPECT_EQ(test, bind_native(&request), -ENODEV);
	close_fd(fd);
	KUNIT_EXPECT_PTR_EQ(test, manual_provider, NULL);
}

static void manual_observation_ticket(struct kunit *test)
{
	struct manual_binding binding = {};
	struct dmux_manual_observation observation = { .abi = DMUX_MANUAL_ABI };
	struct file *files[2];
	int fds[2], i;

	(void)manual_device; /* Keep the real ioctl table compiled in this suite. */
	mutex_init(&binding.lock);
	init_completion(&binding.observed);
	for (i = 0; i < 2; i++) {
		files[i] = shmem_file_setup("dmux-authority-shape", PAGE_SIZE, EMPTY_VMA_FLAGS);
		if (IS_ERR(files[i]))
			goto failed;
		fds[i] = get_unused_fd_flags(O_CLOEXEC);
		if (fds[i] < 0) {
			fput(files[i]);
			goto failed;
		}
		fd_install(fds[i], files[i]);
		observation.drm_fd[i] = fds[i];
	}
	/* Sentinel is never dereferenced by the ticket admission path. The
	 * shmem files test exact identity, not DRM master authorization.
	 */
	manual_provider = (void *)&binding;
	manual_binding = &binding;
	memcpy(manual_files, files, sizeof(files));
	KUNIT_EXPECT_EQ(test, observe_native(&observation, false), -ENODATA);
	binding.waiting = true;
	binding.pending = (struct dmux_manual_observation) {
		.abi = DMUX_MANUAL_ABI, .transaction = 7, .operation = 9,
		.generation = 11, .stage = DMUX_PRESENT, .route = DMUX_B,
	};
	KUNIT_EXPECT_EQ(test, observe_native(&observation, false), 0);
	KUNIT_EXPECT_EQ(test, observation.transaction, 7ULL);
	KUNIT_EXPECT_EQ(test, observation.drm_fd[1], fds[1]);
	observation.flags = 0;
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), -EINVAL);
	observation.flags = DMUX_MANUAL_VISIBLE;
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), -EINVAL);
	observation.flags = DMUX_MANUAL_ADOPTED;
	observation.operation++;
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), -ESTALE);
	KUNIT_EXPECT_FALSE(test, completion_done(&binding.observed));
	observation.operation--;
	observation.drm_fd[1] = fds[0];
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), -EACCES);
	observation.drm_fd[1] = fds[1];
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), 0);
	KUNIT_EXPECT_TRUE(test, completion_done(&binding.observed));
	KUNIT_EXPECT_FALSE(test, binding.operator_visible);
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), -ENODATA);
	binding.acknowledged = false;
	binding.pending.operation++;
	observation.operation++;
	observation.flags = DMUX_MANUAL_ADOPTED | DMUX_MANUAL_VISIBLE;
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), 0);
	KUNIT_EXPECT_TRUE(test, binding.operator_visible);
	/* A rejection settles only this exact observation, never acknowledges a
	 * visible frame, and cannot be replayed against a rollback operation.
	 */
	binding.acknowledged = false;
	binding.rejected = false;
	binding.pending.operation++;
	observation.flags = DMUX_MANUAL_NOT_VISIBLE;
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), -ESTALE);
	observation.operation++;
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), 0);
	KUNIT_EXPECT_TRUE(test, binding.rejected);
	KUNIT_EXPECT_FALSE(test, binding.acknowledged);
	KUNIT_EXPECT_EQ(test, observe_native(&observation, true), -ENODATA);
	manual_provider = NULL;
	manual_binding = NULL;
	memset(manual_files, 0, sizeof(manual_files));
	for (i = 0; i < 2; i++)
		close_fd(fds[i]);
	return;
failed:
	while (i--)
		close_fd(fds[i]);
	KUNIT_FAIL(test, "failed to allocate test files");
}

static void manual_software_capability(struct kunit *test)
{
    struct dmux_manual_capabilities caps = { .abi = DMUX_MANUAL_ABI };
    KUNIT_EXPECT_EQ(test, sizeof(caps), (size_t)32);
    KUNIT_EXPECT_EQ(test, native_capabilities(&caps), 0);
    KUNIT_EXPECT_EQ(test, caps.features, DMUX_MANUAL_CAP_SOFTWARE_ADOPTION);
    KUNIT_EXPECT_EQ(test, native_capabilities(&caps), -EINVAL);
    caps.features = 0;
    caps.padding[0] = 1;
    KUNIT_EXPECT_EQ(test, native_capabilities(&caps), -EINVAL);
    caps.padding[0] = 0;
    caps.abi++;
    KUNIT_EXPECT_EQ(test, native_capabilities(&caps), -EINVAL);
}

static struct kunit_case manual_cases[] = {
	KUNIT_CASE(manual_reject_bind),
	KUNIT_CASE(manual_reject_non_drm),
	KUNIT_CASE(manual_observation_ticket),
	KUNIT_CASE(manual_software_capability),
	{}
};
static struct kunit_suite manual_suite = {
	.name = "dmux-manual-control", .test_cases = manual_cases,
};
kunit_test_suite(manual_suite);
