cmake_minimum_required(VERSION 3.16)
project(quincy_whisper LANGUAGES C CXX)

if(NOT EXISTS "${QUINCY_WHISPER_SOURCE}/include/whisper.h")
  message(FATAL_ERROR "Set QUINCY_WHISPER_SOURCE to the extracted whisper.cpp v1.8.2 source")
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
add_subdirectory("${QUINCY_WHISPER_SOURCE}" "${CMAKE_CURRENT_BINARY_DIR}/whisper" EXCLUDE_FROM_ALL)

add_library(quincy_whisper SHARED speech_jni.cpp)
target_link_libraries(quincy_whisper PRIVATE whisper)
target_link_options(quincy_whisper PRIVATE "-Wl,-z,max-page-size=16384" "-Wl,-z,common-page-size=16384")
