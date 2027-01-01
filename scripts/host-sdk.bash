# Sourced only by native toolchain builders. Keep SDKROOT on the host side;
# never pass this path to GCC's target --with-sysroot or GRUB target flags.
host_sdk_identity=
if [[ "$(uname -s)" == Darwin ]]; then
    SDKROOT="$(python3 "$root/scripts/resolve-host-sdk.py")" || exit 1
    export SDKROOT
    host_sdk_identity="$(python3 "$root/scripts/resolve-host-sdk.py" --identity "$SDKROOT")" || exit 1
fi
