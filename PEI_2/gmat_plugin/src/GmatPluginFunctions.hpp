//------------------------------------------------------------------------------
// GmatPluginFunctions.hpp  ·  PEI 2
// Funciones C que GMAT busca al cargar un plugin (línea PLUGIN del startup file).
//------------------------------------------------------------------------------
#ifndef GBSPROPIO_GMATPLUGINFUNCTIONS_H_
#define GBSPROPIO_GMATPLUGINFUNCTIONS_H_

#include "GBSPropioDefs.hpp"
#include "Factory.hpp"

class MessageReceiver;

extern "C"
{
   Integer GBSPROPIO_API GetFactoryCount();
   Factory GBSPROPIO_API *GetFactoryPointer(Integer index);
   void    GBSPROPIO_API SetMessageReceiver(MessageReceiver* mr);
};

#endif
