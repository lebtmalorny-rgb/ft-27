# OpenStack Epoxy 2025.1: ёмкость СХД, Cinder API, Prometheus и Grafana

**Назначение:** инструкция для разработки административного UI и мониторинга Huawei Dorado / YADRO TATLIN.UNIFIED без смешения логической аллокации и физической занятости.

**Дата проверки источников:** 10 октября 2026 года. Cinder и Horizon рассмотрены по upstream-ветке `stable/2025.1`. Для воспроизводимого описания метрик и параметров запуска OpenStack Exporter использован тег **`v1.7.0`**. Это опорная версия для примеров, а не утверждение, что её следует предпочесть всем более новым исправленным сборкам. Драйверы из пакетов Huawei/YADRO и exporter в конкретном дистрибутиве могут отличаться.

**Граница проверки:** изучены документация и исходный код. Примеры не проходили сквозное тестирование на вашем OpenStack или реальных массивах. Адреса, учётная запись, сертификаты, версия exporter и соответствие физических метрик должны быть проверены на стенде.

---

## 1. Что можно сделать сразу

**Да, данные можно показывать в Grafana через Prometheus exporters, не дорабатывая Horizon.** Для метрик Cinder подходит готовый [OpenStack Exporter][exporter-readme]. Grafana в этой схеме обращается к Prometheus, а не непосредственно к REST API массива или к endpoint exporter.

Рекомендуемая схема:

```text
Huawei / TATLIN API
       |
       v
Cinder-драйвер -> cinder-volume -> cinder-scheduler -> Cinder API
                                                        |
                                                        v
                                                OpenStack Exporter
                                                        |
                                                        v
                                                   Prometheus -> Grafana
                                                        ^
                                                        |
API / SNMP массива -> отдельный exporter массива --------+
```

Первую ветку используйте для объектов и учёта OpenStack. Вторую добавляйте для физической ёмкости, аппаратного состояния и производительности, которых нет в корректном виде в Cinder. Разделение двух источников — рекомендуемая архитектура, а не требование OpenStack. Механизм публикации статистики Cinder описан в [volume manager][cinder-manager] и [scheduler host manager][cinder-host-manager]; подключение Grafana — в [документации источника Prometheus][grafana-datasource].

| Что требуется | Базовый источник | Нужна ли доработка |
|---|---|---|
| Общая и свободная ёмкость **по отчёту Cinder-драйвера** | Cinder pool stats → OpenStack Exporter | В проверенной версии уже экспортируется. |
| Логически выделено томам Cinder **по пулу** | `allocated_capacity_gb` из pool stats | Для собственного UI — обычно нет; для проверенного exporter — добавить метрику или отдельный collector. |
| Объём отдельных томов, агрегаты по проектам | Cinder volumes → OpenStack Exporter | Базовые метрики есть; потребуются права и контроль числа временных рядов. |
| Физически занято/свободно, состояние оборудования | Верифицированные метрики API/SNMP массива | Готовый вендорный exporter либо свой сборщик. Не подменять эти данные логической аллокацией. |
| Свободно внутри файловой системы ВМ | Агент внутри гостевой ОС | Например, filesystem collector `node_exporter` внутри ВМ. |

Набор готовых метрик подтверждается [кодом Cinder collector][exporter-cinder]. Сборщик файловых систем описан в [node_exporter][node-exporter].

## 2. Четыре разных значения «места на диске»

**Ёмкость пула СХД** — пространство, которое массив учитывает для пула. Физическая сумма дисков, полезная ёмкость после RAID, пространство после резервирования и «доступно для новых ресурсов» могут быть разными величинами. Название поля не заменяет документацию конкретной версии массива.

**Логическая аллокация Cinder** — размеры созданных томов, которые учитывает Cinder. `allocated_capacity_gb` не показывает число записанных физических блоков. Cinder добавляет эту статистику в отчёт backend; соответствующая логика находится в [manager.py][cinder-manager].

**Расход квоты проекта** — отдельный учёт ограничений OpenStack. Его нельзя использовать вместо физической занятости СХД. Смысл API квот и limits описан в [Block Storage API][cinder-api].

**Занятость файловой системы гостя** — данные самой ВМ; для неё нужен гостевой источник метрик, например [filesystem collector][node-exporter]. Метрики filesystem с compute-хоста не превращаются автоматически в метрики файловых систем всех его ВМ.

Иллюстративный пример, не измерение: пул имеет 10 TiB полезной ёмкости; при thin provisioning томам назначено 15 TiB; физически записано 4 TiB. Эти числа не противоречат друг другу. Модель переподписки Cinder описана в [Over-subscription][cinder-oversubscription].

Поэтому не используйте:

```text
физически_свободно = total_capacity_gb - allocated_capacity_gb
```

Разность `total_capacity_gb - free_capacity_gb` называйте **«занято по отчёту драйвера»** до проверки семантики. Она не универсально равна физической занятости массива. Для TATLIN ниже приведён конкретный контрпример.

## 3. API Cinder, относящиеся к задаче

Базовый URL берётся из каталога Keystone. Он может содержать идентификатор проекта; не собирайте production URL на основе предположения о номере порта.

| Запрос относительно `/v3/{project_id}` | Для чего использовать | Ограничение |
|---|---|---|
| `GET /scheduler-stats/get_pools?detail=true` | Пулы, их capabilities и ёмкость | Основной API этой инструкции; административная статистика, не история. |
| `GET /capabilities/{host}` | Описание возможностей backend | Не замена API текущей ёмкости пулов. |
| `GET /volumes/detail` | Размеры, типы, состояния томов | Учитывать пагинацию и права; для списка всех проектов нужны соответствующие полномочия. |
| `GET /limits` | Лимиты и usage проекта | Не физическая ёмкость backend. |
| `GET /os-services` | Состояние сервисов Cinder | Не здоровье контроллеров или дисков массива. |

Полное описание параметров и ответов: [Block Storage API v3][cinder-api]. Отдельно о capabilities: [Get capabilities][cinder-capabilities]. Реализация pool endpoint: [scheduler_stats.py][cinder-api-impl].

### 3.1. Права доступа

У `get_pools` в Epoxy policy называется:

```text
scheduler_extension:scheduler_stats:get_pools
```

В upstream по умолчанию используется `RULE_ADMIN_API`. Само наличие `project_id` в URL **не ограничивает ответ пулами этого проекта**. Источник: [scheduler_stats policy][cinder-policy].

Рекомендации для внедрения:

