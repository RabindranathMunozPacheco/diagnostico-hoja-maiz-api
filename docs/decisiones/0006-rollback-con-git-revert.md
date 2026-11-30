# ADR 0006. Rollback con git revert (y rollback local si la verificación falla)

**Estado:** aceptada (2026-11-28)

## Contexto
En la Actividad 8 el servicio de operaciones hacía el rollback moviendo el alias en el archivo del disco. Con GitOps eso
deja a producción distinta de Git, y el reconciliador lo volvería a cambiar en el siguiente ciclo.

## Decisión
- Rollback normal: revertir el commit o el pull request en Git (en GitHub, botón *Revert* del pull request). El CI vuelve
  a probar y el reconciliador despliega el estado anterior. La bitácora de quién cambió qué es el historial de Git.
- Rollback de emergencia: si la imagen nueva no pasa la verificación después de desplegarse, el reconciliador regresa a la
  anterior al momento y no vuelve a intentar ese commit.

## Consecuencias
- El rollback por Git tarda lo que tarda el pipeline (unos 5 minutos) en lugar de segundos. Para un servicio de
  diagnóstico agrícola es aceptable; para uno crítico convendría dejar fija en Git la etiqueta de la imagen anterior y
  evitar la reconstrucción.
- Recordatorio de la Actividad 8: un rollback arregla un release malo, no un data drift; el drift pide reentrenar.
