// SPDX-License-Identifier: GPL-2.0-only
#include <linux/acpi.h>
#include <linux/dmi.h>
#include <linux/module.h>
#include <crypto/sha2.h>
#include <drm/drm_connector.h>
#include <drm/drm_device.h>
#include <drm/drm_drv.h>
#include "dmux_drm.h"

#if IS_ENABLED(CONFIG_ACPI) && IS_ENABLED(CONFIG_DMI) && IS_REACHABLE(CONFIG_CRYPTO_LIB_SHA256)
#include "dmux_platform_profiles.h"

static bool matches_table(const struct acpi_table_header *table,
                          const struct dmux_platform_table *expected)
{
	u8 digest[SHA256_DIGEST_SIZE];

	if (table->length != expected->length)
		return false;
	sha256((const u8 *)table, table->length, digest);
	return !memcmp(digest, expected->digest, sizeof(digest));
}

static bool platform_tables_match(const struct dmux_platform_profile *profile)
{
	size_t i;

	for (i = 0; i < profile->table_count; i++) {
		const struct dmux_platform_table *expected = &profile->tables[i];
		struct acpi_table_header *table;
		unsigned int instance;
		bool found = false;

		for (instance = 1; !found; instance++) {
			if (ACPI_FAILURE(acpi_get_table((char *)expected->signature, instance, &table)))
				break;
			found = matches_table(table, expected);
			acpi_put_table(table);
		}
		if (!found)
			return false;
	}
	return true;
}

static bool platform_nodes_match(const struct dmux_platform_profile *profile,
                                struct drm_connector *intel,
                                struct drm_connector *nvidia)
{
	acpi_handle gfx, panel_node, pegp, lcd;
	struct acpi_device *panel;
	bool match;

	if (ACPI_FAILURE(acpi_get_handle(NULL, (char *)profile->integrated_acpi_gpu, &gfx)) ||
	    ACPI_FAILURE(acpi_get_handle(NULL, (char *)profile->discrete_acpi_gpu, &pegp)) ||
	    ACPI_HANDLE(intel->dev->dev) != gfx || ACPI_HANDLE(nvidia->dev->dev) != pegp ||
	    ACPI_FAILURE(acpi_get_handle(gfx, (char *)profile->integrated_acpi_panel, &panel_node)) ||
	    ACPI_HANDLE_FWNODE(intel->fwnode) != panel_node ||
	    ACPI_FAILURE(acpi_get_handle(pegp, (char *)profile->discrete_acpi_panel, &lcd)))
		return false;
	panel = acpi_get_acpi_dev(lcd);
	if (!panel)
		return false;
	match = acpi_device_adr(panel) == profile->panel_adr;
	acpi_dev_put(panel);
	return match;
}

static const struct dmux_platform_profile *platform_for_panel(
	struct drm_connector *intel, struct drm_connector *nvidia)
{
	const struct dmux_platform_profile *matched = NULL;
	size_t i;

	if (intel->connector_type != DRM_MODE_CONNECTOR_eDP ||
	    nvidia->connector_type != DRM_MODE_CONNECTOR_eDP)
		return NULL;
	for (i = 0; i < ARRAY_SIZE(dmux_platform_profiles); i++) {
		const struct dmux_platform_profile *profile = &dmux_platform_profiles[i];

		if (!dmi_match(DMI_SYS_VENDOR, profile->vendor) ||
		    !dmi_match(DMI_PRODUCT_NAME, profile->product) ||
		    !dmi_match(DMI_BIOS_VERSION, profile->bios) ||
		    strcmp(intel->dev->driver->name, profile->integrated_drm_driver) ||
		    strcmp(nvidia->dev->driver->name, profile->discrete_drm_driver) ||
		    !platform_tables_match(profile) ||
		    !platform_nodes_match(profile, intel, nvidia))
			continue;
		if (matched)
			return NULL;
		matched = profile;
	}
	return matched;
}
#endif