- Завести отдельную служебную учётную запись мониторинга. Не считать, что обычной роли `reader` достаточно при стандартной policy.
- Выдать только необходимые read-действия через согласованную policy. Стандартный Cinder collector читает также тома, snapshots и services: разрешения одного `get_pools` для полного collector недостаточно.
- Не открывать exporter, Prometheus и административные API арендаторам без отдельной авторизации и ограничения данных.

Не предлагается универсальная замена policy «всем reader»: безопасность зависит от принятой в облаке модели ролей. Набор запросов exporter можно проверить в [cinder.go][exporter-cinder].

### 3.2. Период обновления и достоверность

Cinder запрашивает `get_volume_stats(refresh=True)` и пересылает статистику scheduler. `backend_stats_polling_interval` в Epoxy по умолчанию равен **60 секундам**; это параметр `cinder-volume`, а не Grafana. Источник: [manager.py][cinder-manager].

При интервале scrape 60 секунд задержка складывается из получения данных массива, публикации Cinder и следующего scrape. Уменьшение refresh dashboard до одной секунды не ускоряет сбор в Cinder.

Успешный HTTP-запрос и свежая точка Prometheus не доказывают, что драйвер только что успешно опросил СХД: API может вернуть сохранённое состояние. В стандартном ответе не следует рассчитывать на универсальную метку времени последнего успешного чтения массива. Для строгого контроля свежести нужен отдельный источник времени/статуса сбора.

## 4. Получение исходного ответа

### 4.1. Подготовить `clouds.yaml`

На диагностическом узле нужны совместимые с вашим облаком OpenStack CLI, `curl` и `jq`. Exporter использует тот же формат конфигурации облака; его поддерживаемые параметры описаны в [README][exporter-readme].

Пример `/etc/openstack/clouds.yaml`:

```yaml
clouds:
  epoxy-monitoring:
    region_name: RegionOne
    identity_api_version: 3
    auth:
      auth_url: https://keystone.example.invalid:5000/v3
      username: cinder-monitor
      password: "REPLACE_WITH_SECRET"
      project_name: monitoring
      project_domain_name: Default
      user_domain_name: Default
    verify: true
    cacert: /etc/openstack/cloud-ca.pem
```

Все значения окружения замените своими. Учётная запись уже должна существовать и иметь согласованные права. `cloud-ca.pem` — доверенный CA, а не отключение проверки TLS. Для публично доверенного CA строку `cacert` можно убрать, оставив `verify: true`.

Храните файл с ограниченными правами, доступным только служебному процессу и администраторам; например, режим `0600` при владельце — пользователе exporter. Не помещайте пароль в репозиторий, URL, dashboard JSON или логи. Отдельно проверьте права на каталоги и секреты в контейнере.

### 4.2. Быстрая проверка CLI

```bash
export OS_CLOUD=epoxy-monitoring
export OS_CLIENT_CONFIG_FILE=/etc/openstack/clouds.yaml

openstack volume backend pool list --long -f json
```

Альтернатива при установленном `python-cinderclient` и настроенной аутентификации:

```bash
cinder get-pools --detail
```

Ссылки: [OpenStackClient: volume backend][osc-backend], [Cinder client CLI][cinder-cli]. CLI может менять представление или не показывать все вендорные поля. Для составления контракта UI сохраните именно REST-ответ.

### 4.3. Запрос REST API

Сначала найдите внутренний endpoint Cinder в каталоге:

```bash
openstack catalog show volumev3
```

Имя сервиса в вашем каталоге может отличаться: ориентируйтесь на endpoint Block Storage v3. Подставьте полный URL **с настоящим project UUID**, а не шаблон `%(project_id)s` из некоторых представлений каталога.

Следующий пример использует частный CA из предыдущего шага и уже настроенное окружение CLI:

```bash
set -euo pipefail
umask 077

CINDER_BASE_URL='https://cinder.example.invalid:8776/v3/REPLACE_PROJECT_UUID'
TOKEN="$(openstack token issue -f value -c id)"
trap 'unset TOKEN' EXIT

curl --fail --silent --show-error \
  --connect-timeout 5 --max-time 30 \
  --cacert /etc/openstack/cloud-ca.pem \
  -H "X-Auth-Token: ${TOKEN}" \
  -H 'OpenStack-API-Version: volume 3.0' \
  "${CINDER_BASE_URL%/}/scheduler-stats/get_pools?detail=true" \
  > cinder-pools.json

jq . cinder-pools.json
unset TOKEN
```

Это разовая диагностика; в работающем exporter аутентификацией должен управлять клиент, а не сохранённый вручную токен. Не включайте `set -x` и не публикуйте токен. Если используется системный публичный CA, уберите только `--cacert`, не добавляйте `-k`.

### 4.4. Структура ответа

Ниже **синтетический пример**, показывающий структуру и возможность логической аллокации больше ёмкости thin-пула. Это не дамп Huawei или TATLIN:

```json
{
  "pools": [
    {
      "name": "cinder01@example-iscsi#poolA",
      "capabilities": {
        "pool_name": "poolA",
        "volume_backend_name": "example-iscsi",
        "vendor_name": "Example",
        "driver_version": "example-version",
        "storage_protocol": "iSCSI",
        "total_capacity_gb": 10240,
        "free_capacity_gb": 6144,
        "allocated_capacity_gb": 15360,
        "reserved_percentage": 5,
        "max_over_subscription_ratio": 2.0,
        "thin_provisioning_support": true
      }
    }
  ]
}
```

Отсутствующее поле не равно нулю. Например, отсутствие `provisioned_capacity_gb` не означает отсутствие созданных ресурсов. Сохраняйте информацию о наличии, типе и валидности значения до преобразования в число.

## 5. Какие поля отдаёт статистика пулов

Словарь `capabilities` составляется из статистики драйвера и данных Cinder. Поля и правила их обработки определены в [контракте драйвера][cinder-driver], [scheduler host manager][cinder-host-manager] и [API][cinder-api]. Набор не является полностью одинаковым для всех СХД.

