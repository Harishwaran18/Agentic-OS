/*
 * AETHER kernel bridge — shared ABI.
 *
 * Single source of truth for the frame layout and the ring protocol.  It must
 * stay byte-compatible with aether/core/kernel_bus.py.
 *
 * Frame header (little-endian, 18 bytes), matching Python struct "<QHII":
 *
 *   offset  size  field
 *   0       8     seq            monotonic u64, starts at 1
 *   8       2     op_len         length of the op string, 1..64
 *   10      4     payload_len    length of payload, 0..1 MiB
 *   14      4     ts_ms          low 32 bits of unix time in milliseconds
 *
 * The op bytes, payload and MAC follow the header:
 *
 *   op[op_len] | payload[payload_len] | mac[32]
 *
 * mac = HMAC-SHA256(key, header || op || payload)
 *
 * In the ring, payloads live in a separate data region so a frame descriptor
 * is fixed-size; `payload_off` is a byte offset into that region.
 */

#ifndef AETHER_RING_H
#define AETHER_RING_H

#include <stdint.h>
#include <stddef.h>

#define AETHER_RING_MAGIC      0x41455448u  /* "AETH" */
#define AETHER_ABI_VERSION     1u
#define AETHER_MAX_OP          64u
#define AETHER_MAX_PAYLOAD     (1u << 20)
#define AETHER_MAC_LEN         32u

/* Canonical operations.  Drivers translate these to native calls. */
enum aether_op {
    AETHER_OP_OPEN = 1,
    AETHER_OP_READ,
    AETHER_OP_WRITE,
    AETHER_OP_CLOSE,
    AETHER_OP_SPAWN,
    AETHER_OP_MAP,
    AETHER_OP_SOCKET,
    AETHER_OP_POLL,
    AETHER_OP_SIGNAL,
    AETHER_OP_STAT,
    AETHER_OP_CLOCK_GETTIME,
    AETHER_OP_IOCTL
};

typedef struct {
    uint64_t seq;
    uint16_t op_len;
    uint32_t payload_len;
    uint32_t ts_ms;
    uint32_t payload_off;      /* offset into the ring data region */
    uint32_t flags;            /* 0 = request, 1 = response */
    uint8_t  op[AETHER_MAX_OP];
    uint8_t  mac[AETHER_MAC_LEN];
} aether_frame_desc_t;

typedef struct {
    uint32_t magic;
    uint32_t abi_version;
    uint32_t entries;          /* power of two */
    uint32_t head;             /* producer index */
    uint32_t tail;             /* consumer index */
    uint32_t dropped;
    uint32_t rejected;
    uint32_t data_size;        /* bytes in the data region */
    /* aether_frame_desc_t descriptors[entries] followed by data region */
} aether_ring_header_t;

typedef struct {
    uint32_t kind;             /* 1 = process, 2 = container, 3 = microvm */
    uint32_t flags;            /* read-only, no-network, deterministic */
    uint32_t path_count;
    const char *const *paths;  /* allowed filesystem roots */
} aether_sandbox_t;

typedef struct {
    aether_ring_header_t *header;
    aether_frame_desc_t  *descriptors;
    uint8_t              *data;
    void                 *backend;
} aether_ring_t;

/* Required bridge surface.  See platform/README.md. */
aether_ring_t *aether_ring_attach(uint32_t entries, uint32_t data_size);
int  aether_ring_poll(aether_ring_t *ring, aether_frame_desc_t *out, uint8_t *payload);
int  aether_ring_submit(aether_ring_t *ring, const aether_frame_desc_t *in, const uint8_t *payload);
int  aether_syscall_translate(uint32_t native_nr, uint32_t *canonical, void **args);
int  aether_sandbox_apply(const aether_sandbox_t *profile);
void aether_ring_detach(aether_ring_t *ring);

#endif /* AETHER_RING_H */
