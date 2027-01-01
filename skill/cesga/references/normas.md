# Normas de uso y cómo citar al CESGA

Resumen práctico, comprobado el 1 de enero de 2027. No sustituye a las [condiciones de uso del CESGA](https://www.cesga.es/comunidad/solicitud-de-servicios/politica-general-uso-computacion/), que son las que valen si hay diferencias. Ante un caso dudoso, pregunta al responsable de la cuenta o al CESGA. No des por autorizado un uso.

## Antes de usar los recursos

- **Finalidad.** Los recursos son solo para el propósito autorizado. Un proyecto personal o distinto del que motivó el alta puede no estar cubierto, aunque la cuenta funcione.
- **Datos personales.** No se admiten. Todo lo que se suba debe estar anonimizado. Quien necesite tratarlos tiene que solicitarlo antes al CESGA y formalizar un contrato.
- **Cuenta.** Es personal y no se comparte. El titular responde de todo lo que se haga con ella, también de lo que haga un agente de IA en su nombre.
- **Eficiencia.** Pide los núcleos, la memoria y el tiempo que el trabajo necesita. Las horas de núcleo incluyen los núcleos que otros no pueden usar por lo que has pedido.
- **Software.** Respeta las licencias de los programas que ofrece el centro.
- **Seguridad.** No te saltes las medidas del centro y avisa a soporte de cualquier fallo o incidente.

El CESGA puede interrumpir, suspender o retirar el servicio si se incumplen las normas.

## Al publicar

Las condiciones obligan a mencionar al CESGA en la producción científica obtenida con sus recursos. Incluye artículos, congresos, conferencias, libros y capítulos. Hacen falta dos cosas:

1. **El agradecimiento.** El CESGA publica un [texto en español, gallego e inglés](https://cesga-docs.gitlab.io/ft3-user-guide/publicity.html). Cópialo de esa página en el momento de publicar, porque puede cambiar. Se puede adaptar si conserva la información mínima: el acceso concedido por el CESGA y la financiación de FinisTerrae III con sus códigos. En la fecha de este resumen eran `ICT2021-006904`, `ICTS-2019-02-CESGA-3` y `CESG15-DE-3114`.
2. **Una descripción breve de los recursos usados.** Por ejemplo:

   > Las simulaciones se ejecutaron en FinisTerrae III (CESGA), en NÚMERO trabajos de NÚCLEOS núcleos y MEMORIA de memoria, con un total de HORAS horas de núcleo.

   Añade el número y el modelo de las GPU si se usaron.

Si las horas se concedieron a través de la Red Española de Supercomputación, consulta además el agradecimiento que pide la [RES](https://www.res.es/).

El CESGA también puede pedir una descripción breve del proyecto y la lista de publicaciones, y difundir esa información en su memoria anual.

### De dónde salen los datos

- `cesga trabajo ID` muestra núcleos, tiempo y memoria del último trabajo de esa carpeta. Anótalos al recoger los resultados.
- `cesga consumo` solo suma los últimos 30 días, mezcla todos los proyectos y no incluye los núcleos bloqueados por la memoria. Para un artículo, suma los trabajos del proyecto.
- El script `.sbatch` indica la memoria y las GPU solicitadas.

No inventes cifras ni las estimes sin decirlo. Si falta un dato, déjalo marcado para que lo complete el usuario.