| Поле | Единицы / тип | Правильное применение в UI |
|---|---|---|
| `total_capacity_gb` | Обычно число, GiB | Общая ёмкость по отчёту драйвера; не автоматически raw disk capacity. |
| `free_capacity_gb` | Обычно число, GiB | Свободно по отчёту драйвера; проверить семантику. |
| `allocated_capacity_gb` | Обычно число, GiB | Логическая аллокация томов Cinder на backend/pool. |
| `provisioned_capacity_gb` | Необязательное число, GiB | По контракту — provisioned ёмкость backend, потенциально включая внешние ресурсы. Реализация драйвера может отличаться. |
| `reserved_percentage` | Проценты | Резерв для планирования размещения; не уже записанные данные. |
| `max_over_subscription_ratio` | Число либо специальное значение | Политика переподписки; не физическая ёмкость. |
| `thin_provisioning_support` | Логическое значение | Возможность thin provisioning. |
| `thick_provisioning_support` | Логическое значение | Возможность thick provisioning. |
| `pool_name` | Строка, если присутствует | Имя пула внутри backend. Полное имя берите также из внешнего `name`. |
| `volume_backend_name` | Строка | Имя backend, не гарантированно уникальный физический массив. |
| `vendor_name` | Строка | Производитель. |
| `driver_version` | Строка | Версия драйвера, не обязательно версия firmware СХД. |
| `storage_protocol` | Строка | Протокол backend. |
| `QoS_support`, `multiattach` | Возможности | Это не измеренные IOPS, latency или количество текущих подключений. |
| `location_info` и вендорные поля | Зависит от драйвера | Не считать универсальным serial/UUID массива без проверки. |

Несмотря на суффикс `_gb`, в рассмотренных реализациях ёмкость приводится к **GiB**. Для получения байтов умножайте на `1024^3 = 1073741824`, а в Grafana используйте IEC-единицы. Конверсия видна в [Huawei][huawei-rest], [его константах][huawei-constants] и [TATLIN][tatlin-common].

Для capacity возможны специальные значения вроде `unknown` и `infinite`. Не рисуйте их как «0 GiB». Автоматический fallback внутри алгоритмов scheduler не гарантирует, что соответствующее поле появится в сыром JSON API: [host_manager.py][cinder-host-manager].

### 5.1. Идентичность пула и двойной учёт

Внешнее `name` обычно отражает Cinder host/backend/pool, например `cinder01@backend#poolA`. Это идентификатор представления пула в Cinder, а не гарантированно уникальный физический пул. Публикация и формирование имён видны в [scheduler][cinder-host-manager].

При проектировании сводного dashboard учитывайте ситуацию, когда одна СХД/пул представлены несколькими backend, протоколами или экземплярами collector. Простое `sum(total)` может удвоить физическую ёмкость.

Рекомендую хранить отдельное соответствие:

```text
cloud + region + cinder_pool_name -> array_id + physical_pool_id
```

`array_id` и `physical_pool_id` следует получать из инвентаризации/API массива, а не угадывать по строке backend. До появления такого соответствия показывайте строки отдельно и не называйте сумму «физическая ёмкость всех СХД».

## 6. Что реально делают Huawei и TATLIN в upstream Epoxy

### 6.1. Huawei

В [huawei/rest_client.py][huawei-rest] статистику формирует `update_volume_stats()`; пулы читаются через относительный ресурс `/storagepool`.

| Cinder поле | Источник в обработке ответа Huawei |
|---|---|
| `total_capacity_gb` | `USERTOTALCAPACITY`, с конверсией единиц драйвером. |
| `free_capacity_gb` | `DATASPACE`, при его отсутствии — `USERFREECAPACITY`, с конверсией. |
| `pool_name` | Имя выбранного пула. |
| `location_info` | Идентификатор устройства, используемый этим драйвером. |
| `disk_type` | Дополнительное поле при определённом типе дисков. |

Константа пересчёта опубликована в [constants.py][huawei-constants]. Не интерпретируйте сырые поля массива как уже готовые GiB.

**Вывод:** для общей/свободной ёмкости сбор уже существует. Для подписи «физически занято на Dorado» нужно сверить смысл полей с REST-документацией именно вашей модели и firmware. Особенно важно проверить установлен ли upstream-драйвер или отдельный [Huawei OpenStack Driver][huawei-vendor-driver].

Документацию массива ищите на [Huawei Enterprise Support — Dorado][huawei-support]: выберите модель и версию ПО, затем справочник REST/API и описание storage pool capacity. Здесь не утверждается наличие единого публичного REST-справочника, одинакового для всех поколений Dorado.

### 6.2. YADRO TATLIN.UNIFIED: thin-пулы

Проверенная функция `_update_volume_stats()` находится в [tatlin_common.py][tatlin-common]. При `thinProvision == true`:

```text
free_capacity_gb = total_capacity_gb
utilization = 0, если общая ёмкость ненулевая
```

Это следствие расчёта драйвера, а не свидетельство пустого массива. `provisioned_capacity_gb` здесь также не следует трактовать по названию: при thin оно равно общей ёмкости, без thin — вычисленной доступной ёмкости.

В этом же отчёте есть `read_iops`, `write_iops`, `total_iops`, `read_bytes_ps`, `write_bytes_ps`, `total_bytes_ps`, `pool_resource_count`, `overall_resource_count`. Показатели IOPS/throughput берутся из **системной** статистики и могут повторяться в отчётах пулов. Их нельзя суммировать как независимые измерения каждого пула. Готовый OpenStack Exporter эти произвольные поля автоматически не экспортирует: [collector][exporter-cinder].

Клиент и относительные маршруты опубликованы в [tatlin_client.py][tatlin-client] и [tatlin_api.py][tatlin-api]:

```text
health/v1/pools
health/v1/pools/{pool_id}
health/v1/statistics/current
personalities/v1/personalities/block/countPerPool
```

Это маршруты, используемые указанной реализацией, **не универсальный Swagger-контракт для любой версии TATLIN**. Для отдельного сборщика нужны документация аутентификации, единиц и полей вашей версии СХД.

**Практическое решение:** логическую аллокацию брать из Cinder; физическую ёмкость thin-пула — из проверенного источника СХД. Не переносить замечание о upstream-коде на все вендорные версии драйвера без сравнения.

## 7. Метрики готового OpenStack Exporter

Ниже имена из тега `v1.7.0`, проверенные по [cinder.go][exporter-cinder], а не предполагаемые имена для всех версий. Перед импортом dashboard сверяйте фактическую выдачу вашего exporter.

| Prometheus-метрика | Что содержит |
|---|---|
| `openstack_cinder_pool_capacity_total_gb` | Общая ёмкость пула по Cinder, GiB. |
| `openstack_cinder_pool_capacity_free_gb` | Свободная ёмкость пула по Cinder, GiB. |
| `openstack_cinder_volume_gb` | Логический размер отдельного тома, GiB. |
| `openstack_cinder_volumes` | Количество томов. |
| `openstack_cinder_snapshots` | Количество snapshots, не их физическая занятость. |
| `openstack_cinder_volume_status_counter` | Текущее количество томов каждого состояния; в коде это gauge, несмотря на имя. |
| `openstack_cinder_agent_state` | Состояние Cinder service, 0/1; не применять `rate()` как к счётчику событий. |
| `openstack_cinder_limits_volume_max_gb` | Лимит квоты ёмкости проекта. |
| `openstack_cinder_limits_volume_used_gb` | Учтённый расход квоты, не физическая занятость. |
| `openstack_cinder_limits_backup_max_gb` | Лимит квоты backup. |
| `openstack_cinder_limits_backup_used_gb` | Учтённый расход квоты backup. |

