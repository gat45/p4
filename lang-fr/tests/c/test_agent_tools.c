#include <stdio.h>
#include "agent_tools.h"

static int fails = 0;
#define CHECK(cond) do { if (!(cond)) { printf("FAIL line %d: %s\n", __LINE__, #cond); fails++; } } while (0)

int main(void) {
    orbe_tool_snapshot snap = {2048, 512, 39, 100, true};
    orbe_tool_call calls[2] = {
        {1, ORBE_TOOL_MEMORY_FIT, 1536},
        {2, ORBE_TOOL_NEURON_STATUS, 0},
    };
    orbe_tool_result out[2];
    CHECK(orbe_tools_run(calls, 2, &snap, out, 2) == 0);
    CHECK(out[0].fits && !out[1].fits);
    CHECK(out[0].available == 1536 && out[0].id == 1);
    CHECK(out[1].active == 39 && out[1].total == 100 && out[1].audio_active);

    /* Reserve superieure au libre : disponible nul. */
    snap.free_ram = 256; snap.ram_reserve = 512;
    CHECK(orbe_tools_run(calls, 1, &snap, out, 1) == 0 && !out[0].fits && out[0].available == 0);
    snap = (orbe_tool_snapshot){2048, 512, 39, 100, true};

    /* Lot invalide : rien n'est execute, sortie intacte. */
    orbe_tool_call bad[2] = {{1, ORBE_TOOL_RESOURCE_STATUS, 0}, {1, ORBE_TOOL_NEURON_STATUS, 0}};
    out[0].id = 999;
    CHECK(orbe_tools_run(bad, 2, &snap, out, 2) < 0 && out[0].id == 999);

    orbe_tool_call unknown[1] = {{1, (orbe_tool_id)99, 0}};
    CHECK(orbe_tools_run(unknown, 1, &snap, out, 1) < 0);

    orbe_tool_call extra_arg[1] = {{1, ORBE_TOOL_RESOURCE_STATUS, 1}};
    CHECK(orbe_tools_run(extra_arg, 1, &snap, out, 1) < 0);

    orbe_tool_call too_many[5] = {{1, ORBE_TOOL_RESOURCE_STATUS, 0}, {2, ORBE_TOOL_RESOURCE_STATUS, 0},
                                  {3, ORBE_TOOL_RESOURCE_STATUS, 0}, {4, ORBE_TOOL_RESOURCE_STATUS, 0},
                                  {5, ORBE_TOOL_RESOURCE_STATUS, 0}};
    CHECK(orbe_tools_run(too_many, 5, &snap, out, 2) < 0);

    orbe_tool_call fit_bad[1] = {{1, ORBE_TOOL_MEMORY_FIT, 2147483648u}};
    CHECK(orbe_tools_run(fit_bad, 1, &snap, out, 1) < 0);

    orbe_tool_snapshot broken = {2048, 512, 101, 100, false};
    CHECK(orbe_tools_run(calls, 1, &broken, out, 1) < 0);

    CHECK(orbe_tools_run(NULL, 1, &snap, out, 1) < 0);
    CHECK(orbe_tools_run(calls, 0, &snap, out, 0) < 0);
    CHECK(orbe_tools_run(calls, 1, NULL, out, 1) < 0);
    CHECK(orbe_tools_run(calls, 1, &snap, NULL, 1) < 0);
    CHECK(orbe_tools_run(calls, 1, &snap, out, 0) < 0);

    if (fails) { printf("agent_tools C: %d echecs\n", fails); return 1; }
    printf("agent_tools C ok\n");
    return 0;
}
