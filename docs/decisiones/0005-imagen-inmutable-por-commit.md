# ADR 0005. Una imagen inmutable por commit, con el modelo adentro

**Estado:** aceptada (2026-11-28)

## Contexto
Para saber qué corre en producción hay que poder ligarlo a un commit. Con la carpeta `modelo/` montada, el mismo
contenedor podía servir modelos distintos según el disco.

## Decisión
- El job `imagen` construye y publica en GHCR una imagen por cada commit de `main`, con etiquetas `sha-<commit>`, `main`
  y la versión semántica cuando hay un tag `v*`. La imagen lleva el modelo, su registro y el extractor.
- En el laboratorio, `despliegue/docker-compose.gitops.yml` quita el montaje de `modelo/` (`!reset`).
- Solo el job `imagen` tiene permiso de escritura (`packages: write`); el resto del workflow es de solo lectura.

## Consecuencias
- Código, modelo y configuración quedan versionados juntos: el commit de la imagen dice exactamente qué se sirve.
- Cambiar de modelo implica reconstruir la imagen (unos 3 minutos) en lugar de recargar en caliente.
- La imagen pesa unos 2 GB (torch); la variante ONNX de la Actividad 9 (854 MB) queda como siguiente paso.
- Visibilidad: GitHub publicó el paquete como público porque el repositorio lo es. La imagen incluye los pesos del
  extractor, cuyo modelo en Hugging Face declara licencia "other" sin términos (hallazgo de la auditoría de la
  Actividad 9). Pendiente decidir si se deja privada y el laboratorio entra con un token de solo lectura.
