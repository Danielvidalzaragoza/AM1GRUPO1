//------------------------------------------------------------------------------
// GmatPluginFunctions.cpp  ·  PEI 2
//------------------------------------------------------------------------------
#include "GmatPluginFunctions.hpp"
#include "MessageInterface.hpp"
#include "GBSPropioFactory.hpp"

extern "C"
{
   Integer GetFactoryCount()
   {
      return 1;
   }

   Factory* GetFactoryPointer(Integer index)
   {
      if (index == 0)
         return new GBSPropioFactory;
      return NULL;
   }

   void SetMessageReceiver(MessageReceiver* mr)
   {
      MessageInterface::SetMessageReceiver(mr);
   }
};
