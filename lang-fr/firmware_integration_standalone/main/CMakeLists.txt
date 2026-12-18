idf_component_register(SRCS "../main.c" "../lang_model.c" "../transformer_step.c" INCLUDE_DIRS ".." REQUIRES heap freertos log)
if(ORBE_QUANT_HEADER)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE TR_QUANT_HEADER="${ORBE_QUANT_HEADER}")
endif()
