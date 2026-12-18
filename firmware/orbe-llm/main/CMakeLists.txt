idf_component_register(SRCS "main.c" "lang_model.c" "agent_tools.c" "ngram_lookup.c" "ngram_safe.c" "transformer_step.c" "orbe_text.c" INCLUDE_DIRS "." ".." REQUIRES esp_hw_support heap freertos log picotts)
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

# Off by default. Compile only the bounded ALGO diagnostic, not neural tool execution.
if(ORBE_ALGO_PROTOCOL)
    set(ALGO_DIR "${CMAKE_CURRENT_LIST_DIR}/../../../lang-fr/precision_lab")
    target_sources(${COMPONENT_LIB} PRIVATE "${ALGO_DIR}/p4_algo_protocol.c" "${ALGO_DIR}/p4_algo.c")
    target_include_directories(${COMPONENT_LIB} PRIVATE "${ALGO_DIR}")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE ORBE_ALGO_PROTOCOL=1)
endif()
