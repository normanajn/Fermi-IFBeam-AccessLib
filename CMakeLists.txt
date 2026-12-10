# Fermi-IFBeam-AccessLib — C/C++ library, C API, pybind11 module, CLI and tests.
# The Python package (src/fermi_ifbeam) is built separately with pip; see docs/INSTALL.md.
cmake_minimum_required(VERSION 3.16)
project(fermi_ifbeam_accesslib VERSION 0.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_CXX_VISIBILITY_PRESET hidden)
set(CMAKE_VISIBILITY_INLINES_HIDDEN ON)

option(BUILD_SHARED_LIBS "Build ifbeam_access as a shared library" ON)
option(IFBEAM_BUILD_TESTS "Build CppUnit tests" ON)
option(IFBEAM_BUILD_PYTHON "Build the pybind11 module fermi_ifbeam._native" ON)
option(IFBEAM_PYTHON_INPLACE "Copy the built _native module into src/fermi_ifbeam/" ON)
option(IFBEAM_BUILD_TOOLS "Build the ifbeam-cpp command-line tool" ON)
option(IFBEAM_BUILD_EXAMPLES "Build the C and C++ examples" ON)

include(GNUInstallDirs)
include(CMakePackageConfigHelpers)

# Installed executables find the library relative to themselves.
if(APPLE)
  set(CMAKE_INSTALL_RPATH "@loader_path/../${CMAKE_INSTALL_LIBDIR}")
elseif(UNIX)
  set(CMAKE_INSTALL_RPATH "$ORIGIN/../${CMAKE_INSTALL_LIBDIR}")
endif()

find_package(CURL REQUIRED)

if(MSVC)
  add_compile_options(/W4 /utf-8 /EHsc)
  add_compile_definitions(_CRT_SECURE_NO_WARNINGS NOMINMAX)
else()
  add_compile_options(-Wall -Wextra)
endif()

set(IFBEAM_SOURCES
  src/cpp/timeutil.cpp
  src/cpp/parse.cpp
  src/cpp/transport_curl.cpp
  src/cpp/client.cpp
  src/cpp/beamfolder.cpp
  src/cpp/c_api.cpp)

# One object library, linked into the shared/static library and the Python module.
add_library(ifbeam_access_obj OBJECT ${IFBEAM_SOURCES})
target_include_directories(ifbeam_access_obj PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/src/include>)
target_compile_definitions(ifbeam_access_obj PRIVATE IFBEAM_BUILDING)
target_link_libraries(ifbeam_access_obj PUBLIC CURL::libcurl)
if(BUILD_SHARED_LIBS)
  target_compile_definitions(ifbeam_access_obj PUBLIC IFBEAM_SHARED)
endif()

add_library(ifbeam_access $<TARGET_OBJECTS:ifbeam_access_obj>)
add_library(ifbeam::ifbeam_access ALIAS ifbeam_access)
target_include_directories(ifbeam_access PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/src/include>
  $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>)
target_link_libraries(ifbeam_access PUBLIC CURL::libcurl)
if(BUILD_SHARED_LIBS)
  target_compile_definitions(ifbeam_access INTERFACE IFBEAM_SHARED)
endif()
set_target_properties(ifbeam_access PROPERTIES
  VERSION ${PROJECT_VERSION} SOVERSION ${PROJECT_VERSION_MAJOR}
  OUTPUT_NAME ifbeam_access)

