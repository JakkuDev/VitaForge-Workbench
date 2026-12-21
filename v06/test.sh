#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build-vita
cd build-vita
py=${PYTHON:-../../v03/.venv/bin/python}
py=$(realpath -s "$py")
translator=$(realpath -s ../translate.py)

run_host_suite() {
    local bits=$1
    shift
    if [[ $bits == 32 && ${VITAFORGE_SKIP_HOST32:-0} == 1 ]]; then
        echo "32-bit execution skipped: $* (compiled only)"
        return
    fi
    timeout 30 "$@"
}

# Main arithmetic/control-flow probe.
gcc -m32 -O2 -fno-pie -fno-stack-protector -c ../probe.c -o probe.o
file probe.o | grep -q "ELF 32-bit"
"$py" "$translator"
cp translated.c translated.first.c
"$py" "$translator" >/dev/null
cmp translated.c translated.first.c
cmp translated.c ../translated.c || { echo "Generated source differs from v06 baseline"; exit 1; }
# 32-bit host suite (using probe.o reference)
gcc -m32 -O2 -Wall -Wno-unused-label -Wno-unused-variable -fsanitize=undefined,bounds -fno-sanitize-recover=all ../suite.c probe.o translated.c -o suite32
file suite32 | grep -q "ELF 32-bit"
run_host_suite 32 ./suite32
# 64-bit host suite (additional verification)
gcc -O2 -Wall -Wno-unused-label -Wno-unused-variable -fsanitize=undefined,bounds -fno-sanitize-recover=all ../suite.c ../probe.c translated.c -o suite
file suite | grep -q "ELF 64-bit"
run_host_suite 64 ./suite

# 8-bit CMP/TEST flag regression fixture.
mkdir -p flag8
(
    cd flag8
    as --32 ../../fixtures/flag8.s -o probe.o
    file probe.o | grep -q "ELF 32-bit"
    "$py" "$translator"
    cp translated.c translated.first.c
    "$py" "$translator" >/dev/null
    cmp translated.c translated.first.c
    gcc -m32 -O2 -Wall -Wno-unused-label -Wno-unused-variable -fsanitize=undefined,bounds -fno-sanitize-recover=all ../../suite_flags.c translated.c -o suite_flags32
    file suite_flags32 | grep -q "ELF 32-bit"
    run_host_suite 32 ./suite_flags32
    gcc -O2 -Wall -Wno-unused-label -Wno-unused-variable -fsanitize=undefined,bounds -fno-sanitize-recover=all ../../suite_flags.c translated.c -o suite_flags
    file suite_flags | grep -q "ELF 64-bit"
    run_host_suite 64 ./suite_flags
)

# Verify diagnostics and failure status with unsupported inputs.
expect_translation_failure() {
    local name=$1
    local fixture
    fixture=$(realpath -s "$2")
    shift 2
    local tmp
    tmp=$(mktemp -d)
    as --32 "$fixture" -o "$tmp/probe.o"
    if (cd "$tmp" && "$py" "$translator" > result); then
        echo "$name diagnostics FAIL: translation succeeded"
        rm -rf "$tmp"
        return 1
    fi
    local pattern
    for pattern in "$@"; do
        if ! grep -q -- "$pattern" "$tmp/result"; then
            echo "$name diagnostics FAIL: missing '$pattern'"
            cat "$tmp/result"
            rm -rf "$tmp"
            return 1
        fi
    done
    if [ -e "$tmp/translated.c" ]; then
        echo "$name diagnostics FAIL: translated.c written"
        rm -rf "$tmp"
        return 1
    fi
    rm -rf "$tmp"
    echo "$name diagnostics PASS"
}

expect_translation_failure "Unsupported instruction" ../fixtures/unsupported.s \
    'Unsupported 0x0000 not ' \
    'Unsupported 0x0002 neg ' \
    'coverage 1/3'
