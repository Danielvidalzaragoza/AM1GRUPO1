//------------------------------------------------------------------------------
// GBSPropioFactory.hpp  ·  PEI 2
// Fábrica que registra el tipo "GBSPropio" en GMAT (mismo patrón que
// ExtraPropagatorFactory del plugin oficial de BulirschStoer).
//------------------------------------------------------------------------------
#ifndef GBSPropioFactory_hpp
#define GBSPropioFactory_hpp

#include "GBSPropioDefs.hpp"
#include "Factory.hpp"

class GBSPROPIO_API GBSPropioFactory : public Factory
{
public:
   virtual GmatBase*   CreateObject(const std::string &ofType,
                                    const std::string &withName);
   virtual Propagator* CreatePropagator(const std::string &ofType,
                                        const std::string &withName);
   GBSPropioFactory();
   GBSPropioFactory(StringArray createList);
   GBSPropioFactory(const GBSPropioFactory &fact);
   GBSPropioFactory& operator=(const GBSPropioFactory &fact);
   virtual ~GBSPropioFactory();
};

#endif
