# Изолированный стенд LUN AIO

Состояние: **AIO развёрнута, обычный iSCSI attach → I/O → detach прошёл**. ВМ не перезапускалась: boot ID гостя и PID QEMU сохранились. Проверка нашего кандидата отдельно выявила отсутствующий `storage_client>=1.3`; managed-LUN функция не включена. [Полный отчёт](../../delivery/lun-hotplug/AIO-CHECK-2026-11-27.md), [результат теста](smoke-state.json), [сервисы](health.json).

Отдельная ВМ189 `lun-aio-epoxy` на Proxmox192.168.10.7.8vCPU,24ГБRAM,120ГБ системный диск и32ГБ дискCinder с serial`LUN_AIO_CINDER_189`. Адрес управления192.168.10.15 получен поDHCP, MAC`BC:24:11:A8:24:E2`. Существующие облака и VPN не используются как часть этого стенда.

## Подключение

С этого Mac:

```sh
ssh -F /Users/dmitry/Desktop/cinder/lab/lun-aio-20261127/ssh_config lun-aio
```

Ключ новой машины сгенерирован перед созданием cloud-init и закреплён в отдельном known_hosts. Изменения ключа не принимаются автоматически. Секретные материалы — в `/Users/dmitry/Desktop/cinder/.private/lun-aio-20261127/`, права700/600; не включать их в отчёты или публикации. Глобальный SSH config/known_hosts не менялись.

API доступны внутри AIO по172.31.218.254; на самом AIO команды выполняются так:

```sh
source /etc/kolla/admin-openrc.sh
source /opt/lun-kolla-venv/bin/activate
openstack compute service list
openstack volume service list
```

Для Horizon (страница входа проверена, HTTP200):

```sh
ssh -F /Users/dmitry/Desktop/cinder/lab/lun-aio-20261127/ssh_config \
  -L 8080:172.31.218.254:80 lun-aio
```

Затем открыть `http://localhost:8080`. Учётные данные нового облака создаются Kolla отдельно и хранятся на AIO в `/etc/kolla/passwords.yml` и `/etc/kolla/admin-openrc.sh`; в этом документе их нет.

Тестовая ВМ `lun-aio-baseline-vm` оставлена работающей. Подключение к ней **с AIO**:

```sh
ssh -i /root/lun-lab/guest-key \
  -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile=/root/lun-lab/guest-known-hosts \
  cirros@172.31.219.127
```

Том `lun-aio-baseline-data` (1 ГиБ) оставлен отключённым, в состоянии `available`. UUID ВМ `8fb26397-2372-4a8c-80c8-b585e2cab32b`, UUID тома `284ff8bf-8446-4859-98fa-ef197a07b41d`. Все остальные UUID — в `smoke-state.json`.

## Сети и хранилище

- `eth0`: управление поDHCP, выход для скачивания пакетов.
- `lun-api`:172.31.218.1/24, VIP172.31.218.254. API/БД/storage остаются внутри гостевого узла.
- `lun-ext`/`lun-access`: частная provider-сеть172.31.219.0/24, адрес хоста172.31.219.1. Тестовые floatingIP доступны с AIO, не выделяются в домашнейLAN.
- Создана tenant-сеть10.219.0.0/24. Для проверки I/O внешний интернет в тестовой ВМ не требуется и отдельно не настраивался.
- `cinder-volumes`: только новый32ГБ диск с проверенным serial и пустыми сигнатурами перед инициализацией. Диски других ВМ и прежние NFS-экспорты не участвуют.

## Воспроизведение и ограничения

`bootstrap.sh` закрепляет официальные Rocky9.8 vault-репозитории, обновляет только новуюВМ, готовит Python3.12/Kolla20.x и расширяет её системныйPV. `prepare-guest.sh` однократно проверяет и создаёт CinderVG и частные интерфейсы. `deploy.sh` создаёт свежие пароли, проверяет localhost-only inventory, выполняет bootstrap/prechecks/deploy/post-deploy. Ansible collection закреплена в `collections.yml` на официальном commit `2025.1-eom`, поскольку `stable/2025.1` удалена. После первоначального отказа `install-deps` использован `resume-deploy.sh`, сохраняющий существующие пароли. Модули для bootstrap предоставляются комплектом Ansible11.13.0 с core2.18.20. Команды не следует запускать вслепую повторно: изучить exit/log и существующие ресурсы.

Логи на AIO: `/root/lun-lab/bootstrap.log`, `/root/lun-lab/deploy.log`, `/root/lun-lab/logs/`; маркеры `.exit` содержат код завершения. Версии deployment-venv — `/root/lun-lab/deployment-requirements.txt`. Все настройки Kolla находятся только на новой ВМ, `/etc/kolla/`.

Успешный запуск после исправления зависимостей: `/root/lun-lab/resume-deploy.log`, `resume-deploy.exit=0`. Тест: `/root/lun-lab/smoke.log`, `smoke.exit=0`; повторный слепой запуск `smoke.py` запрещён его однократным маркером. `qualify-compute.sh` проверял штатную Nova и кандидат в одноразовых контейнерах; материалы — `qualification/`. Флаг multicast внутреннего dummy-интерфейса сохранён в `/usr/local/sbin/lun-aio-net`, служба `lun-aio-net` включена.

Успех обычного OpenStack volume attach/detach проверяет работоспособность стенда. Он не подтверждает нашу managed whole-LUN функцию, hot-add virtio-scsi, FC, migration или HA. У кандидата2193 остаётся отдельно выявленная зависимость PVS`storage_client>=1.3`. Подмена её unit-заглушкой в runtime недопустима.

Стенд можно штатно остановить через Proxmox после завершения тестов. Для полного удаления сначала сверитьVMID189, имя и принадлежность всех её дисков; удалять только этуВМ и её собственный snippet`/mnt/storage-big-2/snippets/lun-aio-189-user.yml`. Остальные ВМ, storage, snippets и локальные материалы реализации сохраняются. Автоматического удаления нет.

Сейчас ВМ189 оставлена включённой; Proxmox `onboot=0`. Перезагрузка AIO после завершения всего развёртывания отдельно не испытывалась. При создании snippet команда `install -d -m700` установила режим700 существующей папки `/mnt/storage-big-2/snippets`; содержимое других snippets не менялось. Эта деталь также сохранена в журнале работ.

Использованы [Quickstart Kolla2025.1](https://docs.openstack.org/kolla-ansible/2025.1/user/quickstart.html) и [Cinder LVM/iSCSI](https://docs.openstack.org/kolla-ansible/2025.1/reference/storage/cinder-guide.html). Проверка этих документов и подготовка конфигурации не заменяют итоговые результаты развёртывания.
