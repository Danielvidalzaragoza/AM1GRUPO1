# ----------------------------------------------------------------------------
# Plugin GBSPropio para GMAT  ·  PEI 2 (MUSE, Ampliación de Matemáticas I)
#
# Compila libGBSPropio (.dll en Windows, .so en Linux) SIN recompilar GMAT:
#   * cabeceras: código fuente de GMAT de la MISMA versión que tu instalación
#                (etiqueta R2026a de https://github.com/nasa/GMAT)
#   * enlazado:  libGmatBase / libGmatUtil de tu instalación (GMAT_ROOT/bin).
#                En Windows no vienen los .lib, así que se generan aquí a partir
#                de las DLL con dumpbin + lib (herramientas de Visual Studio).
#   * Python:    el de tu sistema (debe tener numpy). Tiene que ser el mismo
#                que luego ejecuta lanzar_gmat.py y la interfaz.
#
# Uso (en Windows basta con compilar_windows.bat; ver PEI_2/INSTALACION.md):
#   cmake -S . -B build -DGMAT_SOURCE=<fuente GMAT> -DGMAT_ROOT=<instalación GMAT>
#   cmake --build build --config Release
# ----------------------------------------------------------------------------
cmake_minimum_required(VERSION 3.16)
project(GBSPropio CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(GMAT_SOURCE "" CACHE PATH "Código fuente de GMAT (contiene src/base y src/gmatutil)")
set(GMAT_ROOT   "" CACHE PATH "Instalación de GMAT (contiene bin/ y plugins/)")
if(NOT EXISTS "${GMAT_SOURCE}/src/base/propagator/Integrator.hpp")
  message(FATAL_ERROR "GMAT_SOURCE no válido: ${GMAT_SOURCE}")
endif()
if(NOT EXISTS "${GMAT_ROOT}/bin")
  message(FATAL_ERROR "GMAT_ROOT no válido: ${GMAT_ROOT}")
endif()

find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Embed)
message(STATUS "Python para el plugin: ${Python3_VERSION} (${Python3_EXECUTABLE})")

# --- Directorios de cabeceras de GMAT (todas las subcarpetas con .hpp) --------
file(GLOB_RECURSE GMAT_HEADERS
     "${GMAT_SOURCE}/src/base/*.hpp" "${GMAT_SOURCE}/src/gmatutil/*.hpp"
     "${GMAT_SOURCE}/src/base/*.h"   "${GMAT_SOURCE}/src/gmatutil/*.h")
set(GMAT_INCLUDE_DIRS "")
foreach(h ${GMAT_HEADERS})
  get_filename_component(d "${h}" DIRECTORY)
  list(APPEND GMAT_INCLUDE_DIRS "${d}")
endforeach()
list(REMOVE_DUPLICATES GMAT_INCLUDE_DIRS)

# --- Bibliotecas de GMAT --------------------------------------------------------
if(MSVC)
  # Generar libGmatBase.lib y libGmatUtil.lib a partir de las DLL
  set(GMAT_LIBS "")
  foreach(L libGmatBase libGmatUtil)
    set(dll "${GMAT_ROOT}/bin/${L}.dll")
    if(NOT EXISTS "${dll}")
      message(FATAL_ERROR "No encuentro ${dll}")
    endif()
    set(txt "${CMAKE_BINARY_DIR}/${L}_exports.txt")
    set(def "${CMAKE_BINARY_DIR}/${L}.def")
    set(lib "${CMAKE_BINARY_DIR}/${L}.lib")
    if(NOT EXISTS "${lib}")
      execute_process(COMMAND dumpbin /NOLOGO /EXPORTS "${dll}"
                      OUTPUT_FILE "${txt}" RESULT_VARIABLE rc)
      if(NOT rc EQUAL 0)
        message(FATAL_ERROR "dumpbin falló. Abre 'x64 Native Tools Command Prompt for VS 2022'.")
      endif()
      file(STRINGS "${txt}" lineas REGEX "^ +[0-9]+ +[0-9A-Fa-f]+ +[0-9A-Fa-f]+ +[^ ]+")
      file(WRITE "${def}" "LIBRARY ${L}\nEXPORTS\n")
      foreach(linea IN LISTS lineas)
        string(REGEX REPLACE "^ +[0-9]+ +[0-9A-Fa-f]+ +[0-9A-Fa-f]+ +([^ ]+).*$" "\\1" simbolo "${linea}")
        file(APPEND "${def}" "    ${simbolo}\n")
      endforeach()
      execute_process(COMMAND lib /NOLOGO /DEF:${def} /MACHINE:X64 /OUT:${lib}
                      RESULT_VARIABLE rc)
      if(NOT rc EQUAL 0)
        message(FATAL_ERROR "lib.exe no pudo crear ${lib}")
      endif()
    endif()
    list(APPEND GMAT_LIBS "${lib}")
  endforeach()
else()
  find_library(GMATBASE GmatBase PATHS "${GMAT_ROOT}/bin" NO_DEFAULT_PATH REQUIRED)
  find_library(GMATUTIL GmatUtil PATHS "${GMAT_ROOT}/bin" NO_DEFAULT_PATH REQUIRED)
  set(GMAT_LIBS ${GMATBASE} ${GMATUTIL})
endif()

# --- Plugin -------------------------------------------------------------------
add_library(GBSPropio SHARED
  src/GBSPropio.cpp
  src/GBSPropioFactory.cpp
  src/GmatPluginFunctions.cpp)

target_include_directories(GBSPropio PRIVATE src ${GMAT_INCLUDE_DIRS})
target_link_libraries(GBSPropio PRIVATE ${GMAT_LIBS} Python3::Python)

# Mismas definiciones que usa GMAT para compilar sus plugins (CMakeLists.txt de GMAT)
target_compile_definitions(GBSPropio PRIVATE _DYNAMICLINK NO_GCC_PRAGMA UNICODE _UNICODE USE_64_BIT_LONGS)
if(UNIX)
  target_compile_definitions(GBSPropio PRIVATE LINUX_MAC)
  target_compile_options(GBSPropio PRIVATE -fPIC -fno-strict-aliasing)
endif()
if(MSVC)
  target_compile_options(GBSPropio PRIVATE /wd4430 /wd4251 /wd4231 /wd4996 /EHsc)
  # Compilar SIEMPRE en Release: GMAT usa el runtime de Release (MSVCP140.dll)
endif()

# Todos los plugins de GMAT empiezan por "lib"
set_target_properties(GBSPropio PROPERTIES PREFIX "lib" DEFINE_SYMBOL "GBSPROPIO_EXPORTS")

# "cmake --install build" copia el plugin a GMAT_ROOT/plugins
install(TARGETS GBSPropio RUNTIME DESTINATION "${GMAT_ROOT}/plugins"
                          LIBRARY DESTINATION "${GMAT_ROOT}/plugins")
