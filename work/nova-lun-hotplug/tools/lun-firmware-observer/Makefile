# Build only on qualified Linux x86_64 with Linux >=6.8 UAPI headers.
CC ?= cc
CFLAGS ?= -O2 -std=c11 -Wall -Wextra -Werror -fstack-protector-strong
LDFLAGS ?= -Wl,-z,relro,-z,now
PYTHON_TREE ?=
DESTDIR ?=

all: nova-lun-firmware-probe

nova-lun-firmware-probe: probe.c
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $<

install: nova-lun-firmware-probe
	test -n "$(PYTHON_TREE)"
	test -f "$(PYTHON_TREE)/nova/virt/libvirt/firmware_code.py"
	test -f "$(PYTHON_TREE)/oslo_serialization/jsonutils.py"
	install -d -m 0755 $(DESTDIR)/usr/lib/nova-lun-firmware/python
	cp -a "$(PYTHON_TREE)/." $(DESTDIR)/usr/lib/nova-lun-firmware/python/
	install -d -m 0755 $(DESTDIR)/usr/libexec
	install -m 0700 nova-lun-firmware-probe $(DESTDIR)/usr/libexec/nova-lun-firmware-probe

	install -m 0700 launcher.py $(DESTDIR)/usr/libexec/nova-lun-firmware-observer.py

.PHONY: all install
