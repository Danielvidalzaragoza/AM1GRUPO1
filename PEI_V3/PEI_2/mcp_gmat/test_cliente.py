"""
test_cliente.py -- prueba el servidor MCP sin Claude, igual que lo haría Claude:
lo arranca como proceso hijo (transporte stdio) y llama a sus herramientas.

Uso (PowerShell, desde la carpeta PEI_2):
    $env:GMAT_ROOT = "C:\\GMAT\\R2026a"     # o donde esté tu GMAT
    py mcp_gmat\\test_cliente.py

Ejecuta mision_informe.script con GBSPropio y resume el informe. No modifica
nada de GMAT: el archivo de arranque con el plugin es temporal.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

AQUI = Path(__file__).resolve().parent


def mostrar(titulo, res):
    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    err = getattr(res, "is_error", getattr(res, "isError", None))
    datos = sc if sc else [c.text for c in res.content if hasattr(c, "text")]
    print(f"\n=== {titulo} (error={err}) ===")
    print(json.dumps(datos, indent=1, ensure_ascii=False, default=str)[:2500])


async def main():
    params = StdioServerParameters(command=sys.executable, args=[str(AQUI / "gmat_mcp.py")],
                                   env=dict(os.environ))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print("Herramientas:", [t.name for t in (await s.list_tools()).tools])
            mostrar("gmat_status", await s.call_tool("gmat_status", {}))
            mostrar("run_script_file mision_informe",
                    await s.call_tool("run_script_file", {"path": "pei2/mcp_gmat/mision_informe.script"}))
            mostrar("report_stats", await s.call_tool("report_stats", {"path": "output/mision_informe.txt"}))
            mostrar("read_file fuera de las carpetas permitidas (debe fallar)",
                    await s.call_tool("read_file", {"path": "C:/Windows/win.ini" if os.name == "nt" else "/etc/hosts"}))

asyncio.run(main())
