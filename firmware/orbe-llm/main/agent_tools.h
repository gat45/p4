#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
/* Registre d'outils en lecture seule, sans allocation ni I/O.
 * Le lot entier est valide avant toute execution. Aucun shell/reseau.
 * Les valeurs viennent d'un instantane fourni par l'appelant. */
#define ORBE_TOOLS_MAX_CALLS 4u
#define ORBE_TOOLS_MAX_BYTES 2147483647u

typedef enum {
    ORBE_TOOL_RESOURCE_STATUS = 1,
    ORBE_TOOL_MEMORY_FIT = 2,
    ORBE_TOOL_NEURON_STATUS = 3
} orbe_tool_id;

typedef struct {
    uint32_t free_ram;
    uint32_t ram_reserve;
    uint32_t active_neurons;
    uint32_t total_neurons;
    bool audio_active;
} orbe_tool_snapshot;

typedef struct {
    uint32_t id;
    orbe_tool_id tool;
    uint32_t bytes;
} orbe_tool_call;

typedef struct {
    uint32_t id;
    orbe_tool_id tool;
    uint32_t requested;
    uint32_t available;
    bool fits;
    uint32_t active;
    uint32_t total;
    bool audio_active;
} orbe_tool_result;

/* Retourne 0 si le lot et l'instantane sont valides, <0 sinon (aucune sortie
 * n'est produite en cas d'erreur). */
int orbe_tools_run(const orbe_tool_call *calls, size_t n,
                   const orbe_tool_snapshot *snap,
                   orbe_tool_result *out, size_t out_cap);
