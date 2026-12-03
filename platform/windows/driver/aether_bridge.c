/*
 * AETHER Windows bridge — reference skeleton (KMDF).
 *
 * NOT BUILT IN CI. This file documents the driver structure and the security
 * checks the production driver must implement. It is intentionally small: the
 * bridge owns the ring and the sandbox, never agent logic or policy.
 *
 * See ../README.md and ../../shared/aether_ring.h.
 */

#include <ntddk.h>
#include <wdf.h>
#include "../../shared/aether_ring.h"

#define AETHER_POOL_TAG 'rehA'

typedef struct _AETHER_DEVICE_CONTEXT {
    aether_ring_t *ring;
    PVOID          section_object;
    BOOLEAN        sandbox_active;
} AETHER_DEVICE_CONTEXT, *PAETHER_DEVICE_CONTEXT;

WDF_DECLARE_CONTEXT_TYPE_WITH_NAME(AETHER_DEVICE_CONTEXT, AetherGetDeviceContext)

static VOID AetherEvtDeviceContextCleanup(_In_ WDFOBJECT Object);

static NTSTATUS AetherValidateDescriptor(
    _In_ const aether_frame_desc_t *desc,
    _In_ uint32_t entries,
    _In_ uint32_t data_size)
{
    if (desc->op_len == 0 || desc->op_len > AETHER_MAX_OP) {
        return STATUS_INVALID_PARAMETER;
    }
    if (desc->payload_len > AETHER_MAX_PAYLOAD) {
        return STATUS_INVALID_PARAMETER;
    }
    if (desc->payload_off > data_size ||
        desc->payload_len > data_size - desc->payload_off) {
        return STATUS_INVALID_PARAMETER;
    }
    if (entries == 0 || (entries & (entries - 1)) != 0) {
        return STATUS_INVALID_PARAMETER;
    }
    return STATUS_SUCCESS;
}

static NTSTATUS AetherEvtDeviceAdd(_In_ WDFDRIVER Driver, _Inout_ PWDFDEVICE_INIT DeviceInit)
{
    UNREFERENCED_PARAMETER(Driver);

    /* SDDL: SYSTEM and AppContainer only.  Must be set before create. */
    DECLARE_CONST_UNICODE_STRING(sddl, L"D:P(A;;GA;;;SY)(A;;GA;;;AC)");
    NTSTATUS status = WdfDeviceInitAssignSDDLString(DeviceInit, &sddl);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    WDF_OBJECT_ATTRIBUTES attributes;
    WDF_OBJECT_ATTRIBUTES_INIT_CONTEXT_TYPE(&attributes, AETHER_DEVICE_CONTEXT);
    attributes.EvtCleanupCallback = AetherEvtDeviceContextCleanup;

    WDFDEVICE device;
    status = WdfDeviceCreate(&DeviceInit, &attributes, &device);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    WDF_IO_QUEUE_CONFIG queue_config;
    WDF_IO_QUEUE_CONFIG_INIT_DEFAULT_QUEUE(&queue_config, WdfIoQueueDispatchSequential);
    /* EvtIoDeviceControl installs IOCTL handlers; see README. */
    return WdfIoQueueCreate(device, &queue_config, WDF_NO_OBJECT_ATTRIBUTES, WDF_NO_HANDLE);
}

static VOID AetherEvtDeviceContextCleanup(_In_ WDFOBJECT Object)
{
    PAETHER_DEVICE_CONTEXT context = AetherGetDeviceContext(Object);
    if (context->ring != NULL) {
        aether_ring_detach(context->ring);
        context->ring = NULL;
    }
    if (context->section_object != NULL) {
        ObDereferenceObject(context->section_object);
        context->section_object = NULL;
    }
}

NTSTATUS DriverEntry(_In_ PDRIVER_OBJECT DriverObject, _In_ PUNICODE_STRING RegistryPath)
{
    WDF_DRIVER_CONFIG config;
    WDF_DRIVER_CONFIG_INIT(&config, AetherEvtDeviceAdd);
    return WdfDriverCreate(DriverObject, RegistryPath, WDF_NO_OBJECT_ATTRIBUTES, &config, WDF_NO_HANDLE);
}
