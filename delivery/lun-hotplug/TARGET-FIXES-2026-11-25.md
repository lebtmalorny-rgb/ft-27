# Исправления целевого подключения LUN и adoption

25.11.2026, checkpoint2186. Продолжение [выделения FC/iSCSI](SCSI-EXTRACTION-2026-11-25.md), в рамках исходного горячего подключения и отключения LUN через Cinder без остановки ВМ.

**Все10 ранее воспроизведённых сбоев target/adoption устранены; итоговая выборка108/108 прошла.** Общая готовность жизненного цикла не подтверждена: дополнительная выборка запуска выявила19 других сбоев, одинаковых до и после этих исправлений. Новые backend-возможности не добавлялись.

## Изменения

| Часть | Исправление |
|---|---|
| `storage_adapters.driver_for_attach` | Явно различает исходный `Invocation` и целевой `TargetInvocation`. Целевой запуск больше не обращается к отсутствующему ordinary attach `snapshot`. Обычный incoming binding сохраняет прежнюю проверку |
| `lun_startup.Session` | Локальные secret/MD/mount gates и учёт ресурсов используют host исполняющего owner. На target исходный `admitted_host` обозначает другой compute либо равенNone при offloaded unshelve; он не должен выбирать локальную блокировку |
| Тесты adoption | Подготовка instance/flavor проходит через объекты Nova и conductor. Запрет прямого доступа compute к БД сохранён. Старая версия service задаётся только как внешняя тестовая запись, с восстановлением запрета до квалификации |
| Общая fixture и target-тесты | Flavor хранит стандартные `cur/old/new`; проверки ожидают текущие OVO1.21 и Service83 и по-прежнему отвергают старые OVO. Обычный CD-ROM использует отдельно проверяемую подмену тела os-brick connect с исходной сигнатурой |

Исходные BDM и host/node ВМ не переписываются при подготовке target. Destination owner и connector проверяются перед dispatch. Смена host для локальных ресурсов не меняет source binding, правила dispatch/confirm/UNKNOWN, право повтора или версии wire-контрактов. Обычные native операции проходят через прежний owned wrapper.

## Проверки

| Evidence | Набор | Результат |
|---|---|---|
| [2175](../../work/nova-lun-hotplug/validation/task-5e1d2/2175.log) | Воспроизведение host-gate и target-path ошибок до исправления |3 проверки упали; новая проверка показывает выбор `compute1` вместо `target` |
| [2179](../../work/nova-lun-hotplug/validation/task-5e1d2/2179.log) | Target/adoption, включая новый тест host-gate |**108/108**,36.154s |
| [2183](../../work/nova-lun-hotplug/validation/task-5e1d2/2183.log) | Ядро LUN, API, координатор, DB/objects, libvirt,17 Cinder checks и SCSI boundaries |**494/494**,107.434s |
| [2181](../../work/nova-lun-hotplug/validation/task-5e1d2/2181.log) | Обычные device mutations, libvirt, crypto и SCSI boundaries |**432/432**,280.470s |
| [2182](../../work/nova-lun-hotplug/validation/task-5e1d2/2182.log) | CLI/client |**37/37**,0.077s |
| [2184](../../work/nova-lun-hotplug/validation/task-5e1d2/2184.log) | Дополнительный startup/local-power/local-start и6 собственных initial-startup методов |103 проверки:84 прошли,4failure+15errors |
| [2185](../../work/nova-lun-hotplug/validation/task-5e1d2/2185.log) | Та же дополнительная выборка на сохранённых модулях до текущих исправлений |Те же103 проверки и19 сбоев; методы и сообщения совпадают после исключения случайных UUID, адресов, mock IDs и времени |
| [2186](../../work/nova-lun-hotplug/validation/task-5e1d2/2186.log) | Compile, flake8 F/E9/W6, scoped diff, hashes/AST, проверка результатов и сравнение отказов |Успешно |

В494 и432 пересекаются3 boundary tests; числа не суммируются как уникальные проверки. Это локальные тесты с подменами внешних эффектов и temporary SQL. Дополнительные2184/2185 используют синхронную подмену tpool: они не проверяют асинхронное планирование libvirt. Прямые вызовы Linux/SAN/privsep из неполных fixtures остановлены защитой тестов; аппаратных операций не выполнялось.

Промежуточные2176–2178 обнаружили неполные fixtures на уже достигнутых путях: парное изменение `node/compute_id`, стандартную структуру flavor, необходимость подмены обычного os-brick connect и раздельного учёта двух коннекторов. Финальная2179 выполнена после этих исправлений.2180 ошибочно включил унаследованный общий LibvirtConnTestCase; запуск прерван через управляющую сессию с exit130 и не считается доказательством. Его заменяют ограниченные2183/2184; остаточных процессов этого запуска нет.

## Что остаётся открытым

Дополнительные19 сбоев присутствуют уже в checkpoint2174, то есть до текущих пяти файлов исправлений. Их наличие не снимает обязательств исходного lifecycle; это отдельная незавершённая часть, а не доказанные безвредные ошибки тестов.

| Группа | Число | Наблюдаемый отказ |
|---|---:|---|
| Смешанное восстановление LUN и обычного диска |8 |7 обращений к неподменённому FC sysfs и1 iSCSI `DeviceMutationConflict` |
| Initial guest plan |4 |Защита запрещает неподменённый запуск privsep helper |
| Версии local-power/local-start |3 |Две устаревшие OVO expectations и попытка сохранить Service80 при минимуме83 |
| Boot policy local-power |3 |Отсутствует ожидаемый policy/current_binding либо admission не отклоняет изменение identity; требуется сверка семантики и fixtures |
| Local-start readiness |1 |Проверка неподдержанных ответов доходит до неподготовленного mock admission; требуется сверка версии ответа и fixtures |

Точные методы и сообщения находятся в [verification.json](../../work/nova-lun-hotplug/validation/target-fixes-2026-11-25/verification.json). Следующая ограниченная работа — разобрать эти lifecycle проверки, начиная с boot policy и readiness, сохраняя исходную цель attach→I/O→detach. Затем остаются зависимости admission/source/lifecycle и самостоятельный минимальный пакет. Общий admission storage3/network1/pvs1 сохранён; выделенный SCSI-модуль пока не означает независимую сборку функции.

Приёмка на Rocky9.8 с реальными FC/iSCSI, libvirt и HA Masakari→Ironic+etcd не выполнена. Функция выключена; развёртывания, публикации и commit/push не было.

## Материалы и сохранность

Изменены только5 Python-файлов:2 рабочих и3 тестовых.1952 из1957 Python-файлов сохранены без изменений, включая весь companion os-brick. В двух рабочих модулях AST вне четырёх затронутых тел функций идентичен исходному. Во время финальных регрессий и после них исходники не менялись.

- [Инкрементальный diff](../../work/nova-lun-hotplug/validation/target-fixes-2026-11-25/incremental.patch) относительно checkpoint2174; это не самостоятельная patch series поверх upstream.
- [Manifest, сравнение отказов и результаты](../../work/nova-lun-hotplug/validation/target-fixes-2026-11-25/verification.json).
- [Точные команды и exit codes](../../work/nova-lun-hotplug/validation/task-5e1d2/commands.jsonl).
- [План текущего исправления](../../work/nova-lun-hotplug/docs/superpowers/plans/2026-11-25-lun-target-corrections.md).
- [Предыдущее состояние](STATUS-through-2174.md).

Рабочая папка: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Материалы для чтения: `/Users/dmitry/Desktop/cinder/delivery/lun-hotplug`.
