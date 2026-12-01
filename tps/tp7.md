# Trabajo Práctico 7: Mini-scheduler round-robin

Hasta el TP6 el firmware hacía una sola cosa: el `for (;;)` de `main()` atendía la UART1. En este TP van a correr **dos tareas** en el mismo núcleo con un **scheduler round-robin** escrito por ustedes. Una es el procesador de comandos del TP6 y la otra una tarea **productora** que actualiza un recurso compartido que el procesador de comandos también lee. Que el scheduler sea cooperativo no alcanza para que compartirlo sea seguro: en el hito 2 van a ver la carrera y en el hito 3 la van a arreglar.

Estimación sugerida: entre 4 y 5 horas.


| Hito                               | Qué hacés                                                                                                                                                                        | Test                                                                                                                                             |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| **1 — Lista circular y scheduler** | Definir `struct task_t`, enlazar las tareas en una lista circular y escribir el scheduler round-robin.                                                                           | `make test_scheduler`                                                                                                                            |
| **2 — Dos tareas permanentes**     | Convertir el procesador de comandos del TP6 en una tarea, escribir el recurso compartido, la tarea productora y el comando `RES_READ`, y correr las dos tareas con el scheduler. | `make test_main` (el patrón del TP6, sin cambios), `idle_margin.txt`; con `res_race.txt` + `check_resource.py` **tiene que aparecer** la carrera |
| **3 — Arreglar la carrera**        | Proteger el recurso con un lock cooperativo, sin esperas activas.                                                                                                                | lo anterior, y ahora `res_race.txt` + `check_resource.py` pasa                                                                                   |


---



## 0. Paso 0: lo que tienen que traer del TP6

**Cómo traer el código del TP7.**  Desde su repositorio, con el TP6 ya commiteado:

```bash
git pull --no-rebase origin master
```

(`--no-rebase` hace que el pull sea un merge. Sin esa opción, Git se queja cuando su rama y `tp7` tienen commits distintos.) El TP7 solo agrega archivos (tests, `fw/tools/check_resource.py`, esta consigna) y la constante `OP_RES_READ` en `fw/app/cmd_protocol_defs.h`: no toca su `fw/app/main.c` ni su `fw/sources.mk`, así que el pull no debería marcar conflictos.

Desde la raíz del repositorio, antes de empezar:

```bash
make test_drivers         # TP5
make test_uart_serial     # TP5
make test_flow_control    # TP6, hito 1
make test_main            # TP6, hito 2: su procesador de comandos en fw/app/main.c
```

Los cuatro tienen que terminar en `[ OK ] ... PASS`. El TP7 reorganiza su `main.c` del TP6: si `test_main` no pasa ahora, no va a pasar después. `make test` corre además `test_scheduler`, que falla hasta que completen el hito 1 (es lo esperado).

---



## 1. Contexto: un scheduler cooperativo

La plataforma **no tiene interrupciones** (`datasheets/DATASHEET.md` §6: el PicoRV32 está con `ENABLE_IRQ` en 0 y no hay tabla de vectores). Sin interrupciones el scheduler no puede sacarle la CPU a una tarea: la tarea tiene que **devolverla**. Por eso, en este TP:

- Una **tarea** es una función `void tarea(void)` que hace **un paso corto** de trabajo y **vuelve**.
- "Corre permanentemente" quiere decir que nunca termina: el scheduler la vuelve a llamar en cada vuelta, para siempre. Lo que tiene que sobrevivir entre una corrida y la siguiente va en variables `static` (como el estado de la FSM del TP6).
- Una tarea con un `for (;;)` adentro, o que espera bloqueada a que llegue un byte (o a que se libere un recurso), **nunca vuelve**: la otra tarea no corre nunca más.

Las tareas se enlazan en una **lista enlazada circular**: cada `task_t` apunta con `next` a la siguiente, y la última a la primera. El scheduler corre la tarea actual y avanza a su `next`:

```
        +----------------------+   next   +------------------------+
   +--> | run = cmdproc_task   | -------> | run = producer_task    | --+
   |    +----------------------+          +------------------------+   |
   +------------------------------- next ------------------------------+
```

No hay `malloc` (no hay libc): los `task_t` son variables `static` de quien los crea; el scheduler solo los enlaza.

---



## 2. Hito 1 — `struct task_t`, lista circular y scheduler

Escriban `fw/app/scheduler.h` y `fw/app/scheduler.c`, y sumen `SRC += app/scheduler.c` a `fw/sources.mk`.

**Interfaz obligatoria** (la usa el test, `fw/tests/test_scheduler.c`):


