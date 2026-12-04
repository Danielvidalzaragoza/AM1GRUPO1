//------------------------------------------------------------------------------
// GBSPropio.cpp  ·  PEI 2 (MUSE, Ampliación de Matemáticas I)
//
// Integrador de GMAT que delega cada macro-paso en nuestro GBS en Python.
// El C++ solo hace de "adaptador": GMAT <-> Python. Ver GBSPropio.hpp.
//
// Flujo de un paso (Step):
//   1. GMAT pide avanzar con el paso stepSize desde inState.
//   2. Se llama a numerics.gmat_puente.paso_gmat(U, H, F, rtol, atol, kmax).
//      F es una función Python creada aquí que llama a
//      physicalModel->GetDerivatives(estado, dt): el MISMO modelo de fuerzas
//      que usan los integradores nativos de GMAT.
//   3. Python devuelve (U_nuevo, aceptado, factor, n_feval, k).
//   4. Si se acepta: se copia a outState y se avanza el reloj de GMAT.
//      Si se rechaza: se reduce el paso con el factor y se repite.
//------------------------------------------------------------------------------

// Python.h debe incluirse antes que las cabeceras estándar
#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include "GBSPropio.hpp"
#include "PropagatorException.hpp"
#include "MessageInterface.hpp"
#include "FileManager.hpp"
#include "BaseException.hpp"

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <sstream>
#include <vector>

//------------------------------------------------------------------------------
// Parámetros nuevos que se pueden escribir en el script
//------------------------------------------------------------------------------
const std::string
GBSPropio::PARAMETER_TEXT[GBSPropioParamCount - IntegratorParamCount] =
{
   "AbsoluteTolerance",
   "MaxDepth",
   "PythonModule",
};

const Gmat::ParameterType
GBSPropio::PARAMETER_TYPE[GBSPropioParamCount - IntegratorParamCount] =
{
   Gmat::REAL_TYPE,
   Gmat::INTEGER_TYPE,
   Gmat::STRING_TYPE,
};

//------------------------------------------------------------------------------
// Utilidades Python
//------------------------------------------------------------------------------
namespace
{
   // Mensaje de la excepción Python pendiente (y la limpia)
   std::string ErrorPython()
   {
      PyObject *tipo = NULL, *valor = NULL, *traza = NULL;
      PyErr_Fetch(&tipo, &valor, &traza);
      PyErr_NormalizeException(&tipo, &valor, &traza);
      std::string msg = "error desconocido de Python";
      if (valor)
      {
         PyObject *s = PyObject_Str(valor);
         if (s)
         {
            const char *c = PyUnicode_AsUTF8(s);
            if (c) msg = c;
            Py_DECREF(s);
         }
      }
      if (tipo)
      {
         PyObject *n = PyObject_GetAttrString(tipo, "__name__");
         if (n)
         {
            const char *c = PyUnicode_AsUTF8(n);
            if (c) msg = std::string(c) + ": " + msg;
            Py_DECREF(n);
         }
      }
      PyErr_Clear();
      Py_XDECREF(tipo);
      Py_XDECREF(valor);
      Py_XDECREF(traza);
      return msg;
   }

