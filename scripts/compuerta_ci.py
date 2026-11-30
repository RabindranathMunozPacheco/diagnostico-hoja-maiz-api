"""Compuerta del modelo en el CI: decide si la versión que quedaría en producción con este commit se puede desplegar.

La versión que se revisa es la del alias "champion" de modelo/registro.json. En GitOps ese archivo es el estado
deseado: cambiar de modelo (o hacer un rollback) es cambiar ese alias en un pull request, y esta compuerta corre en
cada pull request antes de que se pueda integrar.

Revisiones:
    1. Registro consistente: el champion existe, tiene carpeta y ficha, y no está marcado como rechazado.
    2. Integridad del artefacto: el sha256 de model.skops coincide con el de su ficha (lo que se prueba es lo que se
       despliega).
    3. Reproducibilidad: las métricas en las 221 fotos de prueba salen iguales (±0.01) a las que registra la ficha.
    4. SLO de calidad en el golden set, el mismo que vigila la sonda en producción: F1 macro >= 0.60 y enfermas
       reportadas como sanas <= 15 %.
El conjunto adverso (golden set con lluvia) y la prueba con lluvia se reportan como información, sin bloquear: la
decisión de cambiar de modelo por temporada la toma una persona (scripts/desplegar.py --aprobado-por).

Deja resultados/compuerta.json y, en GitHub Actions, una tabla en el resumen de la ejecución. Sale con código 1 si
alguna revisión falla, y eso pone el pull request en rojo.

Uso:
    python scripts/descargar_datos.py && python scripts/compuerta_ci.py
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import skops.io as sio

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datos  # noqa: E402
import evaluacion  # noqa: E402

SLO = {"f1_macro": 0.60, "enferma_como_sana": 0.15}
TOLERANCIA = 0.01
SALIDA = datos.RAIZ / "resultados" / "compuerta.json"


def revisar():
    registro = json.loads((datos.RAIZ / "modelo" / "registro.json").read_text(encoding="utf-8"))
    version = registro["alias"].get("champion")
    revisiones = []

    def anotar(nombre, ok, detalle):
        revisiones.append({"revision": nombre, "ok": bool(ok), "detalle": detalle})
        return ok

    info = registro["versiones"].get(str(version))
    carpeta = datos.RAIZ / "modelo" / info["carpeta"] if info else None
    ficha_ruta = carpeta / "ficha_modelo.json" if carpeta else None
    if not anotar("1. Registro consistente",
                  info and ficha_ruta.exists() and info.get("estado") != "rechazada",
                  f"champion = v{version}, estado '{info.get('estado') if info else 'no existe'}'"):
        if not (info and ficha_ruta.exists()):
            return version, revisiones, {}
    ficha = json.loads(ficha_ruta.read_text(encoding="utf-8"))

    archivo = carpeta / ficha["archivo"]
    sha = hashlib.sha256(archivo.read_bytes()).hexdigest()
    anotar("2. Integridad del artefacto", sha == ficha["sha256"], f"sha256 {sha[:12]}… (ficha {ficha['sha256'][:12]}…)")

    modelo = sio.load(archivo)                     # StandardScaler + LogisticRegression: sin tipos "no confiables"
    metricas = evaluacion.evaluar(modelo, ficha["umbral_enferma"]["valor"])

    registradas = dict(ficha.get("metricas_prueba", {}))
    # La ficha de la v1 (Actividad 8) guarda en "enferma_como_sana" la métrica SIN umbral y la del umbral en
    # "con_umbral_enferma_como_sana"; las fichas de reentrenar.py ya usan "enferma_como_sana" con umbral. Se compara
    # siempre la métrica con el umbral de la versión, que es la que se sirve. (Lo detectó esta misma revisión.)
    if "con_umbral_enferma_como_sana" in registradas:
        registradas["enferma_como_sana"] = registradas["con_umbral_enferma_como_sana"]
    difs = {k: round(abs(metricas["prueba"][k] - registradas[k]), 4)
            for k in ("f1_macro", "enferma_como_sana") if k in registradas}
    anotar("3. Reproducibilidad (221 fotos de prueba)",
           difs and max(difs.values()) <= TOLERANCIA,
           f"F1 {metricas['prueba']['f1_macro']:.4f} vs ficha {registradas.get('f1_macro', '—')}; "
           f"enfermas como sanas {metricas['prueba']['enferma_como_sana']:.4f} vs ficha "
           f"{registradas.get('enferma_como_sana', '—')}")

    g = metricas["golden"]
    anotar("4. SLO de calidad (golden set, 40 fotos)",
           g["f1_macro"] >= SLO["f1_macro"] and g["enferma_como_sana"] <= SLO["enferma_como_sana"],
           f"F1 {g['f1_macro']:.2f} (mínimo {SLO['f1_macro']:.2f}); enfermas como sanas "
           f"{g['enferma_como_sana']:.1%} (máximo {SLO['enferma_como_sana']:.0%})")
    return version, revisiones, metricas


def resumen_markdown(version, revisiones, metricas, aprobada):
    filas = ["## Compuerta del modelo", "",
             f"**Versión revisada:** v{version} (alias champion de `modelo/registro.json`) — "
             f"**{'APROBADA' if aprobada else 'RECHAZADA'}**", "",
             "| Revisión | Resultado | Detalle |", "|---|---|---|"]
    filas += [f"| {r['revision']} | {'✅' if r['ok'] else '❌'} | {r['detalle']} |" for r in revisiones]
    if metricas:
        filas += ["", "| Conjunto | n | F1 macro | Enfermas como sanas | Sanas como enfermas |", "|---|---|---|---|---|"]
        filas += [f"| {n} | {m['n']} | {m['f1_macro']:.3f} | {m['enferma_como_sana']:.1%} | {m['sana_como_enferma']:.1%} |"
                  for n, m in metricas.items()]
    return "\n".join(filas) + "\n"


def main():
    sys.stdout.reconfigure(encoding="utf-8")          # la consola de Windows no imprime los emojis
    version, revisiones, metricas = revisar()
    aprobada = all(r["ok"] for r in revisiones) and len(revisiones) == 4
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps({"version": version, "aprobada": aprobada, "slo": SLO, "revisiones": revisiones,
                                  "metricas": metricas}, ensure_ascii=False, indent=2), encoding="utf-8")
    texto = resumen_markdown(version, revisiones, metricas, aprobada)
    print(texto)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(texto)
    sys.exit(0 if aprobada else 1)


if __name__ == "__main__":
    main()
