# Выделение транспорта FC/iSCSI для LUN

Дата:25.11.2026, checkpoint2174. Продолжение [исправлений ядра](CORE-FIXES-2026-11-25.md) и [аудита границ](SCOPE-AUDIT-2026-11-25.md).

LUN native adapter теперь использует отдельный модуль [scsi_transport.py](../../work/nova-lun-hotplug/nova/virt/libvirt/scsi_transport.py). Общий factory, совмещающий FC/iSCSI, NFS, NVMe и encryption, больше не является его точкой подключения. Вынесены квалификация FC/iSCSI, read-only connector identity, owned native executor, работа с multipath workers и проверяемое отключение устройств.

## Что изменилось

| Часть | Результат |
|---|---|
| `scsi_transport.py` | Выбирает только FC/iSCSI; сохраняет invocation ownership, однократные команды, worker settlement и доказательство отсутствия устройств перед завершением disconnect |
| `storage_adapters.py` | Обычные операции используют общий SCSI-код через отдельные subclasses. Здесь остались incoming-call bindings и обработка encrypted/plain publications; NFS/NVMe branches сохранены |
| `storage_dependencies.py` | Изолирован существующий список фиксированных версий зависимостей и его проверка. Список и алгоритм не менялись |
| LUN adapter и два метода libvirt driver | LUN readiness, adoption inventory, target preflight, connector observation и connect/disconnect обращаются к SCSI-модулю |
| Тестовые границы | Stubs перенесены на новый factory; добавлены проверки отделения транспортов и сохранения отказов для неподдерживаемых профилей |

Core factory не принимает NFS/RBD/NVMe, encrypted connection data, plain-crypto publication или ordinary incoming binding. Обычный factory сохраняет собственную проверку этих bindings и прежние encryption hooks. Перенос не создаёт способ обойти dispatch/ownership или автоматически повторить неопределённый вызов.

Квалификация непосредственно LUN-транспорта больше не проверяет сигнатуры LUKS. **Общий admission storage3/network1/pvs1 остаётся обязательным в текущей ветке**, включая его прежние проверки. Это сохраняет защиту от параллельных обычных операций. Поэтому независимость native-транспорта ещё не означает независимую сборку всей LUN-функции или возможность включить её при несовместимом общем storage-контракте.

## Свежие проверки

| Evidence | Проверка | Результат |
|---|---|---|
| [2164](../../work/nova-lun-hotplug/validation/task-5e1d2/2164.log) | До переноса: запрет ordinary engine import и drift LUKS-сигнатуры | Оба новых теста падают на исходном смешанном пути |
| [2165](../../work/nova-lun-hotplug/validation/task-5e1d2/2165.log) | Первичная проверка owned transport и connector observation | 33/33; до расширения новых проверок на detach/iSCSI |
| [2166](../../work/nova-lun-hotplug/validation/task-5e1d2/2166.log) | Обычные device mutations, libvirt adapter, crypto и границы SCSI | **432/432** |
| [2171](../../work/nova-lun-hotplug/validation/task-5e1d2/2171.log) | Финальные LUN API/coordinator/DB/objects/libvirt/native identity, Cinder и границы нового транспорта | **494/494**, 102.253s |
| [2172](../../work/nova-lun-hotplug/validation/task-5e1d2/2172.log) | CLI/client | **37/37** |
| [2174](../../work/nova-lun-hotplug/validation/task-5e1d2/2174.log) | Compile, flake8 F/E9/W6, diff, source freeze, сравнение перенесённых методов и старых сбоев | Успешно |

В432 и494 есть пересечение трёх boundary tests; эти числа не следует суммировать как уникальные проверки. В494 входят17 Cinder checks. Восемь новых тестов проверяют FC и iSCSI attach/detach с запретом ordinary-engine imports, независимость native readiness от LUKS-сигнатур при сохранении отказа общего readiness, использование SCSI reader/target capability и запрет неподдерживаемых transport/crypto/binding профилей.

Промежуточные2167/2168 выявили оставшийся stub старого factory в трёх native-adapter тестах и ошибочный тип `device_types` в новой target-capability fixture (нужен set). Исправлены тестовые границы; runtime guard не ослаблялся. Финальная494 выборка выполнена после этих изменений.

Все внешние эффекты в тестах заменены: не выполнялись реальные mount/umount, iSCSI/FC/SAN, libvirt или команды облака. Используются установленный код коннекторов, temporary SQLite и симулированные syscall/daemon peers. Это не Rocky9.8 или аппаратная приёмка.

## Открытые проблемы target/adoption

Дополнительная выборка дала **97 прошедших и10 упавших из107**. Чтобы проверить происхождение, те же тесты запущены с исходными модулями до переноса через read-only import overlay; рабочие исходники не откатывались.

- [2169: до переноса](../../work/nova-lun-hotplug/validation/task-5e1d2/2169.log):1failure+9errors.
- [2170: после переноса](../../work/nova-lun-hotplug/validation/task-5e1d2/2170.log): те же10 методов и те же сообщения исключений.

Среди них ожидание OVO1.20 при текущей1.21; семь `DBNotAllowed` в adoption-тестах; отказ ownership в offloaded target path; `TargetInvocation` без `snapshot` в существующем `driver_for_attach`. Последний — отдельный открытый дефект target-интеграции, его нельзя списать на перенос factory или назвать исправленным. Остальные причины в рамках этого этапа не исправлялись.

Сравнение подтверждает отсутствие новых отказов в этой выборке, но не её готовность. Принятые lifecycle/migration/HA требования остаются обязательными; общая ветка не объявляется полностью зелёной.

## Сохранность и материалы

Изменены8 существующих Python-файлов и добавлены3: два рабочих модуля и один модуль тестов.1946 ранее существовавших Python-файлов сохранены, включая весь companion os-brick. После финального source freeze изменений исходников/тестов нет. Семь перенесённых функций/классов и алгоритм проверки версий совпадают с прежними AST; encryption/ordinary extensions проверены отдельной регрессией.

- [Инкрементальный diff11 файлов](../../work/nova-lun-hotplug/validation/scsi-extraction-2026-11-25/incremental.patch) — относительно checkpoint2163, не самостоятельный пакет поверх upstream/base.
- [Manifest, static checks и точный список10 открытых сбоев](../../work/nova-lun-hotplug/validation/scsi-extraction-2026-11-25/verification.json).
- [План выделения](../../work/nova-lun-hotplug/docs/superpowers/plans/2026-11-25-lun-scsi-extraction.md).
- [Точные команды и exit codes](../../work/nova-lun-hotplug/validation/task-5e1d2/commands.jsonl).

Предыдущий аудит и его composition manifest описывают состояние до выделения SCSI-модуля. Следующая граница работы — оставшиеся admission/source/lifecycle зависимости и сборка минимального пакета для исходного attach → I/O → detach. Новые backend-профили не разрабатывались. Функция выключена; commit/push/deploy и стендовая проверка не выполнялись.
