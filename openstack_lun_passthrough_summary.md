# Аналог VMware Raw Device Mapping в OpenStack Epoxy 2025.1

Дата проверки: **9 ноября 2026 года**. Требование: **предоставить ВМ целый LUN СХД по аналогии с VMware RDM**. Область: Nova + KVM/libvirt, FC/iSCSI, Cinder. Дополнительно проверены локальные исходники Nova PVS и архив Cinder PVS; это не подтверждает состав установленного облака.

**Уточнение требования от 10 ноября 2026 года:** нужно подключать и отключать LUN у уже работающей ВМ без её остановки, с автоматическим добавлением SCSI-контроллера там, где hotplug возможен. Для этого расширенного сценария **доработка Nova нужна**. Подготовлен отдельный [проект реализации](docs/superpowers/specs/2026-11-10-nova-lun-hotplug-design.md); ниже сохранено сравнение с уже существующим базовым сценарием подключения при создании ВМ.

Разработка идёт в отдельной [рабочей копии Nova](work/nova-lun-hotplug), исходные архивы и соседний репозиторий сохранены. Текущие реализованные этапы, результаты тестов и оставшиеся ограничения перечислены в [статусе реализации](delivery/lun-hotplug/STATUS.md). Наличие кода и локальных тестов не означает, что функция уже установлена или испытана в облаке; промежуточный `nova-foundation.patch` не является готовым пакетом hotplug.

## Нужны ли доработки

**Для базового сценария — подключить целый LUN одной ВМ при её создании — разработка нового механизма не нужна.** В Epoxy уже есть путь: LUN СХД → том Cinder → BDM Nova с `device_type=lun` и `disk_bus=scsi` → устройство libvirt `<disk type="block" device="lun">`. Нужны настройка backend, регистрация существующего LUN, правильный запрос создания ВМ и испытания. Это подтверждено документацией, upstream-кодом и проверенными локальными исходниками. [1], [2], [12]

**Полный аналог всех возможностей VMware physical RDM этим не подтверждён.** Объём дополнительных работ зависит от требуемого поведения:

| Требуемый результат | Нужна ли доработка |
|---|---|
| Целый FC/iSCSI LUN одной ВМ при её создании | Новый механизм Nova/Cinder не нужен, если драйвер СХД поддерживает нужный LUN и его импорт. |
| Выбор режима «RDM / LUN passthrough» в интерфейсе | Доработка интерфейса нужна, если он не умеет передавать BDM-параметры. Сам интерфейс в этой проверке не исследовался. |
| Подключение LUN в этом режиме к уже существующей ВМ | Нужна доработка пути подключения Nova и вызывающего клиента/интерфейса. Проверенные API не позволяют выбрать сочетание `device_type=lun`, `disk_bus=scsi` при добавлении тома. |
| LUN, для которого Cinder передаёт размеры блоков | В проверенных локальных версиях Nova отсутствует исправление #2127196. Для этого случая нужен backport исправления генерации XML. |
| Общий LUN для гостевого кластера с SCSI-3 Persistent Reservations | Требуются проверка и, при отсутствии готовой интеграции, доработка PR. Одного `multiattach` недостаточно. |
| Произвольный `/dev/mapper/...` без регистрации в Cinder | Штатный рассмотренный API Nova этого не предоставляет; это отдельное расширение управления устройствами. |

**Вывод для проверенного кода:** базовый механизм уже есть; обнаружен конкретный условный дефект #2127196; подключение в режиме LUN после создания ВМ и PR-кластеризация не входят в подтверждённый базовый сценарий. Проверка исходников не заменяет испытания на СХД.

## Что означает аналогия с VMware RDM

В VMware RDM используется файл отображения, связывающий ВМ с целым LUN. Virtual compatibility mode виртуализирует устройство; physical compatibility mode предоставляет более прямой доступ к его SCSI-возможностям. Эти режимы имеют разные ограничения. [9]

В OpenStack для рассматриваемой задачи выбирается **том Cinder на целом LUN СХД и режим `device_type=lun` в Nova**. Cinder управляет объектом и подключением, Nova хранит привязку к ВМ, os-brick подключает устройство к compute, libvirt/QEMU предоставляет его гостю. Это функциональное сопоставление, а не утверждение о полной эквивалентности VMware physical RDM. [1], [2], [3]

Обычный путь данных:

```text
ВМ → QEMU/libvirt на compute → FC/iSCSI → целый LUN СХД
```

Данные остаются в LUN. Файл QCOW2/VMDK и дополнительный LVM-слой для этой схемы не требуются; `cinder-volume` не является промежуточным узлом обычного ввода-вывода ВМ. Режим `lun` позволяет передавать гостевые SCSI-команды устройству; одна настройка `disk_bus=scsi` при `device_type=disk` не включает этот режим. Для LVM logical volume или отдельного раздела нельзя предполагать ту же SCSI-семантику, что для целого LUN. [2], [3], [6]

