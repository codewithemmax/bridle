#!/usr/bin/env bash
# Boot the QNX 8.0 VM in QEMU with user-mode networking (D-8).
# Forwards (127.0.0.1 only, D-37): host 2222 -> VM 22, 7001 -> aiproxy, 7002 -> paneld.
# Quit with Ctrl+A then X. Do not use mkqnximage --run (needs br0, missing in WSL).
set -euo pipefail
. "$(dirname "$0")/env.sh"

OUT="$VM_DIR/output"
for f in "$OUT/disk-qemu.vmdk" "$OUT/ifs.bin"; do
    if [ ! -f "$f" ]; then
        echo "error: $f not found. Build the VM image first (not part of this repo)." >&2
        exit 1
    fi
done

KVM=()
if [ -w /dev/kvm ]; then
    KVM=(--enable-kvm -cpu host)
else
    echo "warning: /dev/kvm not writable, running without KVM (slow)" >&2
fi

exec qemu-system-x86_64 -smp 2 "${KVM[@]}" -m 1G \
    -drive file="$OUT/disk-qemu.vmdk",if=ide,id=drv0 \
    -netdev user,id=net0,hostfwd=tcp:127.0.0.1:"$SSH_PORT"-:22,hostfwd=tcp:127.0.0.1:"$AIPROXY_PORT"-:7001,hostfwd=tcp:127.0.0.1:"$PANELD_PORT"-:7002 \
    -device virtio-net-pci,netdev=net0 \
    -kernel "$OUT/ifs.bin" -serial mon:stdio -nographic \
    -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0
