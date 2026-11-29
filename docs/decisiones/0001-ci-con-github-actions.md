# ADR 0001. Integración continua con GitHub Actions

**Estado:** aceptada (2026-11-28)

## Contexto
Hasta la Actividad 9 todo se corría a mano: las pruebas, la evaluación, el despliegue. Nada impedía subir a `main` un
cambio que rompiera la API o el modelo, y nada garantizaba que el repositorio funcionara fuera de mi computadora.

## Opciones
- **GitHub Actions:** viene con el repositorio (ya está en GitHub y es público, así que los minutos son gratis), los
  resultados se ven en cada commit y pull request, y se puede exigir que pasen antes de integrar.
- GitLab CI o Jenkins: habría que mover el repositorio o mantener un servidor.
- Seguir con scripts manuales: es lo que ya fallaba.

## Decisión
GitHub Actions, con un solo workflow (`.github/workflows/ci.yml`) y cuatro jobs: pruebas de código, pruebas de datos,
compuerta del modelo e imagen. Cada job corre en una máquina Ubuntu limpia.

## Consecuencias
- La primera ejecución completa detectó una dependencia que faltaba (`pyarrow`), que en mi computadora estaba instalada
  por otras actividades. Es justo el tipo de error que solo aparece en una máquina limpia.
- Los logs detallados de cada paso solo los ve quien tiene sesión en GitHub; el resultado y los resúmenes son públicos.
- Los jobs repiten la instalación de dependencias (unos 50 s cada uno); se compensa con la caché de pip y de Hugging Face.