## Что сделать в OpenStack

### 1. Настроить backend СХД и доступ compute к SAN

Настроить Cinder backend с FC/iSCSI-драйвером нужной СХД, её пулом и соответствующим volume type. Обеспечить SAN-доступ для compute-узлов, на которых должна работать ВМ. Создание mapping на массиве выполняется в рамках подключения через драйвер; наличие пути `/dev/mapper/...` само по себе не регистрирует LUN в Cinder. [5], [6]

Для существующего VMware LUN подготовить передачу владения: прекратить прежнее использование и выполнить условия импорта драйвера. Например, проверенный Huawei-драйвер не принимает уже предоставленный инициатору LUN. Одновременный доступ старой ВМ и новой ВМ допустим только в отдельно спроектированном сценарии совместного доступа. [11]

### 2. Принять существующий LUN под управление Cinder

Если нужный LUN уже является томом Cinder, импорт не нужен. Иначе используется `manage_existing`; пример команды:

```bash
cinder manage \
  --id-type source-name \
  --name imported-lun \
  --volume-type STORAGE_TYPE \
  'CINDER_HOST@BACKEND#POOL' \
  'LUN_NAME_ON_ARRAY'
```

Значения в верхнем регистре — заполнители. Указать реальный host/backend/pool, подходящий volume type и имя LUN на массиве. Тип идентификатора зависит от драйвера. Операция регистрирует существующий объект без копирования содержимого в новый виртуальный диск, но может менять имя и настройки LUN. Проверить проект-владелец, полученный UUID и переход тома в `available`. [5], [10], [11]

### 3. Создать ВМ с дополнительным LUN

Пример для загрузки ВМ из отдельного Glance-образа и подключения импортированного LUN как дополнительного диска:

```bash
openstack server create \
  --flavor FLAVOR \
  --image IMAGE \
  --network NETWORK \
  --block-device \
'uuid=CINDER_VOLUME_UUID,source_type=volume,destination_type=volume,device_type=lun,disk_bus=scsi,boot_index=-1,delete_on_termination=false' \
  vm-with-lun
```

Для собственного интерфейса или прямого вызова API тот же элемент передаётся в массиве `server.block_device_mapping_v2` запроса создания ВМ:

```json
{
  "source_type": "volume",
  "destination_type": "volume",
  "uuid": "CINDER_VOLUME_UUID",
  "device_type": "lun",
  "disk_bus": "scsi",
  "boot_index": -1,
  "delete_on_termination": false
}
```

