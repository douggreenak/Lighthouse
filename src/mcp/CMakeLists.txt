include_directories(${DARKTABLE_BINDIR})

find_package(PkgConfig REQUIRED)
pkg_check_modules(JSON_GLIB REQUIRED json-glib-1.0)
find_package(JPEG REQUIRED)

add_executable(darktable-mcp
  main.c
  mcp_jsonrpc.c
  mcp_tools.c
  dt_bridge.c
  dt_bridge_ai.c)

set_target_properties(darktable-mcp PROPERTIES LINKER_LANGUAGE C)

target_include_directories(darktable-mcp PRIVATE ${JSON_GLIB_INCLUDE_DIRS} ${JPEG_INCLUDE_DIR})
target_link_directories(darktable-mcp PRIVATE ${JSON_GLIB_LIBRARY_DIRS})
target_link_libraries(darktable-mcp lib_darktable whereami ${JSON_GLIB_LIBRARIES} ${JPEG_LIBRARIES})

if(WIN32)
  _detach_debuginfo(darktable-mcp bin)
else()
  set_target_properties(darktable-mcp
                        PROPERTIES
                        INSTALL_RPATH ${RPATH_ORIGIN}/${REL_BIN_TO_LIBDIR}
                        RUNTIME_OUTPUT_DIRECTORY ${DARKTABLE_BINDIR})
endif(WIN32)

install(TARGETS darktable-mcp DESTINATION ${CMAKE_INSTALL_BINDIR} COMPONENT DTApplication)

# the native clients start the engine under a name that does not say "AI agent".
# it is the same program, so it is a copy rather than a symlink, which MSI/dmg
# packaging and Windows handle badly
add_custom_command(TARGET darktable-mcp POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy_if_different
          $<TARGET_FILE:darktable-mcp>
          $<TARGET_FILE_DIR:darktable-mcp>/lighthouse-engine${CMAKE_EXECUTABLE_SUFFIX}
  COMMENT "lighthouse-engine (copy of darktable-mcp)")
install(PROGRAMS $<TARGET_FILE_DIR:darktable-mcp>/lighthouse-engine${CMAKE_EXECUTABLE_SUFFIX}
        DESTINATION ${CMAKE_INSTALL_BINDIR} COMPONENT DTApplication)
