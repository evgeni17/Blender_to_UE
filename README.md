# Blender → Unreal Engine · Аниматики

Цель проекта — перенести аниматик из Blender в редактируемую сцену Unreal Engine с точными камерами, монтажом в Sequencer, инстансами и привычным видом объектов. Основной маршрут использует встроенный в Blender OpenUSD и Python в Unreal Engine. Для тестов Houdini не требуется.

**Сейчас в репозитории** лежат воспроизводимые эксперименты и план разработки. Устанавливаемого аддона пока нет.

## Что проверено

В Blender 5.3.0 и UE 5.8.4 на macOS протестированы 272 размещения одной сетки, две камеры с анимированным объективом, смещение сенсора и три плана A → B → A при 24000/1001 кадра/с.

| Проверка | Результат |
|---|---|
| Статические повторы | Один ISM-компонент, совпали все 272 позиции |
| Цвет и нормали | Цвета углов, альфа и разрыв нормалей прочитаны из Render Data после приведения цветов к USD displayColor и displayOpacity |
| Монтаж | Верная камера на 12 из 12 кадров, включая склейки на 106 и 110 |
| Проекция | Максимальная расчётная ошибка 0,000257 px по 60 измерениям при 1920 × 1080 |

Тест UE выполнялся с NullRHI. Визуальное совпадение Workbench и рендера UE, производительность на большой сцене и повторное открытие сохранённой карты ещё предстоит проверить.

[План и запуск тестов](PIPELINE.md) · [Blender](research/blender_probe.py) · [Unreal Engine](research/unreal_probe.py) · [Результаты](research/results.json)

## Готовые решения на GitHub

Обзор от 16 декабря 2026 года основан на документации и чтении исходников. Сторонние аддоны в тестах выше не участвовали.

| Проект | Что можно использовать | Что проверить для нашего сценария |
|---|---|---|
| [Blender For Unreal Engine](https://github.com/xavier150/Blender-For-UnrealEngine-Addons/wiki/Cameras) | Ближайший кандидат для камер. Генерирует импорт в Sequencer, склейки по маркерам, треки оптики и смещения сенсора | Дробная частота кадров, граница последнего кадра, возврат к одной камере. Отдельно оценить обработку геометрии |
| [Send to Unreal от Epic](https://github.com/EpicGames/BlenderTools/blob/main/docs/send2ue/extensions/instance-assets.md) | Передача ассетов, размещение акторов и переиспользование связанных мешей | Считать компоненты и экземпляры в UE. Один общий ассет может использоваться сотнями отдельных акторов |
| [Blender to Unreal Sequencer](https://github.com/riseb/Blender-to-Unreal-Sequencer) | Покадровый JSON камеры, сборка плана с персонажем и анимацией | Автор тестировал UE 5.7.4 под Windows. Диалоги используют PowerShell. Нужна проверка многокамерного монтажа |
| [Geometry Nodes Bridge](https://github.com/lassiiter/blender-geometry-nodes-to-unreal) | Фоновый Blender, управление Geometry Nodes из UE, запекание InstancedHierarchy | Обмен через Windows named pipes требует адаптации для macOS |
| [Blender to Unreal Environment Generator](https://github.com/anshumanIIITD/Blender-to-Unreal-Environment-Generator) | Пример сборки ISM из CSV с трансформами через Blueprint | Сравнить с USD на тех же прототипах и числе размещений |
| [InstanceHarvestor](https://github.com/evgeni17/InstanceHarvestor/blob/main/__init__.py) | Быстрая группировка потенциальных дублей по числу вершин, рёбер, полигонов и опционально материалам | Перед объединением сравнивать координаты, индексы, UV, нормали и цвета. Две разные сетки могут иметь одинаковые счётчики |

### Почему первым стоит проверить Blender For Unreal Engine

В ревизии `ea41506` экспортёр записывает `scene.render.fps` и `scene.render.fps_base` по отдельности. Импортёр округляет оба значения до целых. Для Blender с 24 / 1,001 это даёт 24 / 1 вместо 24000 / 1001. За 1000 кадров разница в длительности составит один кадр при 24 fps. Это вывод по исходникам, который стоит воспроизвести на установленной версии. [Экспорт частоты](https://github.com/xavier150/Blender-For-UnrealEngine-Addons/blob/ea415063a014ac519e9f9f80e5e7a4458b2356a2/blender_for_unrealengine/bfu_export_text_files/bfu_export_text_files_sequencer_data.py) · [Округление в импортёре](https://github.com/xavier150/Blender-For-UnrealEngine-Addons/blob/ea415063a014ac519e9f9f80e5e7a4458b2356a2/blender_for_unrealengine/bfu_import_module/sequencer_utils.py#L22) · [Создание секций](https://github.com/xavier150/Blender-For-UnrealEngine-Addons/blob/ea415063a014ac519e9f9f80e5e7a4458b2356a2/blender_for_unrealengine/bfu_import_module/sequencer_import.py)

Следующий эксперимент — прогнать одинаковый монтаж через BFU и наш контрольный скрипт при 24 и 24000/1001 кадра/с. Сравнить частоту в UE, интервалы склеек, проекцию и последний кадр. Если BFU проходит проверку с небольшими правками, использовать его для камер и сосредоточить собственную разработку на геометрии, цвете и обновлении сцены.