   // F(U, dt) visible desde Python. self = cápsula con el puntero al integrador.
   PyObject* DerivadasGMAT(PyObject *self, PyObject *args)
   {
      GBSPropio *integ = (GBSPropio*) PyCapsule_GetPointer(self, "GBSPropio");
      if (!integ)
         return NULL;

      PyObject *seq = NULL;
      double dt = 0.0;
      if (!PyArg_ParseTuple(args, "Od", &seq, &dt))
         return NULL;

      PyObject *fast = PySequence_Fast(seq, "F: el estado debe ser una lista");
      if (!fast)
         return NULL;

      Integer n = integ->GetDimension();
      if (PySequence_Fast_GET_SIZE(fast) != n)
      {
         Py_DECREF(fast);
         PyErr_SetString(PyExc_ValueError, "F: dimensión del estado incorrecta");
         return NULL;
      }

      std::vector<Real> estado(n);
      PyObject **items = PySequence_Fast_ITEMS(fast);
      for (Integer i = 0; i < n; ++i)
         estado[i] = PyFloat_AsDouble(items[i]);
      Py_DECREF(fast);
      if (PyErr_Occurred())
         return NULL;

      // Una excepción C++ no puede atravesar el intérprete de Python
      try
      {
         if (!integ->EvaluarDerivadas(estado.data(), dt))
         {
            PyErr_SetString(PyExc_RuntimeError, "GMAT: GetDerivatives falló");
            return NULL;
         }
      }
      catch (BaseException &e)
      {
         PyErr_SetString(PyExc_RuntimeError, e.GetFullMessage().c_str());
         return NULL;
      }

      const Real *d = integ->GetDdt();
      PyObject *lista = PyList_New(n);
      for (Integer i = 0; i < n; ++i)
         PyList_SET_ITEM(lista, i, PyFloat_FromDouble(d[i]));
      return lista;
   }

   PyMethodDef defDerivadas = {"derivadas_gmat", (PyCFunction) DerivadasGMAT,
                               METH_VARARGS,
                               "F(U, dt): derivadas del modelo de fuerzas de GMAT"};
}

//------------------------------------------------------------------------------
// Constructores / destructor
//------------------------------------------------------------------------------
GBSPropio::GBSPropio(const std::string &nomme) :
   Integrator        ("GBSPropio", nomme),
   absoluteTolerance (1.0e-15),
   maxDepth          (8),
   pythonModule      ("numerics.gmat_puente"),
   buffer            (NULL),
   candidateState    (NULL),
   lastAccepted      (false),
   lastFactor        (1.0),
   nFeval            (0),
   nAccepted         (0),
   nRejected         (0),
   pyFunc            (NULL),
   pyCallback        (NULL)
{
   parameterCount = GBSPropioParamCount;
   isInitialized = false;
}

GBSPropio::~GBSPropio()
{
   if (nAccepted + nRejected > 0)
      MessageInterface::ShowMessage(
         "GBSPropio[%s]: pasos aceptados = %ld, rechazados = %ld, "
         "evaluaciones de F = %ld\n", instanceName.c_str(),
         nAccepted, nRejected, nFeval);
   delete [] buffer;
   delete [] candidateState;
   LiberarPython();
}

GBSPropio::GBSPropio(const GBSPropio &gbs) :
   Integrator        (gbs),
   absoluteTolerance (gbs.absoluteTolerance),
   maxDepth          (gbs.maxDepth),
   pythonModule      (gbs.pythonModule),
   buffer            (NULL),
   candidateState    (NULL),
   lastAccepted      (false),
   lastFactor        (1.0),
   nFeval            (0),
   nAccepted         (0),
   nRejected         (0),
   pyFunc            (NULL),
   pyCallback        (NULL)
{
   parameterCount = GBSPropioParamCount;
   isInitialized = false;
}

GBSPropio& GBSPropio::operator=(const GBSPropio &gbs)
{
   if (&gbs == this)
      return *this;
   Integrator::operator=(gbs);
   absoluteTolerance = gbs.absoluteTolerance;
   maxDepth          = gbs.maxDepth;
   pythonModule      = gbs.pythonModule;
   delete [] buffer;          buffer = NULL;
   delete [] candidateState;  candidateState = NULL;
   LiberarPython();
   isInitialized = false;
   return *this;
}

GmatBase* GBSPropio::Clone() const
{
   return new GBSPropio(*this);
}

