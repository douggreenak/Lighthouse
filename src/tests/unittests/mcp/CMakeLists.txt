# White-box tests for the MCP bridge's path and name handling. Following
# test_filmicrgb.c, dt_bridge.c is #included directly for access to its static
# helpers, so the test needs the same json-glib flags the mcp target uses.
find_package(PkgConfig REQUIRED)
pkg_check_modules(JSON_GLIB REQUIRED json-glib-1.0)
pkg_check_modules(LCMS2 REQUIRED lcms2)

add_cmocka_test(test_mcp_paths
                # dt_bridge.c calls into the matte code, which is its own file
                SOURCES test_mcp_paths.c ${CMAKE_SOURCE_DIR}/src/mcp/dt_bridge_matte.c ${CMAKE_SOURCE_DIR}/src/mcp/mcp_reach.c ${CMAKE_SOURCE_DIR}/src/mcp/mcp_proof.c ${CMAKE_SOURCE_DIR}/src/mcp/mcp_dust.c ${CMAKE_SOURCE_DIR}/src/mcp/dt_bridge_faces.c ${CMAKE_SOURCE_DIR}/src/mcp/dt_bridge_layout.c
                LINK_LIBRARIES lib_darktable whereami cmocka ${JSON_GLIB_LIBRARIES} ${LCMS2_LIBRARIES})

target_include_directories(test_mcp_paths PRIVATE ${JSON_GLIB_INCLUDE_DIRS})
target_link_directories(test_mcp_paths PRIVATE ${JSON_GLIB_LIBRARY_DIRS})

if(WIN32)
    _copy_required_library(test_mcp_paths lib_darktable)
endif(WIN32)