| Qué                         | Requisito                                                                                                                                                                         |
| --------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `task_t`                    | `typedef struct task_t { ... } task_t;` con dos campos: `run`, puntero a la función de la tarea (`void (*)(void)`), y `next`, puntero a la siguiente `struct task_t` de la lista. |
| `void sched_add(task_t *t)` | Agrega `t` al final de la lista y la deja circular: con una tarea, `t->next == t`; con dos, `a.next == &b` y `b.next == &a`; en general la última apunta a la primera.            |
| `void sched_step(void)`     | Corre la tarea que toca y avanza a su `next`. Sin tareas no hace nada.                                                                                                            |
| `void sched_run(void)`      | `sched_step()` para siempre. No vuelve.                                                                                                                                           |


`make test_scheduler` **verifica**, con tres tareas de juguete que anotan una letra cada vez que corren: que sin tareas no corre nada, que una sola tarea se apunta a sí misma y corre en cada paso (`AA`), que dos se alternan (`ABAB`) y que con una tercera la lista sigue circular (`ABCABC`). Si algo no cumple imprime códigos `Tnn` por UART0 (`fw/build/test_scheduler.sim.log`). Mientras falte `scheduler.h` o `scheduler.c`, no compila.

---



## 3. Hito 2 — Dos tareas que corren permanentemente



### 3.1 Tarea 1: el procesador de comandos del TP6

Partan de su `fw/app/main.c` del TP6 y separen el procesador de comandos en un módulo propio (por ejemplo `app/task_cmdproc.c` y `.h`, listado en `sources.mk`) con dos funciones:

- `cmdproc_init()`: lo que su `main()` hacía antes del `for (;;)` (UART1, RTS, estado inicial de la FSM).
- `cmdproc_task()`: **una vuelta** de su `for (;;)`: control de flujo y **a lo sumo un byte** del FIFO RX. Tiene que volver siempre: nada de esperar bloqueados a que llegue un byte.

Ejecutar un comando y mandar la respuesta sí puede tardar (con RTS en bajo, como en el TP6): ese tramo corre adentro de `cmdproc_task()`. El timeout de trama incompleta sigue midiendo clocks con `clock.h`, como en el TP6 (pregunta 2 de §5).

### 3.2 El recurso compartido

Un recurso "de juguete" (por ejemplo `app/shared_res.c` y `.h`): un arreglo `static` de **8 palabras de 32 bits** con funciones para leer y escribir una palabra. Representa cualquier dato que una tarea actualiza en varios pasos y otra lee entero (una configuración, un buffer, una tabla de calibración). La regla del recurso es que **las 8 palabras valen siempre lo mismo**: un lector que encuentra dos valores distintos leyó a mitad de una actualización.

### 3.3 Tarea 2: la productora

Una tarea que actualiza el recurso con un número de secuencia que empieza en 1: escribe **una palabra por corrida** (la 0, la 1, ..., la 7) y, después de la octava, incrementa el número y vuelve a empezar por la palabra 0. Tiene que ser de a una palabra por corrida: es la forma de que la tarea vuelva rápido aunque su trabajo sea largo (pregunta 6 de §5).

- **No usen los LED**: son de los comandos, y `main.txt` verifica el valor exacto de cada `LED GET`.
- **No impriman**: `print_`* por UART0 espera a que termine la transmisión, y mientras tanto nadie lee la UART1.



### 3.4 El comando `RES_READ`

El procesador de comandos suma un comando, con el formato de trama del TP6:


| Opcode                                                          | Request payload | Response payload                                                           |
| --------------------------------------------------------------- | --------------- | -------------------------------------------------------------------------- |
| `0x06` (`OP_RES_READ`, ya está en `fw/app/cmd_protocol_defs.h`) | vacío           | `STATUS` + las 8 palabras del recurso, en orden y little-endian (33 bytes) |


Con payload no vacío responde `STATUS_ERROR_LENGTH`.

### 3.5 `main()`

`main()` crea los dos `task_t` (`static`), inicializa las dos tareas, las agrega con `sched_add()` y llama a `sched_run()`.

### 3.6 Cómo se prueba

Desde la raíz del repositorio:

```bash
make test_scheduler                                          # hito 1
make test_main                                               # el patrón del TP6, ahora con dos tareas
make test_main UART1_SCRIPT=fw/tests/idle_margin.txt         # trama incompleta: se descarta a tiempo
make test_main UART1_SCRIPT=fw/tests/res_race.txt VERBOSE=1  # 16 lecturas del recurso...
python3 fw/tools/check_resource.py fw/build/test_main.sim.log           # ...que tienen que ser consistentes
```

- `test_main` es el mismo test del TP6: el procesador de comandos tiene que seguir funcionando igual con otra tarea corriendo al lado (tramas largas pegadas, control de flujo, resincronización, timeout de trama incompleta).
- `idle_margin.txt` deja una trama a medias, espera 100.000 clocks de silencio y manda un `LED GET`, que tiene que responderse normalmente.
- `res_race.txt` manda 16 `RES_READ` separados por pausas distintas. `check_resource.py` toma del log las respuestas e imprime las 8 palabras de cada lectura: pasa si en todas las lecturas las 8 valen lo mismo y si el valor avanza (la productora corre).