//------------------------------------------------------------------------------
// Python
//------------------------------------------------------------------------------
bool GBSPropio::CargarPython()
{
   if (pyFunc && pyCallback)
      return true;

   if (!Py_IsInitialized())
      Py_Initialize();

   PyGILState_STATE gil = PyGILState_Ensure();
   std::string error;

   // Rutas: líneas PYTHON_MODULE_PATH del startup file + variable GBS_PEI2_PATH
   PyObject *sysPath = PySys_GetObject("path");          // referencia prestada
   StringArray rutas = FileManager::Instance()->GetAllPythonModulePaths();
   const char *env = std::getenv("GBS_PEI2_PATH");
   if (env)
      rutas.push_back(env);
   for (UnsignedInt i = 0; i < rutas.size(); ++i)
   {
      PyObject *p = PyUnicode_FromString(rutas[i].c_str());
      if (p && sysPath && !PySequence_Contains(sysPath, p))
         PyList_Insert(sysPath, 0, p);
      Py_XDECREF(p);
   }

   PyObject *modulo = PyImport_ImportModule(pythonModule.c_str());
   if (!modulo)
      error = "no se puede importar '" + pythonModule + "': " + ErrorPython();
   else
   {
      pyFunc = PyObject_GetAttrString(modulo, "paso_gmat");
      Py_DECREF(modulo);
      if (!pyFunc)
         error = "'" + pythonModule + "' no tiene paso_gmat: " + ErrorPython();
   }

   if (error.empty())
   {
      PyObject *capsula = PyCapsule_New((void*) this, "GBSPropio", NULL);
      pyCallback = PyCFunction_New(&defDerivadas, capsula);
      Py_XDECREF(capsula);       // la función guarda su propia referencia
      if (!pyCallback)
         error = "no se pudo crear F: " + ErrorPython();
   }

   PyGILState_Release(gil);

   if (!error.empty())
      throw PropagatorException("GBSPropio: " + error +
         "\nComprueba PYTHON_MODULE_PATH en el startup file (carpeta PEI_2) "
         "o la variable de entorno GBS_PEI2_PATH.\n");
   return true;
}

void GBSPropio::LiberarPython()
{
   if ((pyFunc || pyCallback) && Py_IsInitialized())
   {
      PyGILState_STATE gil = PyGILState_Ensure();
      Py_XDECREF(pyFunc);
      Py_XDECREF(pyCallback);
      PyGILState_Release(gil);
   }
   pyFunc = NULL;
   pyCallback = NULL;
}

bool GBSPropio::EvaluarDerivadas(Real *estado, Real dt)
{
   ++nFeval;
   std::memcpy(buffer, estado, dimension * sizeof(Real));
   return physicalModel->GetDerivatives(buffer, dt);
}

// Un intento de macro-paso H. Deja el resultado en candidateState,
// lastAccepted y lastFactor.
bool GBSPropio::LlamarPython(Real H)
{
   PyGILState_STATE gil = PyGILState_Ensure();
   std::string error;

   PyObject *U = PyList_New(dimension);
   for (Integer i = 0; i < dimension; ++i)
      PyList_SET_ITEM(U, i, PyFloat_FromDouble(inState[i]));

   Real atol = (absoluteTolerance > 0.0 ? absoluteTolerance : tolerance);
   PyObject *res = PyObject_CallFunction(pyFunc, "OdOddi", U, (double) H,
                     pyCallback, (double) tolerance, (double) atol, (int) maxDepth);
   Py_DECREF(U);

   if (!res)
      error = ErrorPython();
   else
   {
      PyObject *Unew = NULL, *acept = NULL;
      double factor = 1.0;
      int nf = 0, k = 0;
      if (!PyArg_ParseTuple(res, "OOdii", &Unew, &acept, &factor, &nf, &k))
         error = "paso_gmat debe devolver (U, aceptado, factor, n_feval, k): "
                 + ErrorPython();
      else
      {
         PyObject *fast = PySequence_Fast(Unew, "U debe ser una lista");
         if (!fast || PySequence_Fast_GET_SIZE(fast) != dimension)
            error = "paso_gmat devolvió un estado de dimensión incorrecta";
         else
         {
            PyObject **it = PySequence_Fast_ITEMS(fast);
            for (Integer i = 0; i < dimension; ++i)
               candidateState[i] = PyFloat_AsDouble(it[i]);
            lastAccepted = (PyObject_IsTrue(acept) == 1);
            lastFactor = factor;
         }
         Py_XDECREF(fast);
      }
      Py_DECREF(res);
   }
   PyGILState_Release(gil);

   if (!error.empty())
      throw PropagatorException("GBSPropio: error en Python: " + error + "\n");
   return true;
}

