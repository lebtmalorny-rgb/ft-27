# Горячее подключение целого LUN к ВМ OpenStack

Цель проекта — подключать и отключать целый FC/iSCSI LUN через Cinder у **уже работающей виртуальной машины**, с автоматическим добавлением virtio-scsi контроллера, когда это поддерживает её конфигурация. Контроллер после отключения последнего LUN сохраняется для повторного использования. Основа сценария — аналог нужной части VMware RDM; полная эквивалентность physical RDM и гостевые кластеры с SCSI-3 PR не входят в первую версию.

Здесь опубликован весь доступный комплект проекта: исходники Nova и os-brick, шесть упорядоченных патчей, базовые архивы, три wheel, клиент, firmware observer, исследования, проектные решения, история локальных проверок и материалы реального AIO-стенда.

**Состояние на 30.11.2026:** AIO развёрнута; обычный iSCSI attach → I/O → detach проверен 27 ноября без перезапуска гостя. **Сама managed-LUN доработка ещё не прошла реальную приёмку:** её загрузку в штатном Epoxy блокирует отсутствующий PVS-пакет `storage_client>=1.3`. Feature gates выключены. Публикация не является готовым эксплуатационным выпуском.

## С чего начать

| Материал | Назначение |
|---|---|
| [Текущий статус](delivery/lun-hotplug/STATUS.md) | Что подтверждено и что осталось |
| [Исходное исследование LUN](openstack_lun_passthrough_summary.md) | Возможности Nova/Cinder, ограничения и исходные выводы |
| [Исследование хранения и мониторинга](openstack_epoxy_storage_monitoring.md) | Сопутствующие материалы OpenStack Epoxy |
| [Проект доработки](docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md) | Целевой сценарий, API, топология и восстановление |
| [Описание воспроизводимого пакета](delivery/lun-hotplug/PACKAGE-2026-11-25.md) | Состав checkpoint2193, проверки и границы применения |
| [Инструкция восстановления и сборки](delivery/lun-hotplug/lun-hotplug-2193/README.ru.md) | Проверка хэшей, применение патчей и сборка wheel |
| [Результат AIO](delivery/lun-hotplug/AIO-CHECK-2026-11-27.md) | Реальный iSCSI-тест и отказ загрузки кандидата |
| [Доступ к AIO](lab/lun-aio-20261127/README.md) | Адреса, SSH/Horizon и расположение локальных настроек |
| [Проверка основной os1](delivery/lun-hotplug/PROXMOX-CHECK-2026-11-27.md) | Предыдущая попытка, неисправности и границы действий |
| [Аудит объёма изменений](delivery/lun-hotplug/SCOPE-AUDIT-2026-11-25.md) | Связанные изменения и выделение LUN-составляющей |

Исторические отчёты описывают состояние на свою дату. Актуальное ограничение совместимости приведено выше и в `STATUS.md`; старые успешные unit-логи не означают успешной проверки на СХД.

## Исходники и патчи

| Компонент | Состав |
|---|---|
| [Nova](work/nova-lun-hotplug/) | Полный снимок рабочего дерева, включая незакоммиченные и новые файлы; база PVS19.10 `fab4aa5258919dc40dc08a003fc5bbfeb884c179` |
| [os-brick](work/os-brick-lun-connector/) | Полный снимок с изменениями connector helpers; база `eb1854e64363ebf9f6e435b3702182c693b7bf5a` |
| [Nova001](delivery/lun-hotplug/lun-hotplug-2193/patches/nova/001-required-shared-admission-and-compatibility.patch) | Общий admission и совместимость, 188 изменённых путей |
| [Nova002](delivery/lun-hotplug/lun-hotplug-2193/patches/nova/002-lun-runtime.patch) | LUN runtime, топология и lifecycle, 43 пути |
| [Nova003](delivery/lun-hotplug/lun-hotplug-2193/patches/nova/003-client-and-observer.patch) | Клиент и observer, 17 путей |
| [Nova004](delivery/lun-hotplug/lun-hotplug-2193/patches/nova/004-tests-and-guides.patch) | Тесты и руководства, 161 путь |
| [os-brick001](delivery/lun-hotplug/lun-hotplug-2193/patches/os-brick/001-required-connector-helpers.patch) | Connector helpers, 11 путей |
| [os-brick002](delivery/lun-hotplug/lun-hotplug-2193/patches/os-brick/002-tests.patch) | Тесты helpers, 12 путей |

Итого 409 изменённых путей Nova и 23 os-brick. Общие зависимости storage3/network1/pvs1 остаются обязательными: промежуточные патчи серии не предназначены для самостоятельного включения. Полный перечень — [COMPOSITION.tsv](delivery/lun-hotplug/lun-hotplug-2193/COMPOSITION.tsv).

В [wheels/](delivery/lun-hotplug/lun-hotplug-2193/wheels/) находятся Nova `0.0.0.dev2193`, os-brick `6.11.1` и клиент `0.1.0`. Это проверяемые кандидаты, не готовый контейнер. Версии четырёх закреплённых зависимостей: os-brick6.11.1, keystoneauth1 5.10.0, oslo.concurrency7.1.0, python-cinderclient9.7.0.

