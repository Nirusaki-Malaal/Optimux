// SPDX-License-Identifier: GPL-2.0-only
/* Actual NVKMS reservation bodies, generated verbatim by run-kunit.py.
 * Minimal device shape; real Linux semaphores and kernel threads. Destruction
 * is a hardware-boundary double. This is not a production NVKMS ABI test.
 */
#include <kunit/test.h>
#include <linux/completion.h>
#include <linux/kthread.h>
#include <linux/semaphore.h>
#include <linux/slab.h>

typedef u32 NvU32;
typedef bool NvBool;
#define NV_TRUE true
#define NV_FALSE false
struct context;
typedef struct {
	struct semaphore sem;
	bool drain;
	struct context *context;
} nvkms_sema_handle_t;
struct NvKmsKapiDevice {
	nvkms_sema_handle_t *pSema, *pDrainSema;
	NvU32 referenceCount;
	NvBool retiring;
	struct context *context;
};
struct context {
	struct kunit *test;
	struct NvKmsKapiDevice *device;
	atomic_t destroyed;
	struct completion drain_entered, root_done;
	struct task_struct *root;
	unsigned int borrowed;
	bool free_on_drain;
};
static void nvkms_sema_down(nvkms_sema_handle_t *s)
{
	if (s->drain)
		complete(&s->context->drain_entered);
	down(&s->sem);
}
static void nvkms_sema_up(nvkms_sema_handle_t *s) { up(&s->sem); }
static void DestroyDevice(struct NvKmsKapiDevice *d)
{
	struct context *c = d->context;
	KUNIT_EXPECT_EQ(c->test, d->referenceCount, 1U);
	KUNIT_EXPECT_TRUE(c->test, d->retiring);
	kfree(d->pDrainSema);
	kfree(d->pSema);
	kfree(d);
	atomic_inc(&c->destroyed);
}
#include "nvkms_device_lifetime.inc"