expect_translation_failure "Indirect control flow" ../fixtures/indirect.s \
    'Unsupported 0x0000 call eax (Indirect call not supported)' \
    'Unsupported 0x0002 jmp eax (Indirect jmp not supported)' \
    'coverage 1/3'
expect_translation_failure "Unsupported widths" ../fixtures/width16.s \
    'Unsupported operand width 2 for cmp' \
    'Unsupported operand width 2 for test' \
    'Unsupported operand width 2 for push' \
    'Unsupported pop operand' \
    'coverage 1/5'

# Stage 2: differential fixtures and direct generated flag helpers.
run_differential_fixture() {
    local fixture=$1 suite=$2 bits
    mkdir -p "$fixture"
    (
        cd "$fixture"
        as --32 "../../fixtures/$fixture.s" -o probe.o
        file probe.o | grep -q 'ELF 32-bit'
        "$py" "$translator"
        cp translated.c translated.first.c
        "$py" "$translator" >/dev/null
        cmp translated.c translated.first.c
        for bits in 32 64; do
            gcc -m"$bits" -O2 -Wall -Wno-unused-label -Wno-unused-variable \
                -fsanitize=undefined,bounds -fno-sanitize-recover=all \
                "../../suite_$suite.c" translated.c -o "suite$bits"
            file "suite$bits" | grep -q "ELF $bits-bit"
            run_host_suite "$bits" "./suite$bits"
        done
    )
}
run_differential_fixture arith32 arith
run_differential_fixture bytes bytes
for bits in 32 64; do
    gcc -m"$bits" -O2 -Wall -Wno-unused-label -Wno-unused-variable \
        -fsanitize=undefined,bounds -fno-sanitize-recover=all \
        ../suite_helpers.c -o "suite_helpers$bits"
    file "suite_helpers$bits" | grep -q "ELF $bits-bit"
    run_host_suite "$bits" "./suite_helpers$bits"
done
expect_translation_failure 'Unsupported flag instructions' ../fixtures/flag_unsupported.s \
    'Unsupported instruction: js)' 'Unsupported instruction: jns)' \
    'Unsupported instruction: jo)' 'Unsupported instruction: jno)' \
    'Unsupported instruction: jp)' 'Unsupported instruction: jnp)' \
    'Unsupported instruction: setne)' 'Unsupported instruction: cmove)' \
    'Unsupported instruction: adc)' 'Unsupported instruction: sbb)' \
    'Unsupported instruction: inc)' 'Unsupported instruction: dec)' \
    'Unsupported instruction: neg)' 'Unsupported instruction: shl)' \
    'Unsupported instruction: sar)' 'Unsupported instruction: pushfd)' \
    'Unsupported instruction: popfd)' 'coverage 1/18'

expect_translation_failure 'Segment/address/operand prefixes' ../fixtures/prefixes.s \
    'Segment override prefixes are unsupported' 'Expected a 32-bit effective address' \
    '16-bit RET is unsupported' 'coverage 1/5'
expect_translation_failure 'ELF .text relocation' ../fixtures/relocation.s \
    '0x0001: R_386_PC32, symbol .external_target.' '1 unresolved .text relocation'

mkdir -p stack
(
    cd stack
    as --32 ../../fixtures/stack.s -o probe.o
    "$py" "$translator"
    cp translated.c translated.first.c
    "$py" "$translator" >/dev/null
    cmp translated.c translated.first.c
    for bits in 32 64; do
        reference=()
        if [[ $bits == 32 ]]; then reference=(probe.o); fi
        gcc -m"$bits" -O2 -Wall -Wno-unused-label -Wno-unused-variable \
            -fsanitize=undefined,bounds -fno-sanitize-recover=all \
            ../../suite_stack.c translated.c "${reference[@]}" -o "suite$bits"
        run_host_suite "$bits" "./suite$bits"
    done
)
"$py" ../test_elf.py "$translator" probe.o