Метрики `limits_*` обозначены как slow и отключаются выбранным ниже флагом `--disable-slow-metrics`. Для их включения отдельно оцените права и нагрузку: [README][exporter-readme].

Две метрики ёмкости пулов имеют labels:

```text
name, volume_backend_name, vendor_name
```

У метрики размера тома — среди прочих `id`, `name`, `tenant_id`, `user_id`, `volume_type`, `status`, `availability_zone`, `server_id`. **Label пула/backend у неё нет.** Поэтому сумма `volume_gb` по `volume_type` не заменяет достоверную аллокацию по физическим пулам. Метрики отдельных томов также раскрывают больше деталей и создают больше рядов.

### 7.1. Чего нет автоматически

В проверенном collector нет готовых метрик для `allocated_capacity_gb`, `provisioned_capacity_gb`, `reserved_percentage`, коэффициента переподписки и вендорных IOPS/bytes-per-second. Добавление поля в Cinder само по себе не создаёт новую метрику Prometheus.

Зависимость exporter — [Gophercloud][exporter-gomod] — уже имеет `AllocatedCapacityGB` в структуре [schedulerstats][gophercloud-pools]. Значит, для аллокации по пулу точка доработки часто находится в **exporter**, а не в драйвере СХД.

### 7.2. Особенность неизвестных значений

В `Gophercloud v1.5.0`, используемом этим тегом exporter, функция разбора capacity преобразует `unknown` и отсутствующее значение в **0**; `infinite` — в положительную бесконечность. См. [results.go][gophercloud-pools].

Следствие: даже корректно доставленная метрика `free = 0` может не означать заполненный массив. До включения алертов сравните `/probe` с сырым JSON. Проверка только `total > 0` не защищает от случая «total известен, free неизвестен». Для исправленного collector сохраняйте отдельную информацию о валидности, а не только `float64`.

### 7.3. Доступность exporter и полнота данных

Prometheus создаёт `up` для результата scrape. В exporter есть также `openstack_cinder_up`, но в рассмотренном [базовом collector][exporter-base] он становится нулём, когда не удались все активные функции сбора. Частичный сбой может оставить его равным единице.

В [multi-cloud обработчике][exporter-main] неудачная инициализация collector также не должна интерпретироваться по одному лишь HTTP-коду. Контролируйте одновременно успешность scrape, наличие ожидаемых pool-метрик и логи. Ни одна из этих проверок сама по себе не доказывает свежесть данных массива.

## 8. Запуск OpenStack Exporter

Пример предполагает Linux-узел с сетевой доступностью Keystone/Cinder и установленным Go для сборки. Prometheus и exporter в минимальном примере работают **в одном сетевом namespace**. Для разных контейнеров или серверов измените адреса и сетевые ограничения.

### 8.1. Получить воспроизводимую сборку

Можно использовать согласованный пакет/контейнер вашего дистрибутива. Для сборки ровно рассмотренного кода:

```bash
git clone --depth 1 --branch v1.7.0 \
  https://github.com/openstack-exporter/openstack-exporter.git
cd openstack-exporter

git rev-parse HEAD
go build -trimpath -o ./openstack-exporter .
./openstack-exporter --help
```

Используйте поддерживаемую в вашей среде версию Go и проверяйте зависимости; минимальная версия языка в старом `go.mod` не является рекомендацией применять устаревший toolchain. Для production зафиксируйте проверенный release/commit или digest своего образа; не полагайтесь на плавающий `latest`. Источники сборки и параметров: [README][exporter-readme], [main.go][exporter-main], [go.mod][exporter-gomod].

### 8.2. Запустить multi-cloud endpoint

Запуск от служебной учётной записи, способной прочитать `clouds.yaml` и CA:

```bash
./openstack-exporter \
  --os-client-config=/etc/openstack/clouds.yaml \
  --web.listen-address=127.0.0.1:9180 \
  --endpoint-type=internal \
  --multi-cloud \
  --disable-slow-metrics \
  --disable-deprecated-metrics \
  --disable-cinder-agent-uuid
```

`internal` должен существовать в каталоге и быть доступен с узла exporter. Последний флаг предотвращает генерацию меняющихся UUID для Cinder agents в этой реализации. Запуск выше — foreground; постоянную службу оформите принятым в инфраструктуре способом.

Важное различие режимов из [main.go][exporter-main]:

| Режим | Где метрики облака |
|---|---|
| Single-cloud с позиционным именем cloud | `/metrics` |
| `--multi-cloud` | `/probe?cloud=...`; `/metrics` показывает собственные метрики процесса |

В этой инструкции используется второй режим. Идентификатор сервиса в параметре запроса — **`volume`**, не `cinder`.

### 8.3. Проверить выдачу

Из другого терминала на том же узле:

```bash
curl --fail --silent --show-error --max-time 60 \
  'http://127.0.0.1:9180/probe?cloud=epoxy-monitoring&include_services=volume' \
  | grep -E '^(# (HELP|TYPE) openstack_cinder_|openstack_cinder_)'
```

Ожидайте, в частности, две метрики `openstack_cinder_pool_capacity_*_gb`. Сверьте имя пула и числа с `cinder-pools.json`. Если метрик нет, смотрите ошибки аутентификации, policy, выбора endpoint и самого pool API, а не сразу меняйте драйвер.

При удалённом scrape используйте закрытую monitoring-сеть и настроенные TLS/аутентификацию. Не публикуйте `9180` в Интернет: endpoint может раскрывать инвентаризацию и инициировать обращения к административным API. Модель доверия мониторинга описана в [Prometheus security][prom-security].

## 9. Настройка Prometheus

Ниже пример конфигурации для одного облака. В существующую установку добавьте jobs, **не затирая** уже настроенные jobs, storage, Alertmanager и security. Синтаксис: [Prometheus configuration][prom-config].

```yaml
global:
  scrape_interval: 60s
  evaluation_interval: 60s

scrape_configs:
  - job_name: openstack-cinder
    metrics_path: /probe
    scrape_interval: 60s
    scrape_timeout: 50s
    params:
      cloud: [epoxy-monitoring]
      include_services: [volume]
    static_configs:
      - targets: ["127.0.0.1:9180"]
        labels:
          cloud: epoxy-monitoring
          region: RegionOne

  - job_name: openstack-exporter
    metrics_path: /metrics
    static_configs:
      - targets: ["127.0.0.1:9180"]
```

