//------------------------------------------------------------------------------
// GBSPropioFactory.cpp  ·  PEI 2
//------------------------------------------------------------------------------
#include "gmatdefs.hpp"
#include "GBSPropioFactory.hpp"
#include "GBSPropio.hpp"

GmatBase* GBSPropioFactory::CreateObject(const std::string &ofType,
                                         const std::string &withName)
{
   return CreatePropagator(ofType, withName);
}

Propagator* GBSPropioFactory::CreatePropagator(const std::string &ofType,
                                               const std::string &withName)
{
   if (ofType == "GBSPropio")
      return new GBSPropio(withName);
   return NULL;
}

GBSPropioFactory::GBSPropioFactory() :
   Factory(Gmat::PROPAGATOR)
{
   if (creatables.empty())
      creatables.push_back("GBSPropio");
}

GBSPropioFactory::GBSPropioFactory(StringArray createList) :
   Factory(createList, Gmat::PROPAGATOR)
{
}

GBSPropioFactory::GBSPropioFactory(const GBSPropioFactory &fact) :
   Factory(fact)
{
   if (creatables.empty())
      creatables.push_back("GBSPropio");
}

GBSPropioFactory& GBSPropioFactory::operator=(const GBSPropioFactory &fact)
{
   Factory::operator=(fact);
   return *this;
}

GBSPropioFactory::~GBSPropioFactory()
{
}
