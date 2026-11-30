# Проверки запуска LUN: 19 отказов устранены

25.11.2026, checkpoint2193. Продолжение [исправлений target/adoption](TARGET-FIXES-2026-11-25.md).

Все 19 отказов дополнительной выборки устранены. После разбора потребовались изменения только в четырёх тестовых файлах. Рабочий код Nova и companion os-brick не менялся; ограничения доступа, версии, обработка неопределённых результатов и выключенные по умолчанию функции сохранены.

## Причины и изменения

| Группа | Причина | Исправление проверки |
|---|---|---|
| 3 проверки boot policy | Ожидали правила управляемой LUN-топологии на обычной ВМ без такой топологии. `local_power.capture` намеренно применяет эти правила только к управляемому состоянию | Перенесены в отдельную fixture, которая сначала выполняет успешный attach через настоящий LUN executor и получает опубликованную топологию. Отдельная новая проверка сохраняет обычное поведение ВМ без LUN |
| 1 проверка readiness | Действующий integer-ответ `2` был включён в список недопустимых | Проверяются отказы для старых/будущих значений и неверных типов; новый положительный тест проходит настоящий admission и handoff журнала при ответе2 |
| 3 проверки версий | Ожидали старые OVO/Service/RPC либо пытались сохранить Service80 через OVO, который запрещает downgrade | Expectations соответствуют OVO1.21, глобальному Service83 и compute RPC6.14. Независимый local-power/target/guest-plan service floor82 сохранён. Старый service задаётся внешней DB fixture; его admission по-прежнему отклоняется. OVO1.18/1.19/1.20 проверяются на отказ |
| 8 смешанных восстановлений | После разделения транспорта ordinary FC/iSCSI использовал настоящий os-brick connect вместо прежнего общего тестового peer. FC доходил до запрещённого sysfs; iSCSI с пустым ответом fake executor повторял discovery до timeout, после чего guard запрещал cleanup | Подменяется только тело родительского `connect_volume(self, connection_properties)` с исходной сигнатурой. Owned wrapper, SQL, Cinder binding, encryption и запись результата остаются настоящими. Проверяются единственный ordinary connect, volume UUID и FC WWN/iSCSI portal+IQN |
| 4 initial-startup сценария | Подмена оставалась на старом mixed factory, хотя LUN уже использует выделенный SCSI factory | Подмена перенесена на `scsi_transport.volume_driver`; выполняются реальные HTTP/conductor/attach publication и missing-domain startup с fake native peer |

Проверки boot policy не удалены и не заменены безусловным успехом. В новом управляемом сценарии изменение volume UUID, device name или BDM UUID отклоняется до изменения task/generation; замена только attachment сохраняет frontend и текущую привязку. Явная пустая policy отличается от отсутствующей. После fixture-attach сами проверки admission не вызывают native effects. Для обычной ВМ отдельный тест подтверждает отсутствие управляемой policy.

## Доказательства

| Evidence | Набор | Результат |
|---|---|---|
| [2187](../../work/nova-lun-hotplug/validation/task-5e1d2/2187.log) | Точные 19 методов до изменений | 4 failures + 15 errors, воспроизведены |
| [2189](../../work/nova-lun-hotplug/validation/task-5e1d2/2189.log) | Startup и 6 собственных initial-startup методов | **60/60**,22.965s |
| [2190](../../work/nova-lun-hotplug/validation/task-5e1d2/2190.log) | Local-power и local-start | **45/45**,4.716s |
| [2191](../../work/nova-lun-hotplug/validation/task-5e1d2/2191.log) | Финальный startup/local-power/local-start/initial-startup плюс target/adoption | **213/213**,67.222s:105 проверок запуска +108 target/adoption |
| [2192](../../work/nova-lun-hotplug/validation/task-5e1d2/2192.log) | Ядро LUN, API, coordinator, DB/objects, libvirt,17 Cinder checks и SCSI boundaries | **494/494**,97.936s |
| [2193](../../work/nova-lun-hotplug/validation/task-5e1d2/2193.log) | Compile, flake8 F/E9/W6, scoped diff, hashes, сохранность и соответствие тестов | Успешно |

Промежуточный2188:44 из45 прошли; новый положительный readiness-тест использовал неверное имя поля handoff `next_host`. Исправлено на фактическое `to_host`, дополнительно проверяются `to_role` и `next_step`. Рабочий код для этого не менялся. Финальный2191 выполнен после всех уточнений fixtures и assertions.

Исходные103 метода четырёх файлов сохранены:3 перенесены в fixture управляемой ВМ, остальные остаются на прежних местах. Добавлено2 метода. Отдельный проверяющий скрипт сопоставляет каждый из19 исходных отказов с прошедшим методом в2191. Выборка initial-startup включает только6 методов, объявленных в классе, без унаследованного общего LibvirtConnTestCase.

Это локальные проверки с временной SQL БД, настоящим кодом Nova/объектов/conductor и имитацией native peers. В2191 используется существующая синхронная подмена tpool; асинхронное планирование libvirt этим не подтверждается. Реальные FC/iSCSI/SAN, libvirt, команды облака и аппаратное I/O не выполнялись. Прежние ordinary432/CLI37 на этом шаге не запускались повторно; они остаются результатами предыдущего checkpoint2186, а не новыми проверками.

## Состав и следующий шаг

1953 из1957 Python-файлов сохранены побайтово; изменены только4 файла тестов. Ни один рабочий модуль, включая весь companion, не изменён. После фиксации исходников перед2191/2192 изменений тестов и кода нет.

- [Инкрементальный diff относительно2186](../../work/nova-lun-hotplug/validation/startup-fixes-2026-11-25/incremental.patch).
- [Manifest, результаты и соответствие старых/новых тестов](../../work/nova-lun-hotplug/validation/startup-fixes-2026-11-25/verification.json).
- [Воспроизводимая ограниченная выборка](../../work/nova-lun-hotplug/validation/startup-fixes-2026-11-25/run-suite.py).
- [Команды и exit codes](../../work/nova-lun-hotplug/validation/task-5e1d2/commands.jsonl).
- [План исправления проверок](../../work/nova-lun-hotplug/docs/superpowers/plans/2026-11-25-lun-startup-corrections.md).

Следующий этап — воспроизводимый минимальный комплект изменений для исходного горячего FC/iSCSI attach→I/O→detach: точная база, необходимые зависимости и проверка применения в чистой копии. Общий admission storage3/network1/pvs1 пока сохранён; безопасно исключать его только по доказанному составу зависимостей. Новые NFS/RBD/backend-возможности не добавлялись.

Самостоятельная сборка комплекта, стендовый сценарий на Rocky9.8 и приёмка миграции/HA Masakari→Ironic+etcd ещё не выполнены. Эти707 выполнений тестов не означают готовность всей ветки к эксплуатации. Функция выключена; commit/push/deploy не выполнялись.

Рабочая папка: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Папка отчётов: `/Users/dmitry/Desktop/cinder/delivery/lun-hotplug`.