`cloud` и `region` здесь добавляются как target labels. Для выбранной версии это не предположение о наличии их на исходных pool-метриках: [base exporter][exporter-base]. Дополнительно Prometheus добавляет `job` и `instance`.

Не заменяйте target labels на `external_labels`, ожидая того же поведения в локальных запросах: у них иное назначение. Не собирайте одну СХД несколькими одинаковыми jobs без решения о дедупликации.

Проверьте конфигурацию и примените её штатным механизмом вашей установки:

```bash
promtool check config /etc/prometheus/prometheus.yml
```

В Prometheus проверьте страницу Targets, затем запросы:

```promql
up{job="openstack-cinder"}
```

```promql
openstack_cinder_pool_capacity_total_gb{job="openstack-cinder"}
```

Если получение всего Cinder занимает дольше таймаута, сначала измерьте нагрузку и состав запросов. Снижение интервала не лечит медленные collectors. Флаг slow уже отключает перечисленные выше обходы квот, но не весь потенциально дорогой сбор.

## 10. Подключение Grafana и готовые запросы

### 10.1. Data source

Добавьте Prometheus data source с URL, доступным **с сервера Grafana**. Официальная инструкция: [Configure Prometheus data source][grafana-datasource].

Пример provisioning для Grafana на том же узле и в том же сетевом namespace, что и Prometheus:

```yaml
apiVersion: 1

datasources:
  - name: Prometheus-Cinder
    type: prometheus
    access: proxy
    url: http://127.0.0.1:9090
    jsonData:
      httpMethod: POST
      timeInterval: 60s
```

Для контейнеров вместо `127.0.0.1` часто нужен внутренний DNS сервиса Prometheus. TLS и аутентификацию настройте по правилам вашей среды. Grafana не нужно выдавать пароль от СХД или Keystone для этой схемы.

### 10.2. Общая ёмкость пула

Панель Stat или Table, unit **bytes (IEC)**:

```promql
openstack_cinder_pool_capacity_total_gb{job="openstack-cinder"} * 1073741824
```

Заголовок: **«Общая ёмкость по данным Cinder»**. Для разделения рядов используйте `name`, при необходимости также `cloud` и `region`.

### 10.3. Свободная ёмкость по отчёту драйвера

```promql
openstack_cinder_pool_capacity_free_gb{job="openstack-cinder"} * 1073741824
```

Заголовок: **«Свободно по данным драйвера»**. Это намеренно не обещание физически свободного пространства.

### 10.4. Занято по отчёту драйвера

```promql
(
  openstack_cinder_pool_capacity_total_gb{job="openstack-cinder"}
  -
  openstack_cinder_pool_capacity_free_gb{job="openstack-cinder"}
) * 1073741824
```

Для upstream TATLIN thin такой график способен показывать ноль при непустом массиве. Не размещайте его на dashboard как физическую занятость без проверки раздела 6.

### 10.5. Процент свободного пространства по отчёту

```promql
(
  100 *
  openstack_cinder_pool_capacity_free_gb{job="openstack-cinder"}
  /
  openstack_cinder_pool_capacity_total_gb{job="openstack-cinder"}
)
and
(
  openstack_cinder_pool_capacity_total_gb{job="openstack-cinder"} > 0
)
```

Unit — **Percent (0–100)**. Это защита от нулевого знаменателя, не от неверной семантики, `unknown`, `infinite` или устаревших данных. Не заменяйте отсутствующий результат на зелёный ноль. Правила сопоставления рядов и арифметики: [PromQL operators][prom-operators].

### 10.6. Логический размер томов по проектам

```promql
sum by (cloud, region, tenant_id) (
  openstack_cinder_volume_gb{job="openstack-cinder"}
) * 1073741824
```

Заголовок: **«Суммарный логический размер томов проекта»**. Это не физическая занятость и не корректная аллокация по backend. Перед суммированием убедитесь, что каждый том собирается одним логическим target, иначе получится двойной учёт.

Количество томов по состояниям:

```promql
openstack_cinder_volume_status_counter{job="openstack-cinder"}
```

Не используйте `rate()` для этого gauge. Для quota-метрик также не подменяйте их смысл фактической физической записью.

### 10.7. Переменные dashboard

В Grafana можно добавить переменную пула через редактор **Label values**: metric `openstack_cinder_pool_capacity_total_gb`, label `name`. В classic query это выглядит так:

```text
label_values(openstack_cinder_pool_capacity_total_gb, name)
```

Это синтаксис переменной Grafana, **не самостоятельный PromQL-запрос к HTTP API Prometheus**. Документация: [Template variables][grafana-variables].

Пример selector в панели с переменной `pool`:

```promql
openstack_cinder_pool_capacity_free_gb{
  job="openstack-cinder",
  name=~"${pool:regex}"
} * 1073741824
```

Для нескольких облаков добавьте фильтры `cloud` и `region`. Не используйте скрытую переменную dashboard как механизм разграничения доступа: пользователь с доступом к источнику данных может иметь гораздо более широкие возможности запроса.

## 11. Контроль отсутствующих данных и алерты

Сначала включите алерты доставки и наличия метрик. Физические пороги заполнения добавляйте только для пулов, где подтверждены источник, единицы и семантика.

Пример `/etc/prometheus/cinder-alerts.yml`:

```yaml
groups:
  - name: cinder-monitoring-health
    rules:
      - alert: CinderScrapeFailed
        expr: up{job="openstack-cinder"} == 0
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Prometheus не может успешно собрать endpoint Cinder exporter"

      - alert: CinderAllCollectorsFailed
        expr: openstack_cinder_up{job="openstack-cinder"} == 0
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Exporter сообщает общий сбой активных Cinder collectors"

      - alert: CinderPoolMetricsMissing
        expr: absent(openstack_cinder_pool_capacity_total_gb{job="openstack-cinder",cloud="epoxy-monitoring"})
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Нет метрик ёмкости ожидаемого облака"
```

Добавьте в корень `prometheus.yml`, сохраняя существующие файлы правил:

```yaml
rule_files:
  - /etc/prometheus/cinder-alerts.yml
```

Проверка:

```bash
promtool check rules /etc/prometheus/cinder-alerts.yml
promtool check config /etc/prometheus/prometheus.yml
```

Синтаксис и доставка алертов описаны в [Alerting rules][prom-alerts]. Настройка правил сама по себе не создаёт канал уведомлений: для него нужна принятая у вас конфигурация Alertmanager/Grafana Alerting.

