//------------------------------------------------------------------------------
// GBSPropio.hpp  ·  PEI 2 (MUSE, Ampliación de Matemáticas I)
//
// Integrador de GMAT cuyo paso lo calcula NUESTRO GBS escrito en Python
// (PEI_2/numerics/gbs.py, a través de PEI_2/numerics/gmat_puente.py).
//
// Uso en un script de GMAT:
//
//    Create Propagator Prop;
//    GMAT Prop.FM              = FM;
//    GMAT Prop.Type            = GBSPropio;
//    GMAT Prop.InitialStepSize = 60;
//    GMAT Prop.Accuracy        = 1e-12;     // tolerancia relativa (rtol)
//    GMAT Prop.AbsoluteTolerance = 1e-15;   // atol (km, km/s)
//    GMAT Prop.MaxDepth        = 8;         // filas de la tabla de extrapolación
//    GMAT Prop.PythonModule    = 'numerics.gmat_puente';
//
// La clase sigue la misma estructura que el BulirschStoer nativo de GMAT
// (plugins/ExtraPropagatorsPlugin/src/base/propagator/BulirschStoer.*).
//------------------------------------------------------------------------------
#ifndef GBSPropio_hpp
#define GBSPropio_hpp

#include "GBSPropioDefs.hpp"
#include "Integrator.hpp"

// Declaración adelantada para no exigir Python.h a quien incluya este header
struct _object;
typedef _object PyObject;

class GBSPROPIO_API GBSPropio : public Integrator
{
public:
   GBSPropio(const std::string &nomme = "");
   virtual ~GBSPropio();
   GBSPropio(const GBSPropio &gbs);
   GBSPropio& operator=(const GBSPropio &gbs);

   virtual GmatBase* Clone() const;

   virtual bool Initialize();
   virtual bool Step(Real dt);
   virtual bool Step();
   virtual bool RawStep();
   virtual Integer GetPropagatorOrder() const;

   // Acceso a parámetros desde el script
   virtual std::string         GetParameterText(const Integer id) const;
   virtual Integer             GetParameterID(const std::string &str) const;
   virtual Gmat::ParameterType GetParameterType(const Integer id) const;
   virtual std::string         GetParameterTypeString(const Integer id) const;

   virtual Real    GetRealParameter(const Integer id) const;
   virtual Real    GetRealParameter(const std::string &label) const;
   virtual Real    SetRealParameter(const Integer id, const Real value);
   virtual Real    SetRealParameter(const std::string &label, const Real value);
   virtual Integer GetIntegerParameter(const Integer id) const;
   virtual Integer GetIntegerParameter(const std::string &label) const;
   virtual Integer SetIntegerParameter(const Integer id, const Integer value);
   virtual Integer SetIntegerParameter(const std::string &label, const Integer value);
   virtual std::string GetStringParameter(const Integer id) const;
   virtual std::string GetStringParameter(const std::string &label) const;
   virtual bool    SetStringParameter(const Integer id, const std::string &value);
   virtual bool    SetStringParameter(const std::string &label, const std::string &value);

   // Llamada desde Python: derivadas del modelo de fuerzas de GMAT
   bool EvaluarDerivadas(Real *estado, Real dt);
   Integer GetDimension() const { return dimension; }
   const Real* GetDdt() const { return ddt; }

protected:
   enum
   {
      ABSOLUTE_TOLERANCE = IntegratorParamCount,
      MAX_DEPTH,
      PYTHON_MODULE,
      GBSPropioParamCount
   };
   static const std::string
      PARAMETER_TEXT[GBSPropioParamCount - IntegratorParamCount];
   static const Gmat::ParameterType
      PARAMETER_TYPE[GBSPropioParamCount - IntegratorParamCount];

   // Errores e información de la integración
   virtual Real EstimateError();
   virtual bool AdaptStep(Real maxerror);

private:
   Real        absoluteTolerance;
   Integer     maxDepth;
   std::string pythonModule;

   Real       *buffer;           // estado temporal para EvaluarDerivadas
   Real       *candidateState;   // resultado del último intento
   bool        lastAccepted;
   Real        lastFactor;

   // Estadísticas (se imprimen en el log de GMAT al destruir el objeto)
   long        nFeval;
   long        nAccepted;
   long        nRejected;

   PyObject   *pyFunc;           // numerics.gmat_puente.paso_gmat
   PyObject   *pyCallback;       // F(U, dt) -> GMAT

   bool CargarPython();
   void LiberarPython();
   bool LlamarPython(Real H);
};

#endif
