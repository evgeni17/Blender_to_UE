#!/usr/bin/env python3
"""Time a human-led publication without tracking activity in other apps."""
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]


def run(root=ROOT, ask=input, clock=time.monotonic):
    print("Новая публикация создаст отдельный проект. Сборка займёт несколько минут.")
    ask("Нажмите Enter, чтобы начать замер. Для отмены нажмите Ctrl+C. ")
    start = clock()
    print("Проверьте, что исходный файл на месте и готов к публикации.")
    ask("Нажмите Enter для запуска сборки. ")
    launch = clock()
    with subprocess.Popen(["bash", "research/pilot/expand.sh"], cwd=root,
                          stdout=subprocess.PIPE, text=True) as process:
        folder = process.stdout.readline().strip()
        print(folder, flush=True)
        for line in process.stdout:
            print(line, end="", flush=True)
        if process.wait():
            raise SystemExit("Сборка остановилась. Замер не завершён.")
    ready = clock()
    lab = Path(folder)
    if not folder or lab.parent.resolve() != (root / "blender_test").resolve():
        raise SystemExit("Не удалось определить папку публикации.")
    for name in ("preview.mp4", "project/Lab.uproject", "game.json"):
        if not (lab / name).is_file():
            raise SystemExit(f"Нет файла {name}. Замер не завершён.")
    report = lab / "artist.json"
    print("Сборка готова. Для проверки откройте файлы из папки выше.")
    ask("Нажмите Enter, когда будете готовы смотреть ролик. ")
    review = clock()
    print("Проверьте preview.mp4. Затем откройте project/Lab.uproject и нажмите Play.")
    print("Кадры для проверки — 2019, 2053, 2087, 2088, 2089, 2232, 2328, 2370, 2376.")
    active = launch - start
    waiting = ready - launch
    paused = review - ready
    while True:
        action = ask("Enter — завершить проверку, 1 — ожидание загрузки, 2 — перерыв. ").strip()
        if action not in ("", "1", "2"):
            continue
        end = clock()
        active += end - review
        if not action:
            break
        ask("Нажмите Enter для продолжения работы. ")
        review = clock()
        if action == "1":
            waiting += review - end
        else:
            paused += review - end
    notes = ""
    while not notes:
        notes = ask("Что проверили и что исправляли вручную? Укажите и оставшиеся проблемы. ").strip()
    data = dict(active_s=round(active, 2), waiting_s=round(waiting, 2),
                build_s=round(ready-launch, 2), paused_s=round(paused, 2),
                elapsed_s=round(end-start, 2), notes=notes)
    with report.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    print(f"Работа {active:.1f} с, ожидание {waiting:.1f} с, паузы {paused:.1f} с.")
    print(f"Замер сохранён в {report}")


if __name__ == "__main__":
    try:
        run()
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Замер прерван.")