`absent(...)` выше проверяет исчезновение всех pool-метрик выбранного облака. Для пропажи одного пула нужен контроль по ожидаемому `name` или отдельный inventory ожидаемых пулов. Сохранённые, но устаревшие данные массива эти три правила не обнаруживают.

## 12. Как добавить аллокацию по пулу

Если требуется колонка **«Выделено Cinder»**, сначала проверьте наличие `allocated_capacity_gb` в сыром API. Далее есть два варианта.

**Вариант A: расширить OpenStack Exporter.** Добавить описание метрики и её выдачу в collector, который уже читает pool stats. Не делать отдельный запрос к Cinder на каждое поле. Структура SDK содержит `AllocatedCapacityGB`, но необходимо исправить/обойти потерю информации о неизвестных значениях. Точки изменения: [collector][exporter-cinder] и [SDK parser][gophercloud-pools].

**Вариант B: отдельный небольшой pool exporter.** Он читает только `get_pools?detail=true`, проверяет исходные значения и экспортирует нужные поля. Это позволяет не выдавать ему права на общий список томов, snapshots и прочие операции стандартного collector. Следует использовать поддерживаемый OpenStack-клиент с обновлением токена, TLS, таймаутами и обработкой ошибок.

Ниже **предлагаемый контракт собственного расширения**, а не уже существующие стандартные метрики:

| Предлагаемая метрика | Источник / смысл |
|---|---|
| `custom_cinder_pool_allocated_bytes` | Числовой `allocated_capacity_gb × 1073741824`. |
| `custom_cinder_pool_provisioned_bytes` | Числовой `provisioned_capacity_gb × 1073741824`, только после проверки смысла. |
| `custom_cinder_pool_reserved_percent` | `reserved_percentage`, если корректно присутствует. |
| `custom_cinder_pool_stat_valid{field="allocated_capacity_gb"}` | 1/0: поле присутствует и допускает требуемую числовую интерпретацию. |
| `custom_cinder_pool_last_api_success_timestamp_seconds` | Время последнего успешного чтения API Cinder, **не** время последнего чтения массива. |

Рекомендуемые labels: `cloud`, `region`, `name`, `volume_backend_name`; для физического сопоставления — отдельно управляемые `array_id`, `physical_pool_id`. Единицы и суффиксы соответствуют общему подходу [Prometheus naming][prom-naming]. Не помещайте в labels пароли, токены, большие JSON, произвольные сообщения ошибок и часто меняющиеся timestamp.

Алгоритм обработки собственного collector:

1. Прочитать сырой ответ и сохранить различие «нет поля / число / специальная строка / ошибка».
2. Выдать capacity gauge только при подходящем конечном числовом значении; неизвестное не заменять нулём. Для каждой метрики явно определить допустимость отрицательных значений.
3. При ошибке не переиздавать бесконечно старые значения как свежие. Либо прекращать выдачу, либо сопровождать кэш отдельными статусом и временем, учитываемыми в dashboard/алертах.
4. Проверить unit-тестами неизвестные значения, несколько пулов, смену имени, API 403/500 и неполный ответ.

Если добавить новое поле в результат драйвера, подробный pool API способен передать capabilities дальше, но следует проверить фактический ответ, SDK и exporter на каждом этапе: [host_manager.py][cinder-host-manager]. Изменять сам REST endpoint для каждого нового числового поля обычно не требуется.

**Не меняйте семантику `free_capacity_gb` ради удобного графика без проверки scheduler:** стандартные capacity-поля участвуют в размещении томов. Изменение планирования — отдельная задача с тестами.

## 13. Прямой мониторинг массива: готовый вариант YADRO

**Официальный TATLIN.UNIFIED Prometheus Exporter существует.** В [презентации TATLIN.SATELLITES][yadro-satellites] указаны API exporter, сбор через HTTPS/TATLIN API, дашборды Grafana и Monitoring Appliance. На странице 14 API exporter связан с релизом Methone 25.02; состав компонентов показан на странице 7.

Пакеты и документацию следует искать на [сервисном портале YADRO][yadro-service]. В презентации бесплатность TATLIN.SATELLITES относится к заказчикам, использующим TATLIN; это не подтверждение анонимного публичного скачивания. Есть также [проект monitoring-integrations в GitLab YADRO][yadro-gitlab]. Проверяйте, что пакет относится к **TATLIN.UNIFIED**, а не TATLIN.BACKUP/OBJECT.

Для вашего проекта рекомендую следующий порядок:

1. Запросить пакет exporter, совместимый с firmware массива/виртуального стенда, его README, перечень метрик и соответствующий Grafana dashboard JSON.
2. Создать на СХД отдельную учётную запись с правами чтения статистики; установить доверенный CA и настроить exporter по документации пакета.
3. Проверить фактический endpoint метрик, `HELP`, `TYPE`, единицы, labels и условия обновления при недоступности СХД.
4. Подключить exporter отдельным Prometheus job, импортировать dashboard той же версии и сопоставить минимум total/free/used с интерфейсом самой СХД.

**Что здесь не подтверждено:** точные имена метрик, порт и параметры запуска доступного вам пакета. Поэтому в инструкции нет вымышленных `tatlin_*` метрик и неподтверждённого контейнерного образа. Эти сведения нужно брать из самого дистрибутива; наличие exporter подтверждено, его конкретный контракт метрик — нет.

Для сравнения со статистикой Cinder используйте два отдельных набора панелей: «логическая аллокация OpenStack» и «физическая ёмкость TATLIN». IOPS и bytes/s, уже представленные как скорости, отображайте как gauge; `rate()` нужен для накопительных счётчиков, а не для повторного деления готовой скорости на время.

### Уточнение к вопросу о виртуальной СХД

В том же официальном перечне, страница 7, присутствует **VM TATLIN.UNIFIED — виртуальные образы**. Значит, существование такого продукта подтверждено. Возможность получить образ без имеющейся СХД и условия лицензирования/публичного скачивания здесь не проверены. В запрос к YADRO стоит включить и VM, и exporter.

## 14. Прямой мониторинг Huawei Dorado

Для первых панелей используйте Cinder total/free, затем проверьте их соответствие [REST-описанию вашей Dorado][huawei-support]. При необходимости физических/аппаратных метрик добавьте отдельный сборщик API или SNMP.

Для SNMP есть официальный [Prometheus snmp_exporter][snmp-exporter] и его generator. Но наличие общего exporter **не означает**, что любой готовый `snmp.yml` правильно описывает вашу модель и firmware. Нужны соответствующие Huawei MIB/OID, правила масштабирования и проверки единиц.