//------------------------------------------------------------------------------
// Integrator
//------------------------------------------------------------------------------
bool GBSPropio::Initialize()
{
   Real signo = (stepSizeBuffer >= 0.0 ? 1.0 : -1.0);
   if (std::fabs(stepSizeBuffer) < minimumStep)
      stepSizeBuffer = minimumStep * signo;
   if (std::fabs(stepSizeBuffer) > maximumStep)
      stepSizeBuffer = maximumStep * signo;

   Propagator::Initialize();
   isInitialized = false;

   if (physicalModel)
   {
      dimension = physicalModel->GetDimension();
      delete [] buffer;
      delete [] candidateState;
      buffer = new Real[dimension];
      candidateState = new Real[dimension];
      ddt = physicalModel->GetDerivativeArray();

      CargarPython();

      accuracyWarningTriggered = false;
      isInitialized = true;
   }
   return isInitialized;
}

bool GBSPropio::Step()
{
   if (!isInitialized)
      return false;

   Real signo = (stepSize >= 0.0 ? 1.0 : -1.0);
   if ((std::fabs(stepSize) < minimumStep) && !finalStep)
      stepSize = signo * minimumStep;
   if (std::fabs(stepSize) > maximumStep)
      stepSize = signo * maximumStep;

   stepAttempts = 0;
   while (true)
   {
      if (stepSize == 0.0)
         return false;

      LlamarPython(stepSize);

      bool enMinimo = (std::fabs(stepSize) <= minimumStep);
      if (!lastAccepted && enMinimo)
      {
         if (stopIfAccuracyViolated)
            throw PropagatorException("GBSPropio: no se alcanza la tolerancia "
                  "con el paso mínimo (MinStep).\n");
         if (!accuracyWarningTriggered)
         {
            accuracyWarningTriggered = true;
            MessageInterface::ShowMessage("**** Warning **** GBSPropio: se "
                  "acepta un paso sin cumplir la tolerancia (MinStep).\n");
         }
         lastAccepted = true;
      }

      if (lastAccepted)
      {
         std::memcpy(outState, candidateState, dimension * sizeof(Real));
         stepTaken = stepSize;
         physicalModel->IncrementTime(stepTaken);
         ++nAccepted;

         Real H = stepSize * lastFactor;
         if (std::fabs(H) > maximumStep) H = signo * maximumStep;
         if (std::fabs(H) < minimumStep) H = signo * minimumStep;
         stepSize = H;
         stepAttempts = 0;
         return true;
      }

      // Paso rechazado
      ++nRejected;
      ++stepAttempts;
      if (stepAttempts >= maxStepAttempts)
      {
         MessageInterface::ShowMessage("GBSPropio: demasiados intentos (%d) "
               "para un mismo paso.\n", stepAttempts);
         return false;
      }
      stepSize *= lastFactor;
      if (std::fabs(stepSize) < minimumStep)
         stepSize = signo * minimumStep;
   }
}

// Avanzar exactamente dt (lo usa GMAT para llegar a la condición de parada)
bool GBSPropio::Step(Real dt)
{
   if (!isInitialized)
      return false;

   Real resto = dt;
   Integer intentos = 0;
   while (std::fabs(resto) > smallestTime)
   {
      if (++intentos > 100000)
         return false;
      stepSize = resto;
      if (!Step())
         return false;
      resto -= stepTaken;
   }
   return true;
}

bool GBSPropio::RawStep()
{
   return Step();
}

Integer GBSPropio::GetPropagatorOrder() const
{
   return 2 * maxDepth;
}

