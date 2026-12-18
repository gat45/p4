#pragma once
#include <esp_err.h>
/* Single owner. Prompt must contain >=1 valid token; buffers must not overlap.
 * Returns generated count or negative error (ignore output on error).
 * -1: invalid/uninitialized, no mutation; -2: interrupted, session reset.
 * max_new=0 is a non-mutating no-op for a valid request.
 */
esp_err_t lang_model_init(void);
int lang_model_generate(const int *prompt_ids,int n_prompt,int *out_ids,int max_new);
void lang_model_reset(void);
void lang_model_deinit(void);