При выборе готового dashboard проверяйте datasource: dashboard для Zabbix или InfluxDB не начнёт работать с Prometheus только после импорта. Здесь не приводится неподтверждённый «универсальный Dorado exporter».

Рекомендуемый акт сверки для API/SNMP: одна строка на метрику с источником, полем/OID, единицами, уровнем агрегации (массив/пул/LUN), значением в UI СХД, экспортируемым значением и временем измерения. Проверяйте отдельно полезную ёмкость, физическую запись, снапшоты и эффекты data reduction; не выводите недостающий показатель только из похожего названия поля.

## 15. Если OpenStack установлен через Kolla-Ansible

Для Kolla-Ansible 2025.1 есть [официальное руководство Prometheus][kolla-prometheus]. Наличие и условия включения exporter видны также в [defaults роли Prometheus][kolla-defaults].

В `/etc/kolla/globals.yml` проверьте настройки:

```yaml
enable_prometheus: "yes"
enable_prometheus_openstack_exporter: "yes"
enable_grafana: "yes"
```

Применяйте их штатным workflow развёртывания вашей инсталляции. Не разворачивайте второй идентичный OpenStack Exporter, пока не проверили уже созданные jobs, учётную запись, адреса и набор метрик.

Для расширения конфигурации Prometheus в указанной версии предусмотрен каталог:

```text
/etc/kolla/config/prometheus/prometheus.yml.d/
```

Используйте поддерживаемые override-файлы и последующее применение конфигурации, а не редактирование генерируемых файлов внутри контейнера. Перед изменениями сохраните действующую конфигурацию и проверьте результат её объединения. Версия exporter в Kolla определяется используемыми образами; не переносите параметры другого тега без `--help` и проверки `/metrics` либо `/probe`.

## 16. Как использовать те же данные в собственном UI

Для административного UI рекомендую Cinder API как источник текущей инвентаризации и Prometheus как источник графиков/истории. Отдельный backend UI проверяет права пользователя и выполняет разрешённые запросы. Браузеру не передавайте административные секреты.

В Horizon уже есть `openstack_dashboard.api.cinder.pool_list(request, detailed=True)`. При расширении полей проверьте фиксированный набор атрибутов `VolumePool` в [horizon/api/cinder.py][horizon-cinder]: необязательные поля не обязательно доступны через обёртку как обычные атрибуты.

HTTP API Prometheus: [официальное описание][prom-api]. Основные маршруты:

```text
GET /api/v1/query        — запрос текущего значения
GET /api/v1/query_range  — запрос диапазона времени
```

Пример локального instant query:

```bash
curl --fail --silent --show-error --get \
  'http://127.0.0.1:9090/api/v1/query' \
  --data-urlencode 'query=openstack_cinder_pool_capacity_free_gb{job="openstack-cinder"}'
```

Пример графика за последний час:

```bash
END="$(date +%s)"
START="$((END - 3600))"

curl --fail --silent --show-error --get \
  'http://127.0.0.1:9090/api/v1/query_range' \
  --data-urlencode 'query=openstack_cinder_pool_capacity_free_gb{job="openstack-cinder"}' \
  --data-urlencode "start=${START}" \
  --data-urlencode "end=${END}" \
  --data-urlencode 'step=60s'
```

Для пользовательского кабинета не проксируйте произвольный PromQL от браузера к общему административному Prometheus. Используйте фиксированные разрешённые запросы/фильтры и проверку tenancy на сервере либо отдельную подходящую модель изоляции. Учитывайте [модель безопасности Prometheus][prom-security].

## 17. Проверка без реальных СХД

Для UI не требуется воспроизводить весь массив. Можно подготовить фикстуры Cinder JSON и выдачи exporter, а живую цепочку OpenStack → exporter → Prometheus проверить на уже доступном backend, например лабораторном LVM. Встроенные тесты драйверов могут служить отправной точкой для фикстур: [Huawei tests][huawei-tests], [TATLIN client tests][tatlin-tests]. Это не доказательство совместимости с физической СХД.

Рекомендуемая матрица проверок:

| Сценарий | Ожидаемый результат |
|---|---|
| Числовые total/free/allocated | Правильные единицы и раздельные подписи. |
| `allocated > total` при thin | Не ошибка визуализации; не отрицательное «свободно». |
| Поле отсутствует / `unknown` | «Нет данных»; не 0 и не заполненность 100%. |
| `infinite`, total = 0 | Нет бессмысленного процента и деления на ноль. |
| TATLIN thin: free = total | Панель не утверждает, что массив физически пуст. |
| API 401/403, таймаут, пустой ответ | Видимый сбой/неполнота сбора; не зелёные старые значения. |
| Один пул виден через два backend | Нет незаметного удвоения физической ёмкости. |
| Удаление/исчезновение пула | Контролируемое отсутствие данных и проверка inventory. |
| Несколько проектов и облаков | Нет утечки административных метрик в tenant UI. |

Синтетический массив легко даёт согласованные цифры, но не проверяет реальную семантику `DATASPACE`, `thinProvision`, data reduction или поведения при сбое контроллера. Финальная сверка физических метрик требует реального/поддерживаемого виртуального стенда и документации его версии.

## 18. Что считать завершённым внедрением

Минимальный результат — не просто появившийся график. Должны быть выполнены три группы проверок.

**Данные:** сохранён сырой JSON; проверены драйвер и exporter; известны единицы и уровень агрегации; неизвестные значения не превращаются незаметно в ноль; аллокация отделена от физической занятости; устранён двойной учёт.

**Доставка:** есть успешный scrape и ожидаемые ряды; проверены частичный сбой и исчезновение данных; интервалы соответствуют реальному обновлению; старый кэш не выдаётся за измерение массива «сейчас».

**Доступ:** секреты остаются на сервере; TLS проверяется; мониторинг использует отдельные полномочия; tenant UI не раскрывает чужие объекты, management IP и общие административные данные.

**Рекомендуемый порядок для вашего проекта:** сначала Cinder API + готовый OpenStack Exporter + Grafana; затем небольшое расширение exporter для `allocated_capacity_gb`; для физических метрик TATLIN — изучить официальный API exporter, для Dorado — подтвердить поля по firmware и выбрать соответствующий сборщик. Дорабатывать Cinder-драйвер имеет смысл только там, где нужных корректных данных действительно нет в его отчёте.

---

## Ссылки на документацию и код

### OpenStack API, драйверы и UI