Оригинальные входные архивы: [Cinder PVS](cinder-pvs.zip) и [Nova PVS](inputs/nova-pvs.zip). Точные базы для восстановления checkpoint2193 дополнительно находятся внутри пакета. Лицензии и исходные copyright notices сохранены в исходниках и архивах.

## Как проверить и восстановить пакет

Нужны Python3.9+ и Git. Эти команды только проверяют и восстанавливают исходники; они не устанавливают Nova, не меняют БД и не запускают сервисы:

```sh
git clone https://github.com/lebtmalorny-rgb/ft-27.git
cd ft-27
python3 delivery/lun-hotplug/lun-hotplug-2193/apply.py
python3 delivery/lun-hotplug/lun-hotplug-2193/apply.py "$PWD/sources-restored"
```

Каталог `sources-restored` должен отсутствовать. Скрипт проверяет пакет, применяет серии и сверяет итоговое дерево с manifest. Подробности сборки и повторения выборок тестов — в инструкции комплекта.

Архив [lun-hotplug-2193.tar.gz](delivery/lun-hotplug/lun-hotplug-2193.tar.gz) сохранён без изменений:

```text
3ffe292c11d389fe672095cc36cd6c2f4353717665bf84a3d02886dd1352d61b
```

## Что проверено

| Проверка | Подтверждённый результат |
|---|---|
| Локальные выборки на восстановленных исходниках | 494 core + 213 lifecycle + 141 os-brick + 37 client = 885 успешных выполнений; не полный прогон ветки |
| Архив и wheel | Чистое восстановление, manifest/SHA256, сверка runtime-файлов и данных миграций |
| AIO Rocky9.8 / Epoxy | Развёрнут Kolla20.6.0, Nova/Cinder/Neutron и etcd проверены через API; Horizon HTTP200 |
| Обычный iSCSI на AIO | Новый том1ГиБ, запись/чтение8МиБ с совпадающей SHA256, detach; boot ID гостя и PID QEMU сохранились |
| Штатный compute-образ | Nova31.3.2.dev3 / Service68 импортируется успешно |
| Кандидат в этом образе | 1961 Python-файл проходит синтаксическую проверку; compute manager и LUN executor не импортируются без `storage_client>=1.3` |
| Managed-LUN, hot-add SCSI, FC, migration, HA | Реальная приёмка не завершена |

Обычный тест использовал LVM/iSCSI и диск `vdb` на шине virtio. Он проверяет инфраструктуру AIO, **не подтверждает целевой SAN/whole-LUN режим и добавление SCSI-контроллера**. Отсутствие перезапуска не является измерением задержек I/O или непрерывности приложения. Состояние стенда приведено по проверкам 27.11.2026; публикация 30 ноября не выполняла повторный опрос или переустановку облака.

Точная информация: [результат I/O](lab/lun-aio-20261127/smoke-state.json), [health](lab/lun-aio-20261127/health.json), [кандидат](lab/lun-aio-20261127/qualification/candidate.json), [проверка свидетельств](lab/lun-aio-20261127/verification.json), [локальная validation](work/nova-lun-hotplug/validation/). История ревью и промежуточных решений сохранена в [`.superpowers/sdd/`](work/nova-lun-hotplug/.superpowers/sdd/).

## Что требуется дальше

1. Подготовить совместимый с Epoxy пакет: разрешить реальную зависимость PVS `storage_client` и проверить различия сервисных версий Nova68/83, API и миграций БД. Runtime-заглушка не заменяет эту работу.
2. Квалифицировать целевое SCSI/SAN окружение и выполнить именно managed-LUN attach → guest I/O → detach, включая добавление контроллера при его отсутствии и проверку обычных операций Nova.
3. Проверить повторные запросы, перезапуски сервисов, потерю координатора и восстановление незавершённых операций.
4. На подходящем многоузловом стенде проверить FC, миграцию и HA через Masakari → Ironic + etcd, включая прекращение I/O старого compute до восстановления.

Контракт API описан в [руководстве LUN](work/nova-lun-hotplug/doc/source/user/lun-hotplug.rst), команды — в [клиенте](work/nova-lun-hotplug/tools/lun-hotplug-client/README.md). Локальная микроверсия2.108 относится к PVS-расширению и не означает наличия функции в штатном upstream Epoxy.

## Состав публикации

Публикация — отдельный снимок; рабочие деревья и неизменяемый пакет сохранены. В Git не включены `.private`, реальные SSH-ключи AIO, пароли Kolla, виртуальные окружения, кэши, индексы инструментов и вложенные `.git`. Штатные публичные тестовые ключи и фиктивные учётные данные из исходников OpenStack оставлены как fixtures. Адреса и скрипты `lab/` относятся к конкретному изолированному стенду, а не к универсальному unattended installer; одноразовые скрипты нельзя запускать повторно без проверки их маркеров и существующих ресурсов.

Метаданные, исключения и изменения ссылок: [PUBLICATION.json](PUBLICATION.json). Индекс файлов: [SOURCE_INDEX.tsv](SOURCE_INDEX.tsv). Хэши содержимого: [SHA256SUMS](SHA256SUMS). Результат проверок публикации: [VERIFICATION.json](VERIFICATION.json).
