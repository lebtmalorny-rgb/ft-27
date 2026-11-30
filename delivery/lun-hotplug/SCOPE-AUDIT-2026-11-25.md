# LUN hotplug: возврат к исходному результату

Дата: 25.11.2026. Аудит исходников и локальных тестов, без изменения производственного кода и тестовых ожиданий. Это **состав для выделения ядра**, а не готовая независимая серия патчей и не подтверждение работы на СХД.

## Вывод

Основной путь подключения и отключения LUN уже реализован. Продолжение разработки новых NFS/RBD/обычных storage-механизмов сейчас не приближает нас непосредственно к демонстрации исходного результата. Однако удалить эти файлы или вернуться к раннему коммиту нельзя без разрыва существующих зависимостей и потери последующих исправлений.

Нужен ограниченный следующий этап: привести проверки ядра к согласованному контракту, отделить обязательные guards и FC/iSCSI-адаптеры от общей проверки всех устройств, затем проверить сквозное подключение и отключение LUN на работающей ВМ. Требования lifecycle, миграций и HA остаются отдельными обязательными частями принятой разработки; базовая демонстрация hotplug не означает завершения всего проекта.

## Что именно требовалось

[Исходная спецификация](../../docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md), строки 7–9:

- Подключить целый FC/iSCSI LUN, зарегистрированный как том Cinder, к существующей работающей ВМ и впоследствии отключить его без выключения ВМ.
- При необходимости автоматически добавить virtio-scsi-контроллер, если конфигурация позволяет сделать это на лету; иначе отказать до остановки или перезапуска ВМ.
- Сохранить контроллер после отключения последнего LUN. Полная эквивалентность physical RDM и гостевые SCSI-3 PR в v1 не входят.

Строка 28 исключает NFS/RBD/локальные файлы, encryption и multiattach из нового LUN-режима, но требует сохранить обычные операции. Строки 161–176 требуют взаимного исключения конфликтующих операций, воспроизведения topology и lifecycle/миграций/HA в одной cell. Выбранная пользователем цепочка HA — Masakari → Ironic; координатор — etcd. В этом аудите её работоспособность не проверялась.

