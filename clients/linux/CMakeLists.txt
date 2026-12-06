# The native GTK 4 client: a Python package, a launcher and a desktop entry.
# Installed beside the engine so a package (deb, Flatpak, AppImage) carries both.
cmake_minimum_required(VERSION 3.18)
if(NOT CMAKE_PROJECT_NAME)
  project(lighthouse_gtk NONE)
  include(GNUInstallDirs)
endif()

set(LIGHTHOUSE_GTK_DIR ${CMAKE_INSTALL_DATADIR}/lighthouse/gtk)

install(DIRECTORY lighthouse_gtk
        DESTINATION ${LIGHTHOUSE_GTK_DIR}
        COMPONENT DTApplication
        FILES_MATCHING PATTERN "*.py"
        PATTERN "__pycache__" EXCLUDE)

install(PROGRAMS lighthouse-gtk.in
        DESTINATION ${CMAKE_INSTALL_BINDIR}
        RENAME lighthouse-gtk
        COMPONENT DTApplication)

install(FILES io.github.douggreenak.Lighthouse.desktop
        DESTINATION ${CMAKE_INSTALL_DATADIR}/applications
        COMPONENT DTApplication)

install(FILES io.github.douggreenak.Lighthouse.metainfo.xml
        DESTINATION ${CMAKE_INSTALL_DATADIR}/metainfo
        COMPONENT DTApplication)

# the app icon, under the app's own id so the desktop entry finds it
foreach(size 16 22 24 32 48 64 256)
  install(FILES ${CMAKE_CURRENT_LIST_DIR}/../../data/pixmaps/${size}x${size}/darktable.png
          DESTINATION ${CMAKE_INSTALL_DATADIR}/icons/hicolor/${size}x${size}/apps
          RENAME io.github.douggreenak.Lighthouse.png
          COMPONENT DTApplication)
endforeach()
install(FILES ${CMAKE_CURRENT_LIST_DIR}/../../data/pixmaps/scalable/darktable.svg
        DESTINATION ${CMAKE_INSTALL_DATADIR}/icons/hicolor/scalable/apps
        RENAME io.github.douggreenak.Lighthouse.svg
        COMPONENT DTApplication)
