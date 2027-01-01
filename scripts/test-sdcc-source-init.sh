#!/bin/sh
# Local, disposable Git source fixture. No network, system SDCC or user edits.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
src="$scratch/sdcc"
fixture="$scratch/firmware"
mkdir -p "$src" "$fixture/scripts"
cp "$root/scripts/bootstrap-sdcc.sh" "$fixture/scripts/"
mkdir -p "$fixture/seeds"
cp "$root/seeds/git.sh" "$fixture/seeds/"
git -C "$src" init -q
git -C "$src" config user.name Test
git -C "$src" config user.email test@example.invalid
cat > "$src/configure" <<'MOCK'
#!/bin/sh
set -eu
# Prove we reached the actual pinned archive, not the parent's Git tree.
echo 'pinned configure reached' >&2
exit 42
MOCK
git -C "$src" add configure
git -C "$src" commit -qm source
pin=$(git -C "$src" rev-parse HEAD)
git -C "$fixture" init -q
git -C "$fixture" config user.name Test
git -C "$fixture" config user.email test@example.invalid
GIT_ALLOW_PROTOCOL=file git -C "$fixture" submodule add -q "$src" toolchains/sdcc
git -C "$fixture" add scripts seeds
git -C "$fixture" commit -qm firmware
git -C "$fixture" submodule deinit -f toolchains/sdcc >/dev/null
if SDCC_SOURCE_AUTO_INIT=0 "$fixture/scripts/bootstrap-sdcc.sh" "$scratch/install" >"$scratch/off.log" 2>&1; then
    echo 'incorrect success with initialization disabled' >&2; exit 1
fi
grep -q 'Initialize the pinned dependency' "$scratch/off.log"
test ! -e "$fixture/toolchains/sdcc/.git"
if GIT_ALLOW_PROTOCOL=file "$fixture/scripts/bootstrap-sdcc.sh" "$scratch/install" >"$scratch/on.log" 2>&1; then
    echo 'unexpected success from deliberate configure failure' >&2; exit 1
fi
grep -q 'pinned configure reached' "$scratch/on.log"
test "$(git -C "$fixture/toolchains/sdcc" rev-parse HEAD)" = "$pin"
# A locally edited or advanced checkout must not get reset by auto-grab.
git -C "$fixture/toolchains/sdcc" -c user.name=Test -c user.email=test@example.invalid commit --allow-empty -qm newer
new=$(git -C "$fixture/toolchains/sdcc" rev-parse HEAD)
if GIT_ALLOW_PROTOCOL=file "$fixture/scripts/bootstrap-sdcc.sh" "$scratch/install" >"$scratch/mismatch.log" 2>&1; then
    echo 'accepted an unpinned SDCC checkout' >&2; exit 1
fi
grep -q 'differs from the recorded pin' "$scratch/mismatch.log"
test "$(git -C "$fixture/toolchains/sdcc" rev-parse HEAD)" = "$new"
git -C "$fixture/toolchains/sdcc" checkout -q "$pin"
printf '# local edit\n' >> "$fixture/toolchains/sdcc/configure"
if GIT_ALLOW_PROTOCOL=file "$fixture/scripts/bootstrap-sdcc.sh" "$scratch/install" >"$scratch/dirty.log" 2>&1; then
    echo 'accepted a dirty SDCC checkout' >&2; exit 1
fi
grep -q 'has local changes' "$scratch/dirty.log"
grep -q '# local edit' "$fixture/toolchains/sdcc/configure"
echo 'SDCC exact auto-init, offline override, mismatch and dirty guard passed'
