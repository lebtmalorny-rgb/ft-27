# Notification source boundary for the existing compatibility row

Root read-only lookup 2026-11-19 while sole author implements forward metadata
refresh. No implementation release or priority change follows this note.

Current swap integration fixtures replace compute_utils.notify_about_volume_swap
(test_ordinary_nvme_swap.py actual manager branch). Actual serialized detach
fixtures also replace notify_about_volume_attach_detach and manager's legacy
_notify_about_instance_usage; the basic receiver helper replaces volume usage
collection. Their successful storage chains do not exercise real payload bodies.

Actual versioned route: compute.utils notify_about_volume_swap constructs
InstanceActionVolumeSwapPayload -> InstanceActionPayload -> InstancePayload,
then NotificationBase.emit. Attach/detach uses InstanceActionVolumePayload.
The base payload reads network info, FlavorPayload, BlockDevicePayload,
SharePayload, system_metadata locked_reason and mapped Instance fields.
BlockDevicePayload.from_instance uses instance.get_bdms when
notifications.bdms_in_notifications is enabled; SharePayload uses
instance.get_shares when include_share_mapping is enabled. Thus original
readers/current object state matter even when broker transport is fake.

Disk device_metadata is not a field in these payloads. Do not infer a stale
notification defect merely because SwapCall preserves the caller's loaded
device_metadata object while the database changes. Actual BDM payload reads and
whole notification ordering must be checked separately.

Actual legacy route: manager._notify_about_instance_usage ->
compute.utils.notify_about_instance_usage -> notifications.info_from_instance.
The latter may call Glance.generate_image_url/Keystone endpoint lookup and
reads flavor/Instance fields. Notifier.info/error is reached after payload
construction; best_effort=False propagates failures. Volume usage additionally
uses driver.block_stats and VolumeUsage.save only when polling interval >0.

Ordering: _detach_volume sends versioned START and volume usage before native
driver detach. After that helper returns, legacy volume.detach and versioned END
occur before tagged metadata removal/final local BDM receipt in the owned path.
Actual selected ordinary swap manager sends END after SwapCall.complete and its
exact local ACK. Notification failure here must not be mistaken for authority
to replay an earlier storage effect or run legacy compensation.

Future bounded controls should exercise actual payload builders/readers with
only terminal external transport leaves fake, distinguish settings/disabled
branches, and verify failures preserve the reached operation state. This is
the already required notification/error row, not a new requirement for broker
deployment or a separate durable notification workflow.
