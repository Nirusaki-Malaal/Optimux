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
#define PHN16_LCD0_ADR 0x8000a450

/* Firmware images from the PHN16-71 V1.20 pairing investigation. SSDT
 * instance numbers are allowed to change. See platform-acpi-findings.md.
 */
struct panel_table {
	u32 length;
	u8 digest[SHA256_DIGEST_SIZE];
};
static const struct panel_table phn16_tables[] = {
	{ 240831, {
		0x3e, 0xc0, 0x7f, 0x53, 0x86, 0x41, 0xf6, 0x04,
		0x42, 0xcd, 0x10, 0x91, 0x5d, 0x72, 0x9c, 0x16,
		0xc9, 0xde, 0x23, 0xcd, 0xf2, 0xb4, 0xad, 0x3c,
		0x13, 0x6c, 0xe3, 0xf9, 0x7b, 0xed, 0x07, 0x91,
	} },
	{ 13190, {
		0xd8, 0x7b, 0x0a, 0xc2, 0xd2, 0x6b, 0x8c, 0x30,
		0x3e, 0x09, 0x94, 0xdc, 0x2c, 0x1a, 0x81, 0x5b,
		0x53, 0x12, 0x23, 0x48, 0xb5, 0xe2, 0xa7, 0x60,
		0xaf, 0x2a, 0x97, 0x17, 0x29, 0xa6, 0x20, 0x0f,
	} },
	{ 28470, {
		0xac, 0xff, 0x3e, 0x9e, 0x18, 0xae, 0x86, 0x8b,
		0x56, 0x28, 0xd5, 0x8b, 0x69, 0x1a, 0x83, 0x04,
		0x2b, 0xa9, 0x0d, 0xb5, 0xdd, 0x9c, 0xed, 0x2b,
		0xef, 0x3e, 0xf7, 0x6e, 0xba, 0xb3, 0xfe, 0x2e,
	} },
};

static bool matches_table(const struct acpi_table_header *table, const struct panel_table *expected)
{
	u8 digest[SHA256_DIGEST_SIZE];

	if (table->length != expected->length)
		return false;
	sha256((const u8 *)table, table->length, digest);
	return !memcmp(digest, expected->digest, sizeof(digest));
}

static bool phn16_tables_match(void)
{
	struct acpi_table_header *table;
	bool dsdt, intel = false, nvidia = false;
	unsigned int instance;

	if (ACPI_FAILURE(acpi_get_table(ACPI_SIG_DSDT, 1, &table)))
		return false;
	dsdt = matches_table(table, &phn16_tables[0]);
	acpi_put_table(table);
	if (!dsdt)
		return false;

	for (instance = 1; !(intel && nvidia); instance++) {
		if (ACPI_FAILURE(acpi_get_table(ACPI_SIG_SSDT, instance, &table)))
			return false;
		intel |= matches_table(table, &phn16_tables[1]);
		nvidia |= matches_table(table, &phn16_tables[2]);
		acpi_put_table(table);
	}
	return true;
}

static bool phn16_nodes_match(struct drm_connector *intel, struct drm_connector *nvidia)
{
	acpi_handle gfx, dd1f, pegp, lcd0;
	struct acpi_device *panel;
	bool match;

	if (ACPI_FAILURE(acpi_get_handle(NULL, "\\_SB_.PC00.GFX0", &gfx)) ||
	    ACPI_FAILURE(acpi_get_handle(NULL, "\\_SB_.PC00.PEG1.PEGP", &pegp)) ||
	    ACPI_HANDLE(intel->dev->dev) != gfx || ACPI_HANDLE(nvidia->dev->dev) != pegp ||
	    ACPI_FAILURE(acpi_get_handle(gfx, "DD1F", &dd1f)) ||
	    ACPI_HANDLE_FWNODE(intel->fwnode) != dd1f ||
	    ACPI_FAILURE(acpi_get_handle(pegp, "LCD0", &lcd0)))
		return false;

	panel = acpi_get_acpi_dev(lcd0);
	if (!panel)
		return false;
	match = acpi_device_adr(panel) == PHN16_LCD0_ADR;
	acpi_dev_put(panel);
	return match;
}
#endif

