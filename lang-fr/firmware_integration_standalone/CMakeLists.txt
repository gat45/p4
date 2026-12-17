idf_component_register(
    SRCS "main.c" "world_guard.c" "lang_model.c"
    INCLUDE_DIRS "."
    REQUIRES esp_timer
)
# Poids : copier transformer_q8.h + transformer_vectors.h ici avant build.