int dmux_drm_bind_platform_panel(struct dmux_drm_pins *pins,
	struct drm_connector *intel, struct drm_connector *nvidia, u32 display,
	struct dmux_drm_panel_route *out)
{
#if IS_ENABLED(CONFIG_ACPI) && IS_ENABLED(CONFIG_DMI) && IS_REACHABLE(CONFIG_CRYPTO_LIB_SHA256)
	struct dmux_drm_panel_route candidate = {
		.intel_panel = intel, .nv_panel = nvidia, .display = display,
	};
	const struct dmux_platform_profile *profile;
	bool discrete;
	int ret;

	if (!pins || !intel || !nvidia || !out || !is_power_of_2(display) ||
	    !intel->dev->dev || !nvidia->dev->dev)
		return -EINVAL;
	if (out->intel_panel || out->nv_panel || out->intel_aux_held || out->uncertain)
		return -EBUSY;
	profile = platform_for_panel(intel, nvidia);
	if (!profile)
		return -ENODEV;
	candidate.acpi_id = profile->panel_adr;
	ret = dmux_drm_validate_panel_route(pins, &candidate, &discrete);
	if (ret)
		return ret;
	/* Bootstrap has not yet reserved integrated AUX. */
	if (discrete)
		return -EBUSY;
	*out = candidate;
	return 0;
#else
	return -EOPNOTSUPP;
#endif
}
EXPORT_SYMBOL_GPL(dmux_drm_bind_platform_panel);

int dmux_platform_read_mux_state(const struct dmux_drm_panel_route *route, u64 *raw)
{
#if IS_ENABLED(CONFIG_ACPI) && IS_ENABLED(CONFIG_DMI) && IS_REACHABLE(CONFIG_CRYPTO_LIB_SHA256)
	const struct dmux_platform_profile *profile;
	acpi_handle gpu, panel;
	union acpi_object query = { .type = ACPI_TYPE_INTEGER, .integer.value = 0 };
	struct acpi_object_list args = { .count = 1, .pointer = &query };
	unsigned long long value;
#endif
	if (!route || !raw || !route->intel_panel || !route->nv_panel)
		return -EINVAL;
#if IS_ENABLED(CONFIG_ACPI) && IS_ENABLED(CONFIG_DMI) && IS_REACHABLE(CONFIG_CRYPTO_LIB_SHA256)
	profile = platform_for_panel(route->intel_panel, route->nv_panel);
	if (!profile || route->acpi_id != profile->panel_adr)
		return -ENODEV;
	if (!profile->mxds_zero_readback)
		return -EOPNOTSUPP;
	if (ACPI_FAILURE(acpi_get_handle(NULL, (char *)profile->discrete_acpi_gpu, &gpu)) ||
	    ACPI_FAILURE(acpi_get_handle(gpu, (char *)profile->discrete_acpi_panel, &panel)))
		return -ENODEV;
	/* This reviewed backend permits only MXDS(0), the read-only operation. */
	if (ACPI_FAILURE(acpi_evaluate_integer(panel, "MXDS", &args, &value)))
		return -EIO;
	*raw = value;
	return 0;
#else
	return -EOPNOTSUPP;
#endif
}
EXPORT_SYMBOL_GPL(dmux_platform_read_mux_state);

/* Keep existing external-module callers compatible. */
int dmux_drm_bind_phn16_panel(struct dmux_drm_pins *pins,
	struct drm_connector *intel, struct drm_connector *nvidia, u32 display,
	struct dmux_drm_panel_route *out)
{
	return dmux_drm_bind_platform_panel(pins, intel, nvidia, display, out);
}
EXPORT_SYMBOL_GPL(dmux_drm_bind_phn16_panel);

int dmux_phn16_read_mux_gpio(const struct dmux_drm_panel_route *route, u64 *raw)
{
	return dmux_platform_read_mux_state(route, raw);
}
EXPORT_SYMBOL_GPL(dmux_phn16_read_mux_gpio);
