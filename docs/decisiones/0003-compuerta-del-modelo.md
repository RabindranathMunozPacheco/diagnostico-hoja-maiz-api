# ADR 0003. Compuerta del modelo en cada pull request

**Estado:** aceptada (2026-11-28)

## Contexto
En la simulación de la Actividad 8 (INC-04) una versión defectuosa llegó a producción porque se promovió con
`--sin-compuerta`, y la detectó la sonda minutos después. La compuerta existía, pero era opcional y local.

## Decisión
`scripts/compuerta_ci.py` corre en el CI sobre la versión del alias `champion` de `modelo/registro.json`, que es la que
quedaría en producción con ese commit. Cuatro revisiones:
1. Registro consistente (el champion existe y no está rechazado).
2. Integridad del artefacto: sha256 de `model.skops` igual al de su ficha.
3. Reproducibilidad: métricas en las 221 fotos de prueba iguales (±0.01) a las de la ficha.
4. SLO de calidad en el golden set, el mismo que vigila la sonda en producción: F1 macro >= 0.60 y enfermas reportadas
   como sanas <= 15 %.

El conjunto con lluvia se reporta pero no bloquea: cambiar de modelo por temporada es una decisión de una persona
(ver la Actividad 8, RB-05).

## Consecuencias
- La v3 pasa (F1 0.62 en el golden set, 3.3 % de enfermas como sanas) y reproduce exactamente su ficha (F1 0.6582) tanto
  en Windows como en Linux. La v2 defectuosa se rechaza (F1 0.45, 30 % de enfermas como sanas).
- Con la protección de rama, un pull request que cambie el champion a una versión mala no se puede integrar.
- La revisión de reproducibilidad encontró que la ficha de la v1 y la de la v3 usan el mismo nombre
  (`enferma_como_sana`) para dos métricas distintas: sin umbral en la v1 (11.4 %) y con umbral en la v3. La compuerta
  ahora compara siempre la métrica con el umbral, que es la que se sirve (v1: 7.95 %, igual a lo medido en la Fase II).
- La compuerta usa umbrales fijos; un modelo que gane en promedio pero pierda en una condición específica todavía
  depende de la revisión humana del pull request.
