idf_component_register(SRCS "main.c" "lang_model.c" "agent_tools.c" "ngram_lookup.c" "ngram_safe.c" "transformer_step.c" "orbe_text.c" "orbe_bpe.c" INCLUDE_DIRS "." ".." REQUIRES esp_hw_support heap freertos log esp_timer picotts esp_driver_i2s esp_driver_i2c esp_driver_uart)
# Off by default. Compile only the read-only tool registry diagnostic.
if(ORBE_AGENT_TOOLS)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_AGENT_TOOLS=1)
endif()
# N-gram lookup + logits blending are built; no binary table is flashed by default.
if(ORBE_NGRAM)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_NGRAM=1)
endif()
# Optional generated low-bit weights: -DORBE_QUANT_HEADER=/absolute/path/to/header.h
if(ORBE_QUANT_HEADER)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE TR_QUANT_HEADER="${ORBE_QUANT_HEADER}")
endif()

# Off by default. PicoTTS fr-FR : décode le texte généré et vérifie la sortie PCM.
if(ORBE_TTS)
    target_sources(${COMPONENT_LIB} PRIVATE "orbe_tts.c")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_TTS=1)
endif()

# Off by default. Requiert ORBE_TTS. Sort le PCM PicoTTS sur I2S + ES8311
# (LilyGO T-Display P4 rev 1.0). Compile seulement : pas testé sur carte.
if(ORBE_TTS_I2S)
    if(NOT ORBE_TTS)
        message(FATAL_ERROR "ORBE_TTS_I2S requires -DORBE_TTS=1")
    endif()
    target_sources(${COMPONENT_LIB} PRIVATE "orbe_audio_out.c")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_TTS_I2S=1)
endif()

# Off by default. Runtime minGRU borné d224 (331 200 paramètres, poids Q8) :
# diagnostic de génération et chronométrage émulé, pas une mesure silicium.
if(ORBE_MINGRU)
    target_sources(${COMPONENT_LIB} PRIVATE "orbe_mingru.c")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_MINGRU=1)
endif()

# Off by default. Engram P4 (table 4096 x 96, V1024, d96, 411 744 paramètres Q8)
# branché dans transformer_step.c avant la LayerNorm finale.
if(ORBE_ENGRAM)
    target_sources(${COMPONENT_LIB} PRIVATE "orbe_engram.c")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_ENGRAM=1)
endif()

# Off by default. Compile only the bounded ALGO diagnostic, not neural tool execution.
if(ORBE_ALGO_PROTOCOL)
    set(ALGO_DIR "${CMAKE_CURRENT_LIST_DIR}/../../../lang-fr/precision_lab")
    target_sources(${COMPONENT_LIB} PRIVATE "${ALGO_DIR}/p4_algo_protocol.c" "${ALGO_DIR}/p4_algo.c")
    target_include_directories(${COMPONENT_LIB} PRIVATE "${ALGO_DIR}")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_ALGO_PROTOCOL=1)
endif()