// No se usan: el error y la adaptación del paso los hace el GBS en Python
Real GBSPropio::EstimateError()
{
   return 0.0;
}

bool GBSPropio::AdaptStep(Real)
{
   return true;
}

//------------------------------------------------------------------------------
// Parámetros
//------------------------------------------------------------------------------
std::string GBSPropio::GetParameterText(const Integer id) const
{
   if (id >= IntegratorParamCount && id < GBSPropioParamCount)
      return PARAMETER_TEXT[id - IntegratorParamCount];
   return Integrator::GetParameterText(id);
}

Integer GBSPropio::GetParameterID(const std::string &str) const
{
   for (Integer i = IntegratorParamCount; i < GBSPropioParamCount; ++i)
      if (str == PARAMETER_TEXT[i - IntegratorParamCount])
         return i;
   return Integrator::GetParameterID(str);
}

Gmat::ParameterType GBSPropio::GetParameterType(const Integer id) const
{
   if (id >= IntegratorParamCount && id < GBSPropioParamCount)
      return PARAMETER_TYPE[id - IntegratorParamCount];
   return Integrator::GetParameterType(id);
}

std::string GBSPropio::GetParameterTypeString(const Integer id) const
{
   // Sin usar datos estáticos de GmatBase (más robusto al enlazar en Windows)
   switch (id)
   {
      case ABSOLUTE_TOLERANCE: return "Real";
      case MAX_DEPTH:          return "Integer";
      case PYTHON_MODULE:      return "String";
      default:                 return Integrator::GetParameterTypeString(id);
   }
}

Real GBSPropio::GetRealParameter(const Integer id) const
{
   if (id == ABSOLUTE_TOLERANCE)
      return absoluteTolerance;
   return Integrator::GetRealParameter(id);
}

Real GBSPropio::GetRealParameter(const std::string &label) const
{
   return GetRealParameter(GetParameterID(label));
}

Real GBSPropio::SetRealParameter(const Integer id, const Real value)
{
   if (id == ABSOLUTE_TOLERANCE)
   {
      if (value < 0.0)
         throw PropagatorException("GBSPropio: AbsoluteTolerance debe ser >= 0\n");
      absoluteTolerance = value;
      return absoluteTolerance;
   }
   return Integrator::SetRealParameter(id, value);
}

Real GBSPropio::SetRealParameter(const std::string &label, const Real value)
{
   return SetRealParameter(GetParameterID(label), value);
}

Integer GBSPropio::GetIntegerParameter(const Integer id) const
{
   if (id == MAX_DEPTH)
      return maxDepth;
   return Integrator::GetIntegerParameter(id);
}

Integer GBSPropio::GetIntegerParameter(const std::string &label) const
{
   return GetIntegerParameter(GetParameterID(label));
}

Integer GBSPropio::SetIntegerParameter(const Integer id, const Integer value)
{
   if (id == MAX_DEPTH)
   {
      if (value < 2 || value > 20)
         throw PropagatorException("GBSPropio: MaxDepth debe estar entre 2 y 20\n");
      maxDepth = value;
      return maxDepth;
   }
   return Integrator::SetIntegerParameter(id, value);
}

Integer GBSPropio::SetIntegerParameter(const std::string &label, const Integer value)
{
   return SetIntegerParameter(GetParameterID(label), value);
}

std::string GBSPropio::GetStringParameter(const Integer id) const
{
   if (id == PYTHON_MODULE)
      return pythonModule;
   return Integrator::GetStringParameter(id);
}

std::string GBSPropio::GetStringParameter(const std::string &label) const
{
   return GetStringParameter(GetParameterID(label));
}

bool GBSPropio::SetStringParameter(const Integer id, const std::string &value)
{
   if (id == PYTHON_MODULE)
   {
      pythonModule = value;
      LiberarPython();
      return true;
   }
   return Integrator::SetStringParameter(id, value);
}

bool GBSPropio::SetStringParameter(const std::string &label, const std::string &value)
{
   return SetStringParameter(GetParameterID(label), value);
}