База разработки — локальная линия Nova PVS, а не автоматически совместимый с upstream Epoxy патч. Рабочая копия: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`, ветка `feature/lun-hotplug`, HEAD `93c65ceaac3219aeb50f73fcd85bb6bff8150045`; база `fab4aa5258919dc40dc08a003fc5bbfeb884c179`. Есть существенные незакоммиченные изменения, поэтому HEAD не описывает весь проверенный код. Companion os-brick: `/Users/dmitry/Desktop/cinder/work/os-brick-lun-connector`, HEAD `eb1854e64363ebf9f6e435b3702182c693b7bf5a`.

## Что уже есть в исходниках

| Участок | Реализованное поведение | Основные исходники |
|---|---|---|
| API и клиент | Ветвь `device_type=lun`, локальная микроверсия 2.108, attach/detach, ключ идемпотентности, чтение операции и CLI | `nova/api/openstack/compute/volumes.py`, `volume_hotplug.py`, `nova/compute/lun_hotplug_api.py`, `tools/lun-hotplug-client/` |
| Состояние | Журнал операций, topology, revision/owner, признаки отправленного вызова и неопределённого результата | `nova/db/main/lun_hotplug.py`, `nova/objects/lun_hotplug.py`, `nova/compute/lun_hotplug_repository.py` |
| Attach | BDM, Cinder attachment, проверка источника, план адресов, FC/iSCSI connection, отдельное live/config добавление контроллера и диска | `nova/compute/lun_hotplug.py:586`, `nova/virt/libvirt/lun_hotplug.py` |
| Detach | Проверка исчезновения диска из live/config до disconnect; затем Cinder attachment, BDM и allocation. Контроллер остаётся | `nova/compute/lun_hotplug.py:918` |
| Идентичность | Проверка целого LUN, WWID/пути/multipath и независимости от уже используемых backing devices | `nova/privsep/lun_hotplug.py`, `nova/virt/libvirt/lun_topology.py` |
| Неопределённые исходы | Сохранение durable evidence и блокировки; нет слепого повтора отправленного эффекта | `nova/compute/lun_hotplug.py:1052`, `nova/compute/mutation_native.py`, scoped FC/iSCSI-адаптеры |
| Cinder | Строгое чтение тома и однократные attachment create/update/complete/delete в Nova-клиенте | `nova/volume/cinder.py:521` и далее |

Это описание существующего кода. Наличие методов и локальные тесты не доказывают горячее добавление контроллера конкретной комбинацией QEMU/libvirt/machine type. Read-only endpoint истории операций также не равен завершённому административному reconcile/resume/recover.

## Минимальный состав по ответственности

Машиночитаемый перечень: [CORE-COMPOSITION-2026-11-25.tsv](CORE-COMPOSITION-2026-11-25.tsv). Его строки обозначают части изменений и символы, **не разрешение переносить перечисленные файлы целиком**.

1. **API и наблюдение операции.** Схемы, policies, маршруты, версия API, ошибки, attach/detach и CLI. Сохранить идемпотентность и возможность узнать исход принятого запроса.
2. **Постоянное состояние и исключение конфликтов.** Journal/topology/OVO, conditional admission, owner/revision, признаки DISPATCHED/UNKNOWN, проверенное завершение. Сохранить guard для первого LUN и уже управляемой ВМ, включая обычные операции устройств и lifecycle.
3. **Планирование и libvirt.** Сохранение существующих адресов, выбор SCSI slot/controller, отдельные live/config шаги, проверки доступности ресурса и результата detach. Существующий boot/source-контекст нельзя потерять при выделении этой части.
4. **FC/iSCSI и Cinder.** Однократные внешние эффекты, их принадлежность конкретной операции, проверка WWID и backing identity, owned transport invocation без автоматического cleanup после неопределённого исхода. Оставить соответствующие изменения companion os-brick.
5. **Интеграционные точки Nova.** Compute API/RPC/manager, BDM и driver hooks, feature gate и capability/version checks. Проверки должны подтверждать именно необходимый контракт, не требовать выполнения всех новых backend-механизмов.

Lifecycle, migrations, startup guard, source cleanup и Masakari/Ironic/etcd сохраняются в полном объёме требований. Их следует поставлять и принимать отдельными частями с явной зависимостью от ядра; уже вызываемые ядром проверки из текущей ветки остаются до безопасного разделения.

## Где сейчас связаны разные задачи

| Связь, подтверждённая кодом | Почему нельзя просто удалить | Что отделять |
|---|---|---|
| `lun_hotplug_api._admit`, compute preflight и attach требуют `device_mutation_enabled` и семейства storage3/network1/pvs1 | Новая LUN-операция не проходит admission без общего контракта | Необходимое исключение конфликтов оставить; проверку возможностей разделить по фактическим участникам LUN-сценария |
| `device_mutation_wire.qualify` → `storage_adapters.qualify_selected` проверяет также сигнатуры LUKS; PVS требует extension/share-проверки | Readiness не ограничена незашифрованным FC/iSCSI LUN, хотя encrypted LUN запрещён | FC/iSCSI qualification отделить от encryption/extend/share; изменение допуска требует собственных regression checks |
| `NativeAdapter.execute_connection` → общий `storage_adapters.volume_driver`; FC/iSCSI-ветви импортируют `ordinary_scoped_attach` | Это реальные import/runtime-зависимости; NFS-ветвь в том же factory не означает, что LUN выполняет NFS mount | Выделять конкретные FC/iSCSI helpers и общий invocation control, сохраняя guards и однократность |
| Core attach вызывает `initial_source_*` и `lun_firmware.observe`; DB admission использует device-mutation/source-cleanup barriers | Состояние topology связано с boot policy и защитой от устаревшего источника | Сохранить необходимое наблюдение и publication guard. Для BIOS/no-files `observe` возвращает результат без запуска файлового observer |
| `ordinary_connector` использует namespace/context utilities из `ordinary_nfs_create` | Имя файла не описывает все его роли | Общую проверку namespace отделять от нового NFS mount engine, а не удалять по префиксу имени |

Основные точки для проверки: `nova/compute/device_mutation_wire.py:128`, `nova/virt/libvirt/storage_adapters.py:41` и `:817`, `nova/virt/libvirt/lun_hotplug.py:1002`, `nova/compute/lun_hotplug.py:627`, `nova/virt/libvirt/lun_firmware.py:16`, `nova/db/main/lun_hotplug.py:416`.

**Что остановлено:** автоматическое продолжение реализации новых NFS defaults/v3/DNS/IPv6/security/RBD/encryption профилей как следующего шага LUN-задачи. Существующий код сохранён. Проверки совместного использования ресурсов и регрессии обычных дисков по-прежнему нужны; новые backend engines сами по себе не являются условием доказательства FC/iSCSI hotplug.

## Историческая граница не является готовым патчем

На коммите `8a95a09` уже были journal, topology, attach/detach, API и CLI: 65 изменённых путей относительно базы. [Список путей](../../work/nova-lun-hotplug/validation/scope-audit-2026-11-25/core_history-paths.tsv) полезен для ориентира.

После него появились существенные исправления принадлежности native-вызовов, FC reply loss, источника и startup guard. Поэтому откат к этому коммиту не предлагается. [Сравнение базы с текущим HEAD](../../work/nova-lun-hotplug/validation/scope-audit-2026-11-25/committed-paths.tsv) содержит 269 изменённых путей; это только закоммиченная часть, без текущих untracked/dirty изменений. Ни одно из этих чисел не является размером готового минимального пакета.

## Свежая проверка именно ядра

| Evidence | Выборка | Результат |
|---|---|---|
| [2151](../../work/nova-lun-hotplug/validation/task-5e1d2/2151.log) | 9 модулей API, coordinator, owned connection, libvirt, topology, privsep, DB, objects | **464 теста: 462 прошли, 1 failure, 1 error** |
| [2152](../../work/nova-lun-hotplug/validation/task-5e1d2/2152.log) | Отдельный повтор двух упавших методов | Оба сбоя воспроизводятся |
| [2153](../../work/nova-lun-hotplug/validation/task-5e1d2/2153.log) | `LunCinderApiTestCase` | **17/17** |
| [2154](../../work/nova-lun-hotplug/validation/task-5e1d2/2154.log) | CLI/client | **37/37** |

Команды и exit codes сохранены в [commands.jsonl](../../work/nova-lun-hotplug/validation/task-5e1d2/commands.jsonl). Повтор 2152 не добавляется к числу уникальных проверок. Класс Cinder включает также проверки обычных mutations; это не 17 независимых проверок только LUN attach/detach.

### Два открытых расхождения

**1. `test_consumed_policy_detach_then_power_capture_does_not_reapply`.** После успешно выполненных attach/detach тест присваивает `service.version = 80` и вызывает `save()` (`nova/tests/unit/compute/test_lun_hotplug.py:1876`). Текущая проверка Service требует минимум 83 и выдаёт `ServiceTooOld`. До проверяемого последующего power capture выполнение не доходит. Причина данного падения — устаревшая fixture версии; это не обнаруженная ошибка физического detach. Следующее исправление должно сохранить смысл проверки consumed policy, а не только убрать исключение.

**2. `test_reject_detach`.** Общий генератор rejection tests напрямую создаёт внутреннюю detach-операцию с attach-shaped request для ВМ без topology (`test_lun_hotplug.py:912`). Executor возвращает failed, внешних событий и BDM нет, но DB оставляет пустую topology с освобождённым `active_operation_id`; тест ожидает отсутствия строки. `nova/db/main/lun_hotplug.py:793` разрешает удаление точно опознанного initial placeholder только для отказавшего attach без эффектов. Публичный `lun_hotplug_api.detach` предварительно требует managed allocation, поэтому этот тест обходит обычный admission путь. Подтверждено расхождение внутреннего admission/cleanup-контракта и ожидания теста. Нельзя по этому результату объявить порчу данных; нельзя и молча заменить ожидание: нужно определить, следует ли отвергать такой внутренний detach до создания topology или считать сохранение пустой строки допустимым.

Оба расхождения оставлены открытыми. Производственный код и тесты в ходе аудита не исправлялись. Прежние зелёные 1624+84 проверки относятся к другой выборке и не заменяют эти результаты.

Среда: локальная Python 3.11 на macOS, temporary SQLite и тестовые замены внешних/native эффектов; Cinder-клиент проверен через HTTP mock. Это не испытания Rocky 9.8, SAN, QEMU/libvirt или HA. Feature gate остаётся выключенным.

## Критерий возвращения к исходной цели

Ближайший проверяемый результат — одна работающая ВМ, один целый FC/iSCSI LUN и последовательность attach → I/O → detach. Приёмка должна показать:

- Успешный сценарий с уже имеющимся контроллером и с добавлением нового; неподдерживаемая конфигурация отказывается до изменения ВМ.
- Оба транспорта FC/iSCSI, включая выбранный multipath-профиль: совпадает WWID целого LUN и гостю доступен ожидаемый диск.
- QEMU не перезапускается, ВМ не выключается; гостевая нагрузка на существующем диске продолжает работать. «Без остановки» не следует трактовать как доказанную нулевую задержку I/O.
- Detach подтверждает отсутствие диска в live/config до отключения транспорта; Cinder attachment и BDM удалены согласованно, том и добавленный контроллер сохранены. Нагрузку на снимаемый диск гостевая сторона предварительно завершает.
- Повтор ключа, потеря ответа Cinder/libvirt и рестарт compute не дают второго эффекта или преждевременного cleanup. Неопределённый результат остаётся видимым и не разрешает конфликтующую операцию.
- Существующие обычные диски и операции сети не получают регрессий; первая LUN-операция не пересекается с уже выполняющимся изменением устройств.

Затем — отдельно принятая матрица lifecycle/migration/HA с fencing и восстановлением topology. Завершённый happy path не подменяет эту приёмку.

Следующее изменение должно быть ограничено разбором двух красных тестов и доказанным разделением зависимостей ядра. Возвращаться к очереди новых backend-профилей до этого не требуется. Срок и точное число патчей пока не назначены: независимая сборка выделенного ядра ещё не выполнена.

## Сохранность работы

Исходный hash manifest: [source-before.json](../../work/nova-lun-hotplug/validation/scope-audit-2026-11-25/source-before.json). Итог проверки сохранён в [audit-verification.json](../../work/nova-lun-hotplug/validation/scope-audit-2026-11-25/audit-verification.json). Область хеширования — Python-исходники и тесты под `nova/` и companion `os_brick/`; документация и новые audit helpers в неё не входят.

Никакие старые изменения не удалялись, ветка не откатывалась, коммит/публикация/развёртывание не выполнялись. Исторический результат до 2150 сохранён в [STATUS-through-2150.md](STATUS-through-2150.md).
