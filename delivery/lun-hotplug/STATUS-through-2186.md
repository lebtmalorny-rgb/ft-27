# Исправлены target/adoption — 25.11.2026

Checkpoint2186: закрыты все 10 ранее воспроизведённых сбоев целевого подключения и adoption. Исправлены классификация TargetInvocation и выбор host исполняющего owner для локальных ресурсов; тестовые fixtures обновлены без ослабления запрета прямого доступа compute к БД. [Изменения, diff и проверки](TARGET-FIXES-2026-11-25.md).

Свежие результаты: **108/108** target/adoption, **494/494** ядро LUN+Cinder+SCSI boundaries, **432/432** ordinary mutations/libvirt/crypto, **37/37** CLI. В494 и432 пересекаются3 boundary tests. Статические проверки и неизменность исходников после фиксации прошли. Из1957 Python-файлов изменены5; companion сохранён.

**Lifecycle остаётся незавершённым:** дополнительная выборка startup/local-power/local-start/initial-startup дала19 сбоев из103. Те же19 методов с теми же причинами воспроизводятся на сохранённых модулях checkpoint2174. Часть связана с fixtures/версиями; boot policy, readiness и iSCSI conflict требуют отдельного разбора. Нельзя объявлять всю ветку зелёной.

Исходная цель сохранена: горячее подключение и отключение целого FC/iSCSI LUN через Cinder к работающей ВМ, с добавлением virtio-scsi при технической возможности. Новые NFS/RBD/backend-профили не добавлялись. Обычные операции и согласованные lifecycle/migration/HA остаются обязательными.

Дальше — ограниченный разбор оставшихся lifecycle проверок, затем самостоятельный минимальный пакет и приёмка attach→I/O→detach. Общий admission storage3/network1/pvs1 пока сохранён. Rocky9.8/SAN/libvirt и HA Masakari→Ironic+etcd не проверены на стенде; функция выключена. Коммитов, публикации и развёртывания не было.

[Предыдущее состояние через2174](STATUS-through-2174.md) · [Выделение FC/iSCSI](SCSI-EXTRACTION-2026-11-25.md) · [Аудит исходной цели](SCOPE-AUDIT-2026-11-25.md).

Рабочая папка: `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`.
