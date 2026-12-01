#!/usr/bin/env python3
"""Verifica en el log de la simulacion (corrida con VERBOSE=1) las lecturas del recurso compartido.

Junta los bytes que mando el firmware por UART1 ('UART1 <- 0x..'), los separa en tramas
A5 5A LEN_LO LEN_HI <OPCODE .. CRC> C3 3C y toma cada respuesta OK de RES_READ (86 00 + 8 palabras
little-endian): son las lecturas de fw/tests/res_race.txt. Pasa si

  - en cada lectura las 8 palabras valen lo mismo (la lectura no cayo a mitad de una
    actualizacion de la tarea productora), y
  - el valor nunca baja y avanza entre la primera y la ultima lectura (el productor corre).

    make test_main UART1_SCRIPT=fw/tests/res_race.txt VERBOSE=1
    python3 fw/tools/check_resource.py fw/build/test_main.sim.log
"""
import re
import sys

ANSI = re.compile(r"\x1b\[[0-9;]*m")
TX = re.compile(r"UART1 <- 0x([0-9a-fA-F]{2})")
RES_WORDS = 8


def tx_bytes(path):
    data = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = TX.search(ANSI.sub("", line))
            if m:
                data.append(int(m.group(1), 16))
    return data


def frame_bodies(data):
    """OPCODE .. CRC de cada trama."""
    i = 0
    while i + 4 <= len(data):
        if data[i] == 0xA5 and data[i + 1] == 0x5A:
            length = data[i + 2] | (data[i + 3] << 8)
            yield data[i + 4:i + 4 + length]
            i += 4 + length + 2
        else:
            i += 1


def snapshots(path):
    for body in frame_bodies(tx_bytes(path)):
        if len(body) == 3 + 4 * RES_WORDS and body[0] == 0x86 and body[1] == 0x00:
            raw = bytes(body[2:2 + 4 * RES_WORDS])
            yield [int.from_bytes(raw[k:k + 4], "little") for k in range(0, len(raw), 4)]


def main():
    if len(sys.argv) != 2:
        sys.exit("uso: check_resource.py <sim.log>")
    reads = list(snapshots(sys.argv[1]))
    if len(reads) < 2:
        sys.exit("[FAIL] recurso: hacen falta al menos 2 lecturas de RES_READ (corrieron con VERBOSE=1?)")

    torn = 0
    for n, words in enumerate(reads, 1):
        consistent = len(set(words)) == 1
        torn += not consistent
        print(f"lectura {n:2}: {' '.join(str(w) for w in words)}{'' if consistent else '   <- inconsistente'}")

    values = [words[0] for words in reads]
    if torn:
        sys.exit(f"[FAIL] recurso: {torn} de {len(reads)} lecturas inconsistentes (carrera con la tarea productora)")
    if any(b < a for a, b in zip(values, values[1:])) or values[-1] <= values[0]:
        sys.exit("[FAIL] recurso: el valor no avanza entre lecturas (corre la tarea productora?)")
    print(f"[ OK ] recurso: {len(reads)} lecturas consistentes, valor {values[0]} -> {values[-1]}")


if __name__ == "__main__":
    main()