**En este hito** `check_resource.py` **tiene que fallar** con `lecturas inconsistentes`: es la carrera. Guarden la salida para la pregunta 5 de §5.

Las herramientas de debug son las del TP6 (`tps/tp6.md` §4): el log en `fw/build/<test>.sim.log`, `VERBOSE=1`, patrones propios con `fw/tools/cmdframe.py` y `make wave`.

---



## 4. Hito 3 — Arreglar la carrera

Agreguen al recurso un **lock con dueño**: `res_try_lock(quien)` lo toma si está libre (o si ya es de `quien`) y devuelve si lo consiguió, sin esperar; `res_unlock(quien)` lo libera si es de `quien`.

- **La productora** toma el lock antes de escribir la palabra 0 y lo suelta después de la palabra 7: lo tiene **durante varias corridas**. Si no lo consigue, vuelve sin escribir y prueba en la corrida siguiente.
- `RES_READ` toma el lock, lee las 8 palabras, lo suelta y responde. Si no lo consigue **no puede esperarlo adentro de la corrida** (pregunta 7 de §5): el comando queda pendiente, con la trama guardada y RTS en bajo, y `cmdproc_task()` lo vuelve a ejecutar en sus corridas siguientes, sin leer la UART, hasta que lo consigue.

Con el lock, `res_race.txt` + `check_resource.py` tiene que pasar, y `test_main` e `idle_margin.txt` tienen que seguir pasando.

---



## 5. Para pensar

1. Un byte llega cada 320 clocks y el FIFO RX tiene 16. Con la bajada de RTS del TP6 (con 8 bytes en el FIFO, y hasta 3 más después de bajarlo), ¿cuánto puede tardar como máximo una corrida de `producer_task()` sin que se pierdan bytes? ¿Por qué `cmdproc_task()` toma a lo sumo un byte por corrida?
2. En el TP6 midieron el silencio de una trama incompleta con `clock_elapsed()` y no contando vueltas del lazo. Ahora el lazo también corre la productora: ¿cuántos clocks tarda una vuelta del scheduler? ¿Qué le habría pasado, medido en clocks, a un timeout de 600 vueltas? ¿Y al de ustedes? ¿Cada cuánto se fija su timeout si pasó el silencio, y por qué eso no importa con un límite de decenas de miles de clocks?
3. Mientras `cmdproc_task()` ejecuta un `Memory Write` de 256 palabras, ¿corre la productora? ¿Qué le pasaría a una tarea que tuviera que hacer algo cada un tiempo fijo?
4. ¿Qué hay que cambiar en el scheduler para agregar una tercera tarea?
5. El scheduler es cooperativo: ninguna tarea pierde la CPU en medio de una instrucción de C. ¿Por qué hay carrera igual en el hito 2? ¿Qué lecturas inconsistentes vieron y qué dicen de en qué palabra estaba la productora?
6. ¿Por qué no escribir las 8 palabras en una sola corrida de `producer_task()`, que también arreglaría la carrera? Piensen en una actualización de 8.000 palabras en lugar de 8.
7. ¿Qué pasa si `RES_READ` espera el lock con `while (!res_try_lock(...));`? ¿Qué vería el host?
8. Con el lock, ¿cuánto puede tener que esperar un `RES_READ`, en corridas de la productora? ¿Por qué el comando pendiente tiene que mantener RTS en bajo?

---



## 6. Entrega

- **Código:** `fw/app/scheduler.h`, `fw/app/scheduler.c`, `fw/app/main.c`, los módulos de las dos tareas y del recurso compartido, y `fw/sources.mk`.
- **Tests pasando:** `make test_scheduler`, `make test_main`, `idle_margin.txt` y `res_race.txt` + `check_resource.py` (sección 3.6, con el lock del hito 3), y los del paso 0.
- **Salida de** `check_resource.py` **del hito 2**, con las lecturas inconsistentes.
- **Respuestas** a las preguntas de la sección 5.



### Criterios de evaluación (orientativos)

- Correctitud: todos los tests de la sección 3.6 pasan y los del TP6 siguen pasando.
- Scheduler: lista circular correcta para cualquier cantidad de tareas, sin `malloc`, round-robin.
- Tareas que siempre vuelven: ninguna espera bloqueada ni tiene un lazo infinito adentro, tampoco esperando el lock.
- Separación: el scheduler no conoce a las tareas; el procesador de comandos no conoce al scheduler ni a la productora (solo al recurso).
- Respuestas a la sección 5 justificadas con números o con lo que observaron en la simulación.