if(IFBEAM_BUILD_TOOLS)
  add_executable(ifbeam-cpp src/cpp/tools/ifbeam_cpp.cpp)
  target_link_libraries(ifbeam-cpp PRIVATE ifbeam_access)
  install(TARGETS ifbeam-cpp RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
endif()

if(IFBEAM_BUILD_EXAMPLES)
  add_executable(ifbeam_c_example examples/c/ifbeam_c_example.c)
  target_link_libraries(ifbeam_c_example PRIVATE ifbeam_access)
  add_executable(ifbeam_cpp_example examples/cpp/ifbeam_cpp_example.cpp)
  target_link_libraries(ifbeam_cpp_example PRIVATE ifbeam_access)
endif()

# ---------------------------------------------------------------- Python ---
if(IFBEAM_BUILD_PYTHON)
  if(NOT Python_EXECUTABLE AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/venv/bin/python")
    set(Python_EXECUTABLE "${CMAKE_CURRENT_SOURCE_DIR}/venv/bin/python")
  endif()
  find_package(Python COMPONENTS Interpreter Development.Module)
  set(PYBIND11_FINDPYTHON ON)
  find_package(pybind11 CONFIG QUIET)
  if(NOT pybind11_FOUND AND Python_EXECUTABLE)
    # pip-installed pybind11 (EL9, Windows): ask the interpreter where it is
    execute_process(COMMAND "${Python_EXECUTABLE}" -m pybind11 --cmakedir
                    OUTPUT_VARIABLE _ifb_pybind11_dir OUTPUT_STRIP_TRAILING_WHITESPACE
                    RESULT_VARIABLE _ifb_pybind11_rc ERROR_QUIET)
    if(_ifb_pybind11_rc EQUAL 0 AND EXISTS "${_ifb_pybind11_dir}")
      find_package(pybind11 CONFIG PATHS "${_ifb_pybind11_dir}" NO_DEFAULT_PATH)
    endif()
  endif()
  if(pybind11_FOUND AND Python_FOUND)
    pybind11_add_module(_native MODULE src/cpp/python/native_module.cpp $<TARGET_OBJECTS:ifbeam_access_obj>)
    target_include_directories(_native PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src/include)
    target_compile_definitions(_native PRIVATE IFBEAM_BUILDING)
    target_link_libraries(_native PRIVATE CURL::libcurl)
    if(IFBEAM_PYTHON_INPLACE)
      add_custom_command(TARGET _native POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy $<TARGET_FILE:_native> ${CMAKE_CURRENT_SOURCE_DIR}/src/fermi_ifbeam/
        COMMENT "Copying _native into src/fermi_ifbeam/")
    endif()
    if(NOT DEFINED IFBEAM_PYTHON_INSTALL_DIR)
      execute_process(COMMAND ${Python_EXECUTABLE} -c "import sysconfig; print(sysconfig.get_path('platlib'))"
        OUTPUT_VARIABLE IFBEAM_PYTHON_INSTALL_DIR OUTPUT_STRIP_TRAILING_WHITESPACE)
    endif()
    install(TARGETS _native LIBRARY DESTINATION ${IFBEAM_PYTHON_INSTALL_DIR}/fermi_ifbeam)
    message(STATUS "pybind11 module: ${Python_EXECUTABLE} -> ${IFBEAM_PYTHON_INSTALL_DIR}/fermi_ifbeam")
  else()
    message(WARNING "pybind11 or Python development files not found: skipping fermi_ifbeam._native")
  endif()
endif()

# ----------------------------------------------------------------- Tests ---
if(IFBEAM_BUILD_TESTS)
  find_package(PkgConfig QUIET)
  if(PkgConfig_FOUND)
    pkg_check_modules(CPPUNIT IMPORTED_TARGET cppunit)
  endif()
  if(NOT CPPUNIT_FOUND)
    find_path(CPPUNIT_INCLUDE_DIR cppunit/TestCase.h)
    find_library(CPPUNIT_LIBRARY NAMES cppunit cppunit_dll)
    if(CPPUNIT_INCLUDE_DIR AND CPPUNIT_LIBRARY)
      add_library(PkgConfig::CPPUNIT UNKNOWN IMPORTED)
      set_target_properties(PkgConfig::CPPUNIT PROPERTIES
        IMPORTED_LOCATION ${CPPUNIT_LIBRARY} INTERFACE_INCLUDE_DIRECTORIES ${CPPUNIT_INCLUDE_DIR})
      set(CPPUNIT_FOUND TRUE)
    endif()
  endif()
  if(CPPUNIT_FOUND)
    enable_testing()
    set(_fix "${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures")
    add_executable(ifbeam_tests tests/cpp/test_main.cpp tests/cpp/test_time.cpp tests/cpp/test_parse.cpp
                                tests/cpp/test_client.cpp tests/cpp/test_beamfolder.cpp)
    add_executable(ifbeam_live_tests tests/cpp/test_main.cpp tests/cpp/test_live.cpp)
    foreach(t ifbeam_tests ifbeam_live_tests)
      target_link_libraries(${t} PRIVATE ifbeam_access PkgConfig::CPPUNIT)
      target_compile_definitions(${t} PRIVATE IFBEAM_FIXTURE_DIR="${_fix}")
    endforeach()
    add_test(NAME offline COMMAND ifbeam_tests)
    add_test(NAME live COMMAND ifbeam_live_tests)   # no-op unless IFBEAM_LIVE=1
    set_tests_properties(live PROPERTIES LABELS live TIMEOUT 300)
  else()
    message(WARNING "CppUnit not found: tests disabled")
  endif()
endif()

# --------------------------------------------------------------- Install ---
install(TARGETS ifbeam_access EXPORT ifbeam_accessTargets
  LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
  ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
  RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(DIRECTORY src/include/ifbeam DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(EXPORT ifbeam_accessTargets NAMESPACE ifbeam:: DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/ifbeam_access)
configure_package_config_file(cmake/ifbeam_accessConfig.cmake.in
  ${CMAKE_CURRENT_BINARY_DIR}/ifbeam_accessConfig.cmake
  INSTALL_DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/ifbeam_access)
write_basic_package_version_file(${CMAKE_CURRENT_BINARY_DIR}/ifbeam_accessConfigVersion.cmake
  COMPATIBILITY SameMajorVersion)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/ifbeam_accessConfig.cmake
              ${CMAKE_CURRENT_BINARY_DIR}/ifbeam_accessConfigVersion.cmake
        DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/ifbeam_access)
configure_file(cmake/ifbeam_access.pc.in ${CMAKE_CURRENT_BINARY_DIR}/ifbeam_access.pc @ONLY)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/ifbeam_access.pc DESTINATION ${CMAKE_INSTALL_LIBDIR}/pkgconfig)
install(DIRECTORY man/ DESTINATION ${CMAKE_INSTALL_MANDIR} FILES_MATCHING PATTERN "*.[13]")
