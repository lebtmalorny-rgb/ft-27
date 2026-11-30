# I3 exact selector and raw evidence ledger

Focused commands below are replay commands reconstructed from raw unittest test IDs; final commands are the actual argv headers captured by the runner. No focused run used NOVA_UNIT_SYNC_TPOOL.

## task-5c-i3-boundary-red.log

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_startup.ManagedStartupTest.test_startup_uses_actual_readonly_selected_connector nova.tests.unit.compute.test_lun_target.TargetContractTest.test_target_uses_actual_readonly_selected_connector
```

Ran 2 tests in 1.086s
FAILED (failures=2)

## task-5c-i3-boundary-green.log

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_startup.ManagedStartupTest.test_startup_uses_actual_readonly_selected_connector nova.tests.unit.compute.test_lun_target.TargetContractTest.test_target_uses_actual_readonly_selected_connector
```

Ran 2 tests in 1.061s
OK

## task-5c-i3-collector-controls.log

```sh
.venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_lun_connector.ReadonlyConnectorTest.test_actual_selected_getters_return_local_evidence nova.tests.unit.virt.libvirt.test_lun_connector.ReadonlyConnectorTest.test_invalid_selected_identity_refuses_without_setup nova.tests.unit.virt.libvirt.test_lun_connector.ReadonlyConnectorTest.test_missing_selected_identity_refuses_without_setup nova.tests.unit.virt.libvirt.test_lun_connector.ReadonlyConnectorTest.test_read_executor_denies_other_commands_paths_or_options
```

Ran 4 tests in 0.189s
OK

## task-5c-i3-final-affected.log

```sh
/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/bin/python validation/run-unit.py nova.tests.unit.compute.test_lun_startup nova.tests.unit.compute.test_lun_target nova.tests.unit.virt.libvirt.test_lun_connector nova.tests.unit.objects.test_objects.TestObjectVersions.test_versions
```

Ran 92 tests in 25.774s
OK
EXIT 0

## task-5c-i3-final-libvirt.log

```sh
NOVA_UNIT_SYNC_TPOOL=1 /Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_restores_empty_controller_once nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_defers_volume_until_full_validation nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_replaces_volume_placeholder nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_rejects_incompatible_saved_disk_before_connect nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_repository_failure_does_not_connect nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_missing_saved_wwid_refuses_before_connect nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_owned_startup_receipt nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_owned_config_uses_same_live_scope nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_owned_wrong_wwid_retains_without_backend nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_pins_default_machine nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_pins_pc_alias nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_pins_q35_alias nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_pins_q35_without_image_machine nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_ignores_new_target_default_version nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_rejects_explicit_machine_version nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_rejects_explicit_machine_family nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_rejects_pc_alias_for_q35 nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_managed_guest_checks_saved_machine_target_support nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_works_correctly_mocked nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_with_transport_ip nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_block_with_config_drive_success nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_block_with_config_drive_mocked_with_vfat nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_volume_backed nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_volume_backed_encrypted nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_plug_vifs_retry_fails nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_plug_vifs_retry_works nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_plug_vifs_with_dest_port_bindings nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_image_not_created_with_shared_storage nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_with_not_shared_instance_path nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_recreate_disk_info nova.tests.unit.virt.libvirt.test_driver.LibvirtConnTestCase.test_pre_live_migration_with_perf_events
```

Ran 31 tests in 1.190s
OK
EXIT 0