int dmux_drm_bind_phn16_panel(struct dmux_drm_pins *pins,
	struct drm_connector *intel, struct drm_connector *nvidia, u32 display,
	struct dmux_drm_panel_route *out)
{
#if IS_ENABLED(CONFIG_ACPI) && IS_ENABLED(CONFIG_DMI) && IS_REACHABLE(CONFIG_CRYPTO_LIB_SHA256)
	struct dmux_drm_panel_route candidate = {
		.intel_panel = intel, .nv_panel = nvidia, .display = display,
		.acpi_id = PHN16_LCD0_ADR,
	};
	bool discrete;
	int ret;

	if (!pins || !intel || !nvidia || !out || !is_power_of_2(display) ||
	    !intel->dev->dev || !nvidia->dev->dev)
		return -EINVAL;
	if (out->intel_panel || out->nv_panel || out->intel_aux_held || out->uncertain)
		return -EBUSY;
	if (!dmi_match(DMI_SYS_VENDOR, "Acer") ||
	    !dmi_match(DMI_PRODUCT_NAME, "Predator PHN16-71") ||
	    !dmi_match(DMI_BIOS_VERSION, "V1.20"))
		return -ENODEV;
	if (intel->connector_type != DRM_MODE_CONNECTOR_eDP ||
	    nvidia->connector_type != DRM_MODE_CONNECTOR_eDP ||
	    strcmp(intel->dev->driver->name, "i915") ||
	    strcmp(nvidia->dev->driver->name, "nvidia-drm") ||
	    !phn16_tables_match() || !phn16_nodes_match(intel, nvidia))
		return -ENODEV;

	ret = dmux_drm_validate_panel_route(pins, &candidate, &discrete);
	if (ret)
		return ret;
	/* At bootstrap Intel AUX has not been reserved by this provider. */
	if (discrete)
		return -EBUSY;
	*out = candidate;
	return 0;
#else
	return -EOPNOTSUPP;
#endif
}
EXPORT_SYMBOL_GPL(dmux_drm_bind_phn16_panel);

/* MXDS(0) in the exact matched SSDT reads GGOV(DMMP). Other arguments
 * can write GPIOs and must never be used by this diagnostic.
 */
int dmux_phn16_read_mux_gpio(const struct dmux_drm_panel_route *route, u64 *raw)
{
#if IS_ENABLED(CONFIG_ACPI) && IS_ENABLED(CONFIG_DMI) && IS_REACHABLE(CONFIG_CRYPTO_LIB_SHA256)
	acpi_handle panel;
	union acpi_object query = { .type = ACPI_TYPE_INTEGER, .integer.value = 0 };
	struct acpi_object_list args = { .count = 1, .pointer = &query };
	unsigned long long value;
#endif
	if (!route || !raw || !route->intel_panel || !route->nv_panel)
		return -EINVAL;
#if IS_ENABLED(CONFIG_ACPI) && IS_ENABLED(CONFIG_DMI) && IS_REACHABLE(CONFIG_CRYPTO_LIB_SHA256)
	if (!dmi_match(DMI_SYS_VENDOR, "Acer") ||
	    !dmi_match(DMI_PRODUCT_NAME, "Predator PHN16-71") ||
	    !dmi_match(DMI_BIOS_VERSION, "V1.20") ||
	    !phn16_tables_match() || !phn16_nodes_match(route->intel_panel, route->nv_panel))
		return -ENODEV;
	if (ACPI_FAILURE(acpi_get_handle(NULL, "\\_SB_.PC00.PEG1.PEGP.LCD0", &panel)))
		return -ENODEV;
	if (ACPI_FAILURE(acpi_evaluate_integer(panel, "MXDS", &args, &value)))
		return -EIO;
	*raw = value;
	return 0;
#else
	return -EOPNOTSUPP;
#endif
}
