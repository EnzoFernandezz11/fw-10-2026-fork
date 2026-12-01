/* TP7 hito 1: prueba del mini-scheduler (sin UART1: termina con REG_FW_STATUS = 0xFF o 0xBAD).
 *
 * Tres tareas de juguete anotan su letra en trace[]. Se verifica que la lista quede circular a
 * medida que se agregan tareas y que sched_step() las corra en orden round-robin. Si algo no
 * cumple imprime el codigo Tnn por UART0.
 *
 * Interfaz que se usa (fw/app/scheduler.h, la escriben ustedes):
 *   task_t con los campos run (void (*)(void)) y next (task_t *)
 *   sched_add(&t), sched_step()
 */
#include <stdint.h>
#include "includes.h"
#include "scheduler.h"

static char     trace[16];
static uint32_t trace_len;
static int      fails;

static void put(char c)
{
    if (trace_len < sizeof(trace))
        trace[trace_len++] = c;
}

static void task_a(void) { put('A'); }
static void task_b(void) { put('B'); }
static void task_c(void) { put('C'); }

static task_t ta = { .run = task_a };
static task_t tb = { .run = task_b };
static task_t tc = { .run = task_c };

static int trace_is(const char *s)
{
    uint32_t i;
    for (i = 0; s[i]; i++)
        if (i >= trace_len || trace[i] != s[i])
            return 0;
    return i == trace_len;
}

static void check(int ok, const char *code)
{
    if (!ok) {
        print_str(code);
        fails++;
    }
}

static void steps(int n)
{
    while (n--)
        sched_step();
}

void main(void)
{
    REG_FW_STATUS = 0;

    steps(2);                                   /* sin tareas no corre nada (y no se cuelga) */
    check(trace_is(""), "T01 ");

    sched_add(&ta);                             /* una sola tarea: se apunta a si misma */
    check(ta.next == &ta, "T02 ");
    steps(2);
    check(trace_is("AA"), "T03 ");

    sched_add(&tb);                             /* dos tareas: A -> B -> A */
    check(ta.next == &tb && tb.next == &ta, "T04 ");
    trace_len = 0;
    steps(4);
    check(trace_is("ABAB"), "T05 ");

    sched_add(&tc);                             /* la lista sigue circular con una tercera */
    check(ta.next == &tb && tb.next == &tc && tc.next == &ta, "T06 ");
    trace_len = 0;
    steps(6);
    check(trace_is("ABCABC"), "T07 ");

    print_str(fails ? "test_scheduler FAIL\n" : "test_scheduler OK\n");
    REG_FW_STATUS = fails ? 0xBAD : 0xFF;
    for (;;)
        ;
}
