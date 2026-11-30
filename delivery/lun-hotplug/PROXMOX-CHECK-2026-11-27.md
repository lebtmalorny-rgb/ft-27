# Проверка LUN hotplug на основном os1 в Proxmox — 27.11.2026

**До attach→I/O→detach проверка не дошла.** На выбранном пользователем основном `os1` воспроизведён отказ загрузки кандидата в реальном образе Rocky, а исходный OpenStack не прошёл проверку готовности. Рабочие Nova/Cinder не заменялись, миграции БД и включение LUN-функции не выполнялись.

## Стенд и выполненные действия

Proxmox `192.168.10.7`, PVE8.3.5, kernel6.8.12-9-pve. Запущены ранее выключенные ВМ выбранного кластера:

| VMID | Узел | IP |
|---|---|---|
| 148 | os1-ctrl-01 | 192.168.10.70 |
| 143 | os1-ctrl-02 | 192.168.10.71 |
| 128 | os1-ctrl-03 | 192.168.10.72 |
| 149 | os1-compute-01 | 192.168.10.73 |
| 107 | os1-compute-02 | 192.168.10.74 |

Все пять ВМ оставлены включёнными. Другие ВМ не останавливались и не перенастраивались. Запуск ВМ не означает готовности сервисов OpenStack.

На первом контроллере подтверждены Rocky9.8 и Kolla2025.1 Rocky9. В контейнере Nova — Python3.9.25, Nova31.3.2.dev3, Service68, максимум API2.100. Для проверки использован установленный образ `quay.io/openstack.kolla/nova-api:2025.1-rocky-9`, image ID:

```text
sha256:8b94aed7f7ed2c2a2b79f74b78802c3ef6ec23e0ed48b8f3b48dcd4f5168fef9
```

В `/var/tmp/lun-hotplug-2193-check-20261127/` на первом контроллере переданы три ранее собранных wheel и диагностические скрипты. SHA256 wheel на узле совпали с исходным комплектом. Две проверки запущены в одноразовых контейнерах из этого образа: без сети, без capabilities, с read-only root и read-only каталогом передачи. Кандидат распаковывался только в `/tmp` одноразового контейнера. Контейнеры удалились после завершения; файлы передачи оставлены для воспроизведения. Секреты облака не копировались.

## Результат проверки Python-среды

| Проверка | Результат |
|---|---|
| Импорты штатной Nova из исходного образа | Успешно, exit0 |
| Синтаксис Python-файлов кандидата на Python3.9 | 1961 файл, ошибок нет |
| Закреплённые зависимости | Совпали: os-brick6.11.1, keystoneauth1 5.10.0, oslo.concurrency7.1.0, python-cinderclient9.7.0 |
| Кандидат: версия, objects, API, conductor, storage dependency qualifier | Импортируются |
| Кандидат: compute manager и LUN executor | **Отказ, exit1: `ModuleNotFoundError: No module named 'storage_client'`** |
| Требования wheel Nova | Не установлена `storage_client>=1.3` |

Цепочка отказа: `compute.manager → compute.lun_hotplug → virt.libvirt.driver → volume.sbd → storage_client`. Это зависимость исходной PVS-базы, явно записанная в `requirements.txt`. В стандартном образе Epoxy её нет. В прежнем локальном unit runner для неё предусмотрена явно обозначенная тестовая заглушка; в этой проверке заглушки не использовались. Поэтому локальные 885 выполнений тестов не доказывали загрузку данного wheel в штатном Kolla-контейнере.

Кандидат имеет Service83 и локальный API2.108. Проверка не разрешает подменить один `nova-compute` среди штатных сервисов: перенос и схема обновления контроллеров/compute/БД должны быть квалифицированы отдельно. Проверен именно API-образ на контроллере; образ nova-compute и его native окружение пока не проверены.

Журналы: [штатный образ](../../work/nova-lun-hotplug/validation/proxmox-2026-11-27/baseline-container.json), [кандидат](../../work/nova-lun-hotplug/validation/proxmox-2026-11-27/candidate-container.json), [скрипт](../../work/nova-lun-hotplug/validation/proxmox-2026-11-27/probe-container.py).

## Блокеры исходного кластера

1. **Galera не сформировала Primary-компонент.** На контроллерах зафиксированы `NON_PRIM`, `No nodes coming from primary view, primary view is not possible`; healthcheck первого узла: `Galera cluster node is not synced`. VIP Nova `192.168.10.90:8774` отвечает HTTP503, локальный healthcheck Nova — HTTP500. Cinder volume завершился с ошибкой подключения через ProxySQL: `Max connect timeout reached while reaching hostgroup 0`. Это состояние штатных сервисов, до установки нашего кода. Принудительный bootstrap БД не выполнялся. Значение `safe_to_bootstrap=1` на первом узле при `seqno=-1` само по себе не заменяет проверку сохранённых позиций всех узлов перед восстановлением.
2. **Нет настроенного backend для whole LUN.** На проверенном Cinder volume включён только `nfs-1`, драйвер `cinder.volume.drivers.nfs.NfsDriver`. Для приёмки нужен отдельный тестовый iSCSI/FC backend; существующий NFS не заменяет этот сценарий.
3. **SSH-идентичность compute не подтверждена.** Ключи `.73` и `.74` отличаются от локального `known_hosts`. StrictHostKeyChecking оставлен включённым; глобальный known_hosts не менялся. Попытка получить публичный ключ через доверенный Proxmox QEMU Guest Agent показала, что `guest-exec` отключён. Нужна независимая сверка через консоль Proxmox либо другой доверенный канал; проверки compute по SSH не состоялись.

[Состояние и отредактированные журналы первого контроллера](../../work/nova-lun-hotplug/validation/proxmox-2026-11-27/controller-01-health.json) · [второго](../../work/nova-lun-hotplug/validation/proxmox-2026-11-27/controller-02-health.json) · [HTTP-проверка VIP](../../work/nova-lun-hotplug/validation/proxmox-2026-11-27/nova-api-http.json).

## Следующий конкретный этап

Восстановить штатную работоспособность Galera/OpenStack после проверки сохранённых позиций и резервного копирования; подтвердить ключи compute. Параллельно получить совместимый vendor `storage_client` из доверенного PVS-комплекта либо выполнить отдельную адаптацию пакета к стандартному Epoxy. Затем добавить изолированный тестовый iSCSI backend, квалифицировать образ nova-compute и схему обновления, и только после этого выполнять attach→guest I/O→detach на отдельной тестовой ВМ и LUN. FC, миграция и Masakari→Ironic+etcd остаются отдельными необходимыми проверками.

Исходники реализации, исходный tar.gz и wheel не изменены. Полная готовность функции не подтверждена; за этот этап нет новых unit/HA/I/O результатов. Новая функциональность backend не разрабатывалась.

Папка отчёта: `/Users/dmitry/Desktop/cinder/delivery/lun-hotplug/`.
Локальные материалы: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/validation/proxmox-2026-11-27/`.