`boot_index=-1` исключает LUN из загрузочных устройств. `delete_on_termination=false` сохраняет том при удалении ВМ, но не защищает от отдельного удаления через Cinder. В запросе передаётся UUID тома, а не путь устройства на compute. CLI-параметры описаны в [OpenStackClient 2025.1](https://docs.openstack.org/python-openstackclient/2025.1/cli/command-objects/server.html#server-create). [1]

### 4. Проверить результат на стенде

Проверить XML работающей ВМ через `virsh dumpxml` в окружении libvirt на соответствующем compute. Для нужного диска ожидаются `type="block"`, `device="lun"` и `bus="scsi"`; источник должен соответствовать импортированному LUN. Путь выбирается при подключении; вручную редактировать XML для реализации этой схемы не требуется. [2], [3]

Проверка приёмки базового сценария:

1. Сопоставить UUID тома Cinder с идентификатором/WWID исходного LUN на СХД и устройством compute.
2. Убедиться, что ВМ видит ожидаемую ёмкость и существующие данные; ввод-вывод проверять на выделенном тестовом LUN или копии данных.
3. Проверить перезагрузку и stop/start ВМ с сохранением подключения и данных.
4. На тестовом сценарии подтвердить сохранение тома и LUN после удаления ВМ с `delete_on_termination=false`.
5. Если требование включает миграцию, HA или гостевой кластер, испытать эти операции отдельно; успешное подключение одной ВМ их не доказывает.

## Что подтверждено в локальных исходниках

### Cinder: импорт уже реализован

Проверен [cinder-pvs.zip][11] из текущей папки, SHA-256:

```text
33f643a313024ec6c10fc8267e9d8f2ea1b3ab20997a149b3e20f05e55f7343c
```

Пути в таблице указаны относительно корня `cinder-pvs/` внутри архива.

| Драйвер | Подтверждённый код | Условия и последствия |
|---|---|---|
| Huawei | `cinder/volume/drivers/huawei/huawei_base_driver.py:519–549`: `manage_existing_get_size`, `manage_existing`; `huawei_utils.py:565–573`: поиск по `source-id` или `source-name` | Проверяет состояние LUN, пул, совместимость параметров и другие ограничения. Размер должен быть кратен единице GiB драйвера. |
| Huawei | `cinder/volume/drivers/huawei/huawei_flow.py:1116–1238`: `ManageVolumePreCheckTask`, `ManageLunTask` | Отказывает при `ISADD2LUNGROUP=true` или `EXPOSEDTOINITIATOR=true`. При импорте переименовывает LUN. Импорт не ограничен добавлением строки в БД OpenStack. |
| YADRO TATLIN | `cinder/volume/drivers/yadro/tatlin_common.py:649–686`: `manage_existing`, `manage_existing_get_size` | Использует `source-name`, проверяет принадлежность настроенному пулу, вызывает обновление QoS. |

Наличие этих методов означает, что начинать с разработки нового импорта для данных драйверов не требуется. Успешность импорта конкретного LUN и работа с реальной СХД этим анализом не проверены.

### Nova: режим LUN есть, исправления #2127196 нет

В соседней папке `/Users/dmitry/Desktop/nova` проверены две исходные версии. Четыре относящихся к задаче файла (`nova/virt/libvirt/config.py`, `nova/virt/libvirt/volume/volume.py`, схемы API `servers.py` и `volumes.py`) побайтно сопоставлены с соответствующими архивами.

| Источник | Локальная копия | Результат |
|---|---|---|
| [nova-pvs.zip](inputs/nova-pvs.zip) | `sources/nova-pvs` | BDM создания ВМ содержит `device_type` и `disk_bus`; LUN-режим есть; исправления #2127196 нет; API добавления тома не принимает эти параметры. |
| [nova-pvs_19.10.tar.gz][12] | `work/placement-rules-20261020/baselines/nova`, commit `fab4aa5258919dc40dc08a003fc5bbfeb884c179` | LUN-режим есть; исправления #2127196 нет. Схема API 2.107 добавляет `device_type`, но допускает только `disk` и `cdrom`; `lun` и выбор `disk_bus` для добавления тома не предоставлены. |

Идентификаторы архивов SHA-256:

```text
nova-pvs.zip:          5e20485c94a525a758141bf1d2dadfd78c88c9166fac704e8e18346f207957a7
nova-pvs_19.10.tar.gz: f1dffd0190a8e4c9b482ce08ffc5c207bb9e1a4b2d8d35ddd9aa42d21c1f0176
```

Ключевые места в копии `work/placement-rules-20261020/baselines/nova`:

- `nova/virt/libvirt/blockinfo.py:106`: `lun` входит в поддерживаемые типы устройств.
- `nova/api/openstack/compute/schemas/servers.py:73–80`: параметры BDM `device_type`, `disk_bus` при создании ВМ.
- `nova/virt/libvirt/volume/volume.py:43–62`: перенос типа устройства, шины и размеров блоков в конфигурацию диска.
- `nova/virt/libvirt/config.py:1377–1388`: генерация `<blockio>` без исключения для LUN.
- `nova/api/openstack/compute/schemas/volumes.py:65–103`: ограничения API добавления тома.
- `nova/tests/unit/virt/libvirt/test_config.py:1140`: тест формирования `device="lun"`. Наличие теста проверено чтением; тест в рамках этой работы не запускался.

Локальный архив PVS с найденной схемой API 2.107 не следует автоматически отождествлять с неизменённым upstream Epoxy. Эти результаты относятся к указанным исходникам, а не к неизвестному установленному контейнеру Nova.

## Какое исправление Nova может потребоваться

Ошибка **#2127196** возникает, когда Cinder возвращает `logical_block_size` или `physical_block_size`: старый код добавляет `<blockio>` для LUN, хотя QEMU `scsi-block` не поддерживает соответствующие свойства. Возможный результат — отказ запуска ВМ:

```text
Property 'scsi-block.physical_block_size' not found
```

Upstream-исправление опубликовано в **2026.1 Gazpacho**: `<blockio>` не формируется для `device="lun"`. Для проверенных локальных версий требуется backport этого исправления, если нужен сценарий с передачей размеров блоков. Менять механизм регистрации LUN в Cinder для устранения этой ошибки не требуется. [8], [12]

В файлах драйверов Huawei и YADRO текущего `cinder-pvs.zip` поля `logical_block_size` и `physical_block_size` не найдены. Поэтому отсутствие исправления в Nova **не доказывает, что базовый сценарий с этими драйверами обязательно упадёт**. Окончательное решение для установленного облака требует сопоставления фактической версии Nova и возвращаемого `connection_info`. Для продуктовой поддержки разных backend разумно включить backport и проверить отдельно обычный диск и LUN. [11], [12]

## Ограничения, которые нельзя скрывать за названием RDM

- **Добавление к существующей ВМ.** В upstream Epoxy обычный `server add volume` не предоставляет выбора LUN-режима. Более новая локальная схема PVS с `device_type` также не разрешает `lun`. Для такого сценария нужны изменения API, прохождения параметров до BDM/libvirt и клиента, а не только новое поле интерфейса. [7], [12]
- **Жизненный цикл.** Удаление тома Cinder может удалить сам LUN. Для снятия с управления с сохранением объекта предусмотрена операция `unmanage`, поддержку и поведение которой нужно проверить у выбранного драйвера. Снятие управления и удаление тома — разные операции. [5]
- **SCSI-3 PR и общий диск.** `device="lun"` и Cinder multiattach не подтверждают готовность гостевого кластера. Для PR QEMU предоставляет механизм `qemu-pr-helper`; при multipath требуется корректное взаимодействие с `multipathd`. Нужно проверить поддержку backend, генерацию конфигурации, права/сокет helper, гостевые PR-операции и восстановление после отказов. В рассмотренных `config.py`, `driver.py` и `volume/` локального Nova явных элементов `reservations` или настройки PR helper не найдено; внешняя интеграция развёртывания не исследовалась. [3], [4], [12]
- **Произвольный host path.** `device_name`/`--device` задаёт имя устройства в госте, а не источник на гипервизоре. Рассмотренный путь Nova использует UUID тома Cinder. [1], [7]

## Формулировка результата для требования

> Для предоставления целого LUN СХД виртуальной машине по аналогии с VMware RDM используется штатная связка Cinder и Nova/KVM/libvirt с `device_type=lun`, `disk_bus=scsi`. Базовый сценарий подключения при создании ВМ не требует разработки нового механизма. В проверенных исходниках Nova отсутствует исправление #2127196 для LUN с передаваемыми размерами блоков; этот случай требует backport. Подключение в режиме LUN к существующей ВМ и полная эквивалентность physical RDM, включая SCSI-3 PR, требуют отдельной реализации или подтверждения. Выполнение требования на целевой конфигурации устанавливается испытаниями.

Исходное сравнение от 9 ноября основано на документации и чтении исходников. После уточнения требования начата доработка отдельной рабочей копии Nova; её актуальный объём и проверки приведены в [статусе реализации](delivery/lun-hotplug/STATUS.md). Исходные архивы и соседние репозитории не изменялись; импорт, запуск ВМ, миграции и испытания реальной СХД не выполнялись.

## Источники

1. [Nova 2025.1 — Block Device Mapping][1].
2. Nova 31.0.0: [драйвер томов][2], [FC-подключение](https://github.com/openstack/nova/blob/31.0.0/nova/virt/libvirt/volume/fibrechannel.py), [тест конфигурации LUN](https://github.com/openstack/nova/blob/31.0.0/nova/tests/unit/virt/libvirt/test_config.py).
3. [libvirt — Domain XML: `disk`, `device=lun`][3].
4. [QEMU — Persistent reservation managers][4].
5. [Cinder — Manage/Unmanage Support][5].
6. [Cinder 2025.1 — Manage volumes][6].
7. [Nova 31.0.0 — схема API подключения тома][7]; [OpenStackClient 2025.1 — команды server](https://docs.openstack.org/python-openstackclient/2025.1/cli/command-objects/server.html).
8. [Nova 2026.1 — Release notes, bug #2127196][8]; [исправление `c8d34ed3`](https://github.com/openstack/nova/commit/c8d34ed3dc1ffc174ee56d3ca55e922afd75f619).
9. [VMware — Physical и Virtual compatibility RDM][9].
10. [Cinderclient 2025.1 — `cinder manage`][10].
11. Локальный [cinder-pvs.zip][11]: пути, строки и SHA-256 приведены выше.
12. Локальные [nova-pvs.zip](inputs/nova-pvs.zip) и [nova-pvs_19.10.tar.gz][12]: копии, строки и SHA-256 приведены выше.

[1]: https://docs.openstack.org/nova/2025.1/user/block-device-mapping.html
[2]: https://github.com/openstack/nova/blob/31.0.0/nova/virt/libvirt/volume/volume.py
[3]: https://libvirt.org/formatdomain.html#hard-drives-floppy-disks-cdroms
[4]: https://www.qemu.org/docs/master/system/pr-manager.html
[5]: https://docs.openstack.org/cinder/latest/contributor/drivers.html#manage-unmanage-support
[6]: https://docs.openstack.org/cinder/2025.1/admin/manage-volumes.html
[7]: https://github.com/openstack/nova/blob/31.0.0/nova/api/openstack/compute/schemas/volumes.py
[8]: https://docs.openstack.org/releasenotes/nova/2026.1.html
[9]: https://knowledge.broadcom.com/external/article/323064
[10]: https://docs.openstack.org/python-cinderclient/2025.1/cli/details.html#cinder-manage
[11]: cinder-pvs.zip
[12]: ../nova/nova-pvs_19.10.tar.gz
