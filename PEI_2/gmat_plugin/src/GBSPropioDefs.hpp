//------------------------------------------------------------------------------
// GBSPropioDefs.hpp  ·  PEI 2 (MUSE, Ampliación de Matemáticas I)
//
// Macros de exportación de la DLL, copiadas del patrón de los plugins oficiales
// de GMAT (plugins/ExtraPropagatorsPlugin/src/base/include/ExtraPropagatorDefs.hpp).
//------------------------------------------------------------------------------
#ifndef GBSPropioDefs_hpp
#define GBSPropioDefs_hpp

// GMAT se compila con __USE_SPICE__ (CSPICE). Este plugin NO usa SPICE ni
// accede a CelestialBody, así que basta con declarar la clase que aparece en
// CelestialBody.hpp para no necesitar las cabeceras de CSPICE. Las clases que
// sí usamos (GmatBase, Propagator, Integrator, PhysicalModel) no dependen de
// __USE_SPICE__ (comprobado en el fuente de GMAT R2026a).
class SpiceOrbitKernelReader;

#include "gmatdefs.hpp"

#ifdef _WIN32
   #ifdef _MSC_VER
      #define WIN32_LEAN_AND_MEAN
      #include <windows.h>
      #define _USE_MATH_DEFINES
   #endif

   #ifdef _DYNAMICLINK
      #ifdef GBSPROPIO_EXPORTS
         #define GBSPROPIO_API __declspec(dllexport)
      #else
         #define GBSPROPIO_API __declspec(dllimport)
      #endif
   #endif
#endif

#ifndef GBSPROPIO_API
   #define GBSPROPIO_API
#endif

#endif
