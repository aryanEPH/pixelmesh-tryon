cmake_minimum_required(VERSION 3.16)
project(garment_core LANGUAGES C)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(GC_BUILD_SHARED "Build garment_core as a shared library (OFF for static iOS/Android builds)" ON)
option(ENABLE_SANITIZERS "Enable AddressSanitizer and UndefinedBehaviorSanitizer on Clang/GCC" OFF)

if(GC_BUILD_SHARED)
    add_library(garment_core SHARED src/garment_core.c)
    target_compile_definitions(garment_core PRIVATE GC_BUILD_SHARED)
else()
    add_library(garment_core STATIC src/garment_core.c)
    target_compile_definitions(garment_core PUBLIC GC_STATIC)
endif()

target_include_directories(garment_core
    PUBLIC
        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
        $<INSTALL_INTERFACE:include>
)

set_target_properties(garment_core PROPERTIES
    C_VISIBILITY_PRESET hidden
    POSITION_INDEPENDENT_CODE ON
)

if(MSVC)
    target_compile_options(garment_core PRIVATE /W4 /WX)
else()
    target_compile_options(garment_core PRIVATE -Wall -Wextra -Wpedantic -Werror)
    target_link_libraries(garment_core PRIVATE m)
    if(ENABLE_SANITIZERS)
        target_compile_options(garment_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
        target_link_options(garment_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
    endif()
endif()

include(CTest)
if(BUILD_TESTING)
    add_executable(test_core tests/test_core.c)
    target_link_libraries(test_core PRIVATE garment_core)
    target_include_directories(test_core PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    if(MSVC)
        target_compile_options(test_core PRIVATE /W4)
    else()
        target_compile_options(test_core PRIVATE -Wall -Wextra -Wpedantic)
        target_link_libraries(test_core PRIVATE m)
        if(ENABLE_SANITIZERS)
            target_compile_options(test_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
            target_link_options(test_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
        endif()
    endif()
    add_test(NAME test_core COMMAND test_core)
endif()
