# ADR 0002. Pruebas automatizadas de datos con pandera, sha256 y PSI

**Estado:** aceptada (2026-11-28)

## Contexto
Un error en los datos no rompe el código: el modelo se sigue entrenando y evaluando, solo que las métricas dejan de
significar algo. Los riesgos concretos de este proyecto son que cambie una foto en el origen, que se mezclen fotos
parecidas entre entrenamiento y prueba (fuga) o que cambie la distribución de las fotos sin que nadie lo note.
Además, la tabla de fotos vivía en la carpeta de la Actividad 5, fuera del repositorio.

## Opciones
- **pandera + pytest:** el esquema se escribe en Python junto a las demás pruebas; es ligero.
- Great Expectations: más completo, pero pesado de configurar para una tabla de 1,078 filas.
- DVC para versionar las fotos: necesita un almacenamiento remoto y las fotos no se pueden redistribuir (el dataset no
  declara licencia).

## Decisión
- `datos/maiz_parcela.csv` (solo metadatos: ruta, sha256, clase, sesión, grupo) entra al repositorio.
- Las fotos se bajan del origen en una revisión fija (`448bec6c`) y se comprueba el sha256 de cada una. La revisión fija
  más el sha256 cumplen el papel de versionado de datos sin redistribuir las fotos.
- `pruebas_datos/test_datos.py`: esquema (pandera), clases válidas y suficientes, particiones sin fuga por grupo,
  proporción de clases, golden set balanceado, integridad y formato de cada foto, y PSI contra la línea base de la v1.

## Consecuencias
- El CI ya no depende de carpetas de mi computadora.
- El PSI de los datos de entrenamiento contra su línea base sale 0.000, como debe ser; si alguien cambiara las fotos o el
  preprocesamiento, subiría.
- La descarga con `snapshot_download` y 1,078 patrones tardaba unos 10 minutos (compara cada patrón contra los 7,013
  archivos del dataset); se cambió a descargas en paralelo foto por foto: 1.3 s con caché, unos 50 s sin caché.
