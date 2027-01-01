include_directories(${DARKTABLE_BINDIR})

find_package(PkgConfig REQUIRED)
pkg_check_modules(JSON_GLIB REQUIRED json-glib-1.0)
find_package(JPEG REQUIRED)
pkg_check_modules(LCMS2 REQUIRED lcms2)

add_executable(darktable-mcp
  main.c
  mcp_jsonrpc.c
  mcp_tools.c
  mcp_remote.c
  mcp_qr.c
  mcp_reach.c
  mcp_proof.c
  mcp_dust.c
  dt_bridge.c
  dt_bridge_ai.c
  dt_bridge_denoise.c
  dt_bridge_fill.c
  dt_bridge_matte.c
  dt_bridge_faces.c
  dt_bridge_layout.c
  dt_bridge_merge.c)

set_target_properties(darktable-mcp PROPERTIES LINKER_LANGUAGE C)

target_include_directories(darktable-mcp PRIVATE ${JSON_GLIB_INCLUDE_DIRS} ${JPEG_INCLUDE_DIR})
target_link_directories(darktable-mcp PRIVATE ${JSON_GLIB_LIBRARY_DIRS})
target_link_libraries(darktable-mcp lib_darktable whereami ${JSON_GLIB_LIBRARIES} ${JPEG_LIBRARIES} ${LCMS2_LIBRARIES})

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
# copied from the installed darktable-mcp, not from the build tree: installing a target rewrites its run path, and a
# plain file copy of the built program would keep looking for libraries in the build folder and the current one
set(_engine_dir "${CMAKE_INSTALL_BINDIR}")
if(NOT IS_ABSOLUTE "${_engine_dir}")
  set(_engine_dir "\${CMAKE_INSTALL_PREFIX}/${_engine_dir}")
endif()
# file(INSTALL) adds DESTDIR to the destination itself and lists the copy in install_manifest.txt, so uninstall finds it
install(CODE "file(INSTALL DESTINATION \"${_engine_dir}\" TYPE PROGRAM RENAME lighthouse-engine${CMAKE_EXECUTABLE_SUFFIX}
     FILES \"\$ENV{DESTDIR}${_engine_dir}/darktable-mcp${CMAKE_EXECUTABLE_SUFFIX}\")"
  COMPONENT DTApplication)

# lighthouse-merge: HDR exposure fusion and panorama stitching for the engine's merge_images tool. It is its own program
# so the engine does not depend on OpenCV; without these OpenCV modules it is simply not built and merge_images answers
# that this build has no merge support.
set(LH_MERGE_MODULES core imgproc imgcodecs photo stitching features2d calib3d flann)
# the config file only accepts its own major version, so 5 (Homebrew, MSYS2) and 4 (most distros) are tried in turn
find_package(OpenCV 5 COMPONENTS core imgproc imgcodecs photo stitching QUIET)
if(NOT OpenCV_FOUND)
  find_package(OpenCV 4 COMPONENTS core imgproc imgcodecs photo stitching QUIET)
endif()
if(OpenCV_FOUND)
  set(LH_MERGE_INCLUDES ${OpenCV_INCLUDE_DIRS})
  set(LH_MERGE_LIBS ${OpenCV_LIBS})
else()
  # Debian/Ubuntu split OpenCV into per-module packages and ship OpenCVConfig.cmake only in the big metapackage
  find_path(LH_MERGE_INC NAMES opencv2/core.hpp PATH_SUFFIXES opencv4 opencv5)
  set(LH_MERGE_LIBS "")
  set(_lh_ok ${LH_MERGE_INC})
  foreach(_m ${LH_MERGE_MODULES})
    find_library(LH_MERGE_LIB_${_m} NAMES opencv_${_m})
    if(LH_MERGE_LIB_${_m})
      list(APPEND LH_MERGE_LIBS ${LH_MERGE_LIB_${_m}})
    else()
      set(_lh_ok FALSE)
    endif()
  endforeach()
  set(LH_MERGE_INCLUDES ${LH_MERGE_INC})
  if(_lh_ok)
    set(OpenCV_FOUND TRUE)
  endif()
endif()
if(OpenCV_FOUND)
  add_executable(lighthouse-merge ../merge/lighthouse_merge.cc)
  target_include_directories(lighthouse-merge SYSTEM PRIVATE ${LH_MERGE_INCLUDES})
  target_link_libraries(lighthouse-merge ${LH_MERGE_LIBS})
  set_target_properties(lighthouse-merge PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED ON)
  if(WIN32)
    _detach_debuginfo(lighthouse-merge bin)
  else()
    set_target_properties(lighthouse-merge PROPERTIES INSTALL_RPATH ${RPATH_ORIGIN}/${REL_BIN_TO_LIBDIR}
                          RUNTIME_OUTPUT_DIRECTORY ${DARKTABLE_BINDIR})
  endif(WIN32)
  install(TARGETS lighthouse-merge DESTINATION ${CMAKE_INSTALL_BINDIR} COMPONENT DTApplication)
  message(STATUS "lighthouse-merge (HDR merge and panorama stitching) will be built")
else()
  message(STATUS "OpenCV photo/stitching modules not found: HDR merge and panorama stitching disabled")
endif()
