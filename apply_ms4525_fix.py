#!/usr/bin/env python3
"""
Патч драйвера MS4525 (ArduPilot) проти «м'ятого» STOP на STM32H743 (Cube Orange).

Використання (з кореня репозиторію ardupilot):
    python3 apply_ms4525_fix.py single   # варіант А: одне I2C-читання за цикл
    python3 apply_ms4525_fix.py delay    # варіант Б: два читання з паузою 100 мкс
    python3 apply_ms4525_fix.py delay 200   # пауза 200 мкс
    python3 apply_ms4525_fix.py revert   # повернути оригінал з .orig

Скрипт шукає в _collect() другий виклик
    if (!_dev->transfer(nullptr, 0, data2, sizeof(data2))) { return; }
і замінює його. Решту коду не чіпає, тому підходить для різних версій ArduPilot.

Варіант А: друге читання замінено на memcpy(data2, data, ...).
  Шина: один обмін за цикл. Перевірки статусу/меж працюють як і раніше,
  перевірка «два читання збігаються» стає тривіальною, середнє не змінюється.
Варіант Б: перед другим читанням вставлено hal.scheduler->delay_microseconds(N).
  Зберігає перевірку двох читань. Це гіпотеза — перевіряйте осцилографом.
"""
import re
import shutil
import sys
from pathlib import Path

REL = Path("libraries/AP_Airspeed/AP_Airspeed_MS4525.cpp")
MARK = "ASPD_FIX"

SECOND_READ = re.compile(
    r"(?P<indent>[ \t]*)if\s*\(\s*!\s*_dev->transfer\(\s*nullptr\s*,\s*0\s*,\s*data2\s*,"
    r"\s*sizeof\(\s*data2\s*\)\s*\)\s*\)\s*\{\s*\n\s*return;\s*\n\s*\}[ \t]*\n"
)


def die(msg):
    print("ПОМИЛКА:", msg)
    sys.exit(1)


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("single", "delay", "revert"):
        print(__doc__)
        sys.exit(1)
    mode = sys.argv[1]
    import os
    path = Path(os.environ.get("ASPD_FILE", REL))
    if not path.exists():
        die(f"не знайдено {path}. Запускайте з кореня репозиторію ardupilot.")
    orig = path.with_suffix(path.suffix + ".orig")

    if mode == "revert":
        if not orig.exists():
            die("немає .orig — нема чого повертати")
        shutil.copy(orig, path)
        print("Повернуто оригінал:", path)
        return

    src = path.read_text(encoding="utf-8")
    if MARK in src:
        die("патч уже застосовано. Спочатку: apply_ms4525_fix.py revert")

    m = SECOND_READ.search(src)
    if not m:
        die("не знайдено другого читання data2 — можливо, драйвер уже змінено в цій версії.")
    ind = m.group("indent")

    if mode == "single":
        new = (f"{ind}// {MARK}: single I2C read per cycle. Back-to-back reads produce a\n"
               f"{ind}// malformed STOP on STM32H743 and some MS4525 parts NACK afterwards.\n"
               f"{ind}memcpy(data2, data, sizeof(data2));\n")
    else:
        us = int(sys.argv[2]) if len(sys.argv) > 2 else 100
        new = (f"{ind}// {MARK}: let the STOP of the first read complete before the second read\n"
               f"{ind}hal.scheduler->delay_microseconds({us});\n" + m.group(0))

    out = src[:m.start()] + new + src[m.end():]

    if mode == "single" and "#include <string.h>" not in out:
        out = out.replace('#include "AP_Airspeed_MS4525.h"',
                          '#include "AP_Airspeed_MS4525.h"\n#include <string.h>', 1)
    if mode == "delay" and not re.search(r"extern\s+const\s+AP_HAL::HAL\s*&\s*hal", out):
        out = out.replace('#include "AP_Airspeed_MS4525.h"',
                          '#include "AP_Airspeed_MS4525.h"\n\nextern const AP_HAL::HAL &hal;', 1)

    if not orig.exists():
        shutil.copy(path, orig)
    path.write_text(out, encoding="utf-8")
    print(f"Готово ({mode}). Оригінал збережено: {orig}")
    print("Далі: ./waf configure --board CubeOrange && ./waf plane")


if __name__ == "__main__":
    main()