- [Block Storage API v3: pools, volumes, limits, services][cinder-api]
- [Epoxy: команды OpenStackClient для backend/pool][osc-backend]
- [Epoxy: справочник команд Cinder client][cinder-cli]
- [Epoxy: capabilities][cinder-capabilities]
- [Epoxy: over-subscription][cinder-oversubscription]
- [Cinder: контракт volume driver][cinder-driver]
- [Cinder: volume manager, публикация статистики и allocated capacity][cinder-manager]
- [Cinder: host manager, pools и capabilities][cinder-host-manager]
- [Cinder: реализация scheduler-stats API][cinder-api-impl]
- [Cinder: policy scheduler-stats][cinder-policy]
- [Huawei: REST client и capacity mapping][huawei-rest]
- [Huawei: константы единиц][huawei-constants]
- [TATLIN: расчёт статистики][tatlin-common]
- [TATLIN: клиент массива][tatlin-client]
- [TATLIN: относительные API routes][tatlin-api]
- [Horizon: обёртка Cinder pool API][horizon-cinder]

### Exporter, Prometheus, Grafana и Kolla

- [OpenStack Exporter v1.7.0: README][exporter-readme]
- [OpenStack Exporter v1.7.0: Cinder-метрики][exporter-cinder]
- [OpenStack Exporter v1.7.0: HTTP endpoints и флаги][exporter-main]
- [OpenStack Exporter v1.7.0: labels и обработка сбоев][exporter-base]
- [OpenStack Exporter v1.7.0: зависимости][exporter-gomod]
- [Gophercloud v1.5.0: разбор capacity][gophercloud-pools]
- [Prometheus: конфигурация scrape][prom-config]
- [Prometheus: HTTP query API][prom-api]
- [Prometheus: PromQL operators][prom-operators]
- [Prometheus: alerting rules][prom-alerts]
- [Prometheus: названия и единицы метрик][prom-naming]
- [Prometheus: модель безопасности][prom-security]
- [Grafana: Prometheus data source][grafana-datasource]
- [Grafana: переменные запросов][grafana-variables]
- [Kolla-Ansible 2025.1: Prometheus][kolla-prometheus]
- [Kolla-Ansible 2025.1: defaults роли][kolla-defaults]

### Вендорные источники и тестовые данные

- [YADRO TATLIN.SATELLITES — официальная презентация, PDF][yadro-satellites]
- [YADRO Service Portal][yadro-service]
- [YADRO monitoring-integrations][yadro-gitlab]
- [Huawei Enterprise Support: Dorado][huawei-support]
- [Huawei OpenStack Driver][huawei-vendor-driver]
- [Prometheus SNMP Exporter][snmp-exporter]
- [Prometheus Node Exporter][node-exporter]
- [Cinder Epoxy: Huawei unit tests][huawei-tests]
- [Cinder Epoxy: TATLIN client unit tests][tatlin-tests]

[cinder-api]: https://docs.openstack.org/api-ref/block-storage/v3/index.html
[osc-backend]: https://docs.openstack.org/python-openstackclient/2025.1/cli/command-objects/volume-backend.html
[cinder-cli]: https://docs.openstack.org/python-cinderclient/2025.1/cli/details.html
[cinder-capabilities]: https://docs.openstack.org/cinder/2025.1/admin/get-capabilities.html
[cinder-oversubscription]: https://docs.openstack.org/cinder/2025.1/admin/over-subscription.html
[cinder-driver]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/volume/driver.py
[cinder-manager]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/volume/manager.py
[cinder-host-manager]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/scheduler/host_manager.py
[cinder-api-impl]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/api/contrib/scheduler_stats.py
[cinder-policy]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/policies/scheduler_stats.py
[huawei-rest]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/volume/drivers/huawei/rest_client.py
[huawei-constants]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/volume/drivers/huawei/constants.py
[tatlin-common]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/volume/drivers/yadro/tatlin_common.py
[tatlin-client]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/volume/drivers/yadro/tatlin_client.py
[tatlin-api]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/volume/drivers/yadro/tatlin_api.py
[horizon-cinder]: https://github.com/openstack/horizon/blob/stable/2025.1/openstack_dashboard/api/cinder.py
[exporter-readme]: https://github.com/openstack-exporter/openstack-exporter/blob/v1.7.0/README.md
[exporter-cinder]: https://github.com/openstack-exporter/openstack-exporter/blob/v1.7.0/exporters/cinder.go
[exporter-main]: https://github.com/openstack-exporter/openstack-exporter/blob/v1.7.0/main.go
[exporter-base]: https://github.com/openstack-exporter/openstack-exporter/blob/v1.7.0/exporters/exporter.go
[exporter-gomod]: https://github.com/openstack-exporter/openstack-exporter/blob/v1.7.0/go.mod
[gophercloud-pools]: https://github.com/gophercloud/gophercloud/blob/v1.5.0/openstack/blockstorage/extensions/schedulerstats/results.go
[prom-config]: https://prometheus.io/docs/prometheus/latest/configuration/configuration/
[prom-api]: https://prometheus.io/docs/prometheus/latest/querying/api/
[prom-operators]: https://prometheus.io/docs/prometheus/latest/querying/operators/
[prom-alerts]: https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/
[prom-naming]: https://prometheus.io/docs/practices/naming/
[prom-security]: https://prometheus.io/docs/operating/security/
[grafana-datasource]: https://grafana.com/docs/grafana/latest/datasources/prometheus/configure/
[grafana-variables]: https://grafana.com/docs/grafana/latest/datasources/prometheus/template-variables/
[kolla-prometheus]: https://docs.openstack.org/kolla-ansible/2025.1/reference/logging-and-monitoring/prometheus-guide.html
[kolla-defaults]: https://github.com/openstack/kolla-ansible/blob/stable/2025.1/ansible/roles/prometheus/defaults/main.yml
[yadro-satellites]: https://st.yadro.com/docs/Tatlin/YADRO_TATLIN_Satellites_Presentation.pdf
[yadro-service]: https://service.yadro.com/
[yadro-gitlab]: https://gitlab-pub.yadro.com/ycpr/yadro-satellites/monitoring-integrations
[huawei-support]: https://support.huawei.com/enterprise/en/flash-storage/oceanstor-dorado-series-pid-262794301
[huawei-vendor-driver]: https://github.com/Huawei/OpenStack_Driver
[snmp-exporter]: https://github.com/prometheus/snmp_exporter
[node-exporter]: https://github.com/prometheus/node_exporter
[huawei-tests]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/tests/unit/volume/drivers/huawei/test_huawei_drivers.py
[tatlin-tests]: https://github.com/openstack/cinder/blob/stable/2025.1/cinder/tests/unit/volume/drivers/yadro/test_tatlin_client.py
