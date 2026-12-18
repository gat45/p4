#include "agent_tools.h"

static int valid_snapshot(const orbe_tool_snapshot *s) {
    if (!s) return 0;
    if (s->active_neurons > s->total_neurons) return 0;
    return 1;
}

int orbe_tools_run(const orbe_tool_call *calls, size_t n,
                   const orbe_tool_snapshot *snap,
                   orbe_tool_result *out, size_t out_cap) {
    if (!calls || !out || n == 0 || n > ORBE_TOOLS_MAX_CALLS ||
        out_cap < n || !valid_snapshot(snap)) return -1;
    /* Phase 1 : validation complete avant toute execution. */
    for (size_t i = 0; i < n; i++) {
        const orbe_tool_call *c = &calls[i];
        if (c->tool != ORBE_TOOL_RESOURCE_STATUS &&
            c->tool != ORBE_TOOL_MEMORY_FIT &&
            c->tool != ORBE_TOOL_NEURON_STATUS) return -2;
        if (c->tool == ORBE_TOOL_MEMORY_FIT) {
            if (c->bytes > ORBE_TOOLS_MAX_BYTES) return -3;
        } else if (c->bytes != 0) {
            return -3;
        }
        for (size_t j = 0; j < i; j++)
            if (calls[j].id == c->id) return -4;
    }
    uint32_t available = snap->free_ram > snap->ram_reserve
        ? snap->free_ram - snap->ram_reserve : 0u;
    /* Phase 2 : execution locale en lecture seule. */
    for (size_t i = 0; i < n; i++) {
        const orbe_tool_call *c = &calls[i];
        orbe_tool_result r;
        r.id = c->id;
        r.tool = c->tool;
        r.requested = c->bytes;
        r.available = available;
        r.fits = c->tool == ORBE_TOOL_MEMORY_FIT ? (c->bytes <= available) : false;
        r.active = snap->active_neurons;
        r.total = snap->total_neurons;
        r.audio_active = snap->audio_active;
        out[i] = r;
    }
    return 0;
}
