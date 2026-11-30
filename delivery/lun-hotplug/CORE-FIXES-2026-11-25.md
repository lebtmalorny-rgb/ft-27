# Исправления ядра LUN после аудита

Дата: 25.11.2026. Продолжение [аудита исходной задачи](SCOPE-AUDIT-2026-11-25.md). Изменения ограничены `nova/db/main/lun_hotplug.py` и тремя тестовыми файлами; новые NFS/RBD-механизмы не добавлялись.

## Что исправлено

**Внутренний detach без управляемого LUN.** Публичный API уже требовал allocation для выбранного тома, а DB admission мог создать пустую topology и принять такой detach. Теперь `admit()` повторяет проверку allocation под instance/topology lock, до захвата task state и создания журнала. Необоснованный запрос получает `LunHotplugConflict`; существующие topology/BDM/диски остаются без изменений. Правило удаления initial placeholder в `finish()` не расширялось.

Проверка точного повтора запроса остаётся раньше новой проверки: после успешного detach allocation уже отсутствует, но тот же ключ возвращает прежнюю операцию без повторного отключения. Новый detach с другим ключом не может использовать отсутствие allocation как основание для создания управляемого состояния.

**Устаревшая версия сервиса в consumed-policy тесте.** Удалена принудительная смена Service.version на80. Общая fixture уже создаёт сервис текущей версии83. Тест теперь доходит до power capture и проверяет сохранение consumed boot policy после реального тестового attach/detach, включая запрет повторно выбрать удалённое устройство. Runtime-проверки версий не ослаблялись.

**Fixtures HTTP-истории.** Три теста создавали detach-журнал без предшествующего managed attachment. Они теперь используют существующую managed fixture. Проверка старой API-версии после удаления BDM дополнительно действительно удаляет BDM и проверяет его отсутствие. Авторизация истории, 404/503 и запрет повторного dispatch остаются прежними. Это подготовка состояния для HTTP-тестов, не выполнение физического detach.

## Проверка и ограничения

| Evidence | Что проверено | Результат |
|---|---|---|
| 2155–2156 | Тесты до изменения runtime-кода | Подтверждено принятие некорректного detach; старый Service80 падает. В2155 исправлена отдельная ошибка нового replay-теста: сравнивались разные формы результата |
| [2157](../../work/nova-lun-hotplug/validation/task-5e1d2/2157.log) | Семь целевых случаев после исправления | 7/7 |
| [2158](../../work/nova-lun-hotplug/validation/task-5e1d2/2158.log) | Первая полная выборка ядра+Cinder | 486 тестов, три ошибки подготовки HTTP-истории; причина и исправление описаны выше |
| [2161](../../work/nova-lun-hotplug/validation/task-5e1d2/2161.log) | HTTP-модуль после исправления fixtures | 34/34 |
| [2162](../../work/nova-lun-hotplug/validation/task-5e1d2/2162.log) | Финальная выборка ядра+Cinder | **486/486**, 92.960s: 469 ядро +17 Cinder |
| [2159](../../work/nova-lun-hotplug/validation/task-5e1d2/2159.log) | CLI/client | 37/37 |
| [2163](../../work/nova-lun-hotplug/validation/task-5e1d2/2163.log) | Compile, flake8 F/E9/W6, scoped diff check, сравнение source manifest | Успешно |

Добавлено пять тестов; старый rejection-тест detach заменён проверкой отказа при admission. Покрыты отсутствие topology, пустая topology, другой том при существующем LUN, malformed request с сохранением подключённого диска, повтор после успешного detach. DB и coordinator выполняются с реальной временной SQLite; физические storage/libvirt-эффекты заменены тестовыми реализациями.

Хеши1954 Python-файлов сверены с состоянием завершённого аудита: изменены только четыре перечисленных исходных/тестовых файла,1950 остальных сохранены, включая весь companion os-brick. Результаты: [verification.json](../../work/nova-lun-hotplug/validation/core-fixes-2026-11-25/verification.json). Точные команды и exit codes: [commands.jsonl](../../work/nova-lun-hotplug/validation/task-5e1d2/commands.jsonl).

## Файлы для ревью

- [Инкрементальный diff четырёх файлов](../../work/nova-lun-hotplug/validation/core-fixes-2026-11-25/incremental.patch) — относительно состояния после аудита, **не самостоятельная серия поверх upstream/base**.
- [Проверка допуска detach](../../work/nova-lun-hotplug/nova/db/main/lun_hotplug.py).
- [DB-тесты](../../work/nova-lun-hotplug/nova/tests/unit/db/main/test_lun_hotplug.py), [coordinator-тесты](../../work/nova-lun-hotplug/nova/tests/unit/compute/test_lun_hotplug.py), [HTTP-тесты](../../work/nova-lun-hotplug/nova/tests/unit/api/openstack/compute/test_lun_hotplug.py).
- [Короткий план исправления](../../work/nova-lun-hotplug/docs/superpowers/plans/2026-11-25-lun-core-corrections.md).

Проверка diff: новое условие находится после обработки replay и проверки владельца/активной операции, внутри транзакции и до изменений task state. Root-BDM guard сохранён. Журнал, UNKNOWN/ownership, внешние transport-вызовы, версии API/OVO/RPC и feature gates не менялись.

Выделение независимого ядра ещё не выполнено. Следующий этап остаётся связан с исходной задачей: отделить необходимые FC/iSCSI/readiness зависимости и проверить attach → I/O → detach на работающей ВМ. Локальные тесты не подтверждают Rocky9.8/SAN/QEMU/libvirt/HA. Функция остаётся выключенной; коммит, публикация и развёртывание не выполнялись.