static int root_thread(void *data)
{
	struct context *c = data;
	if (c->free_on_drain)
		FreeDevice(c->device);
	else
		RetireAndDrainDevice(c->device);
	complete(&c->root_done);
	for (;;) {
		set_current_state(TASK_INTERRUPTIBLE);
		if (kthread_should_stop())
			break;
		schedule();
	}
	__set_current_state(TASK_RUNNING);
	return 0;
}
static void put_borrowed(struct context *c)
{
	c->borrowed--;
	ReleaseDevice(c->device);
}
static void join_root(struct context *c)
{
	wait_for_completion(&c->root_done);
	kthread_stop(c->root);
	c->root = NULL;
}
static int init(struct kunit *test)
{
	struct context *c = kunit_kzalloc(test, sizeof(*c), GFP_KERNEL);
	struct NvKmsKapiDevice *d;
	if (!c)
		return -ENOMEM;
	d = kzalloc(sizeof(*d), GFP_KERNEL);
	if (!d)
		return -ENOMEM;
	d->pSema = kzalloc(sizeof(*d->pSema), GFP_KERNEL);
	d->pDrainSema = kzalloc(sizeof(*d->pDrainSema), GFP_KERNEL);
	if (!d->pSema || !d->pDrainSema) {
		kfree(d->pSema);
		kfree(d->pDrainSema);
		kfree(d);
		return -ENOMEM;
	}
	d->referenceCount = 1;
	d->context = c;
	d->pSema->context = d->pDrainSema->context = c;
	d->pDrainSema->drain = true;
	sema_init(&d->pSema->sem, 1);
	sema_init(&d->pDrainSema->sem, 0);
	c->device = d;
	c->test = test;
	init_completion(&c->drain_entered);
	init_completion(&c->root_done);
	test->priv = c;
	return 0;
}
static void exit_test(struct kunit *test)
{
	struct context *c = test->priv;
	/* Each recorded borrowed reference keeps the pointer valid. Never read it
	 * after the last release if a destruction owner may have been awakened.
	 */
	while (c->borrowed)
		put_borrowed(c);
	if (c->root)
		join_root(c);
	if (!atomic_read(&c->destroyed))
		FreeDevice(c->device);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 1);
}
static bool start_root(struct kunit *test, bool free_on_drain)
{
	struct context *c = test->priv;
	c->free_on_drain = free_on_drain;
	c->root = kthread_run(root_thread, c, "nvkms-retire");
	if (IS_ERR(c->root)) {
		c->root = NULL;
		KUNIT_FAIL(test, "cannot create retirement thread");
		return false;
	}
	if (!wait_for_completion_timeout(&c->drain_entered, HZ)) {
		KUNIT_FAIL(test, "retirement did not reach drain wait");
		return false;
	}
	return true;
}
static bool borrow(struct kunit *test)
{
	struct context *c = test->priv;
	if (RetainDevice(c->device)) {
		c->borrowed++;
		return true;
	}
	return false;
}
static void null_inputs(struct kunit *test)
{
	KUNIT_EXPECT_FALSE(test, RetainDevice(NULL));
	KUNIT_EXPECT_TRUE(test, DeviceIsRetiring(NULL));
	ReleaseDevice(NULL);
	RetireAndDrainDevice(NULL);
	FreeDevice(NULL);
}
static void owner_reference_and_overflow(struct kunit *test)
{
	struct context *c = test->priv;
	ReleaseDevice(c->device);
	KUNIT_EXPECT_EQ(test, c->device->referenceCount, 1U);
	nvkms_sema_down(c->device->pSema);
	c->device->referenceCount = U32_MAX;
	nvkms_sema_up(c->device->pSema);
	KUNIT_EXPECT_FALSE(test, RetainDevice(c->device));
	nvkms_sema_down(c->device->pSema);
	KUNIT_EXPECT_EQ(test, c->device->referenceCount, U32_MAX);
	c->device->referenceCount = 1;
	nvkms_sema_up(c->device->pSema);
	KUNIT_ASSERT_TRUE(test, borrow(test));
	put_borrowed(c);
}
static void idle_retirement_is_permanent(struct kunit *test)
{
	struct context *c = test->priv;
	RetireAndDrainDevice(c->device);
	KUNIT_EXPECT_TRUE(test, DeviceIsRetiring(c->device));
	KUNIT_EXPECT_FALSE(test, RetainDevice(c->device));
	RetireAndDrainDevice(c->device);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 0);
}
static void free_waits_for_last_reservation(struct kunit *test)
{
	struct context *c = test->priv;
	KUNIT_ASSERT_TRUE(test, borrow(test));
	if (!start_root(test, true))
		return;
	KUNIT_EXPECT_TRUE(test, DeviceIsRetiring(c->device));
	KUNIT_EXPECT_FALSE(test, RetainDevice(c->device));
	KUNIT_EXPECT_EQ(test, wait_for_completion_timeout(&c->root_done, 1), 0UL);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 0);
	put_borrowed(c);
	join_root(c);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 1);
}
static void first_of_two_releases_cannot_free(struct kunit *test)
{
	struct context *c = test->priv;
	KUNIT_ASSERT_TRUE(test, borrow(test));
	KUNIT_ASSERT_TRUE(test, borrow(test));
	if (!start_root(test, true))
		return;
	put_borrowed(c);
	KUNIT_EXPECT_EQ(test, wait_for_completion_timeout(&c->root_done, 1), 0UL);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 0);
	KUNIT_EXPECT_TRUE(test, DeviceIsRetiring(c->device));
	put_borrowed(c);
	join_root(c);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 1);
}
static void draining_precedes_caller_private_cleanup(struct kunit *test)
{
	struct context *c = test->priv;
	KUNIT_ASSERT_TRUE(test, borrow(test));
	if (!start_root(test, false))
		return;
	KUNIT_EXPECT_EQ(test, wait_for_completion_timeout(&c->root_done, 1), 0UL);
	put_borrowed(c);
	join_root(c);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 0);
	KUNIT_EXPECT_TRUE(test, DeviceIsRetiring(c->device));
	KUNIT_EXPECT_FALSE(test, RetainDevice(c->device));
	/* Owner may now clean its DRM state, then close NVKMS normally. */
	FreeDevice(c->device);
	KUNIT_EXPECT_EQ(test, atomic_read(&c->destroyed), 1);
}
static struct kunit_case cases[] = {
	KUNIT_CASE(null_inputs), KUNIT_CASE(owner_reference_and_overflow),
	KUNIT_CASE(idle_retirement_is_permanent),
	KUNIT_CASE(free_waits_for_last_reservation),
	KUNIT_CASE(first_of_two_releases_cannot_free),
	KUNIT_CASE(draining_precedes_caller_private_cleanup), {}
};
static struct kunit_suite suite = {
	.name = "dmux-nvkms-lifetime", .init = init, .exit = exit_test, .test_cases = cases,
};
kunit_test_suite(suite);
MODULE_LICENSE("GPL");
