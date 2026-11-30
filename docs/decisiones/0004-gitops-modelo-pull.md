# ADR 0004. Despliegue continuo GitOps con un reconciliador propio (modelo pull)

**Estado:** aceptada (2026-11-28)

## Contexto
La producción simulada es el laboratorio Docker de la Actividad 8 (API, Prometheus, Grafana, Jaeger, Loki, MLflow).
Hasta ahora se desplegaba con `scripts/desplegar.py` a mano y la API montaba la carpeta `modelo/` del disco, así que
servía lo que hubiera en mi computadora, no lo que estaba en Git. El rollback automático de operaciones escribía en ese
archivo y Git quedaba desfasado de producción.

## Opciones
- **Push desde GitHub Actions:** el runner no alcanza mi laboratorio (no tiene IP pública) y habría que darle a GitHub
  credenciales de producción.
- **Argo CD sobre Kubernetes local:** es la herramienta estándar, pero obliga a montar Kubernetes solo para esto.
- **Reconciliador propio (pull):** un proceso en el laboratorio que lee Git y aplica el cambio.

## Decisión
`despliegue/reconciliador.py`: cada 30 s lee el commit de `main` con `git ls-remote`, compara con la etiqueta
`org.opencontainers.image.revision` del contenedor, baja la imagen `sha-<commit>` de GHCR, la levanta con
`docker compose` y la verifica (salud, versión del modelo igual al champion del registro de ese commit y un diagnóstico de
prueba). Si la verificación falla, regresa a la imagen anterior. Cumple los cuatro principios de GitOps: estado
declarativo en Git, versionado, aplicado automáticamente por pull y reconciliado de forma continua.

## Consecuencias
- Producción = el último commit de `main` que pasó todo el pipeline. Si el CI falla no hay imagen y producción se queda
  donde estaba.
- Si alguien cambia el contenedor a mano, el siguiente ciclo lo regresa (probado: 10 s).
- Es un script mío, no una herramienta mantenida por una comunidad; en un equipo real lo cambiaría por Argo CD o Flux.
