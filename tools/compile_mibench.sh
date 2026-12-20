#!/bin/sh
# Recompile the 15 MiBench programs used in the project book (section 4.1)
# with the ARM GCC cross-toolchain, then build the dashboard data.
#   usage: tools/compile_mibench.sh <path-to-mibench-checkout> <build-dir>
#   needs: arm-linux-gnueabihf-gcc, arm-linux-gnueabihf-as, arm-linux-gnueabihf-objdump
#   MiBench source: https://github.com/embecosm/mibench
set -e
M=$1; OUT=$2
mkdir -p "$OUT"
while read -r name src extra; do
  dir=$(dirname "$M/$src")
  arm-linux-gnueabihf-gcc -S -w $extra -I"$dir" -o "$OUT/$name.s" "$M/$src"
  arm-linux-gnueabihf-as "$OUT/$name.s" -o "$OUT/$name.o"
  arm-linux-gnueabihf-objdump -d "$OUT/$name.o" > "$OUT/$name.dis"
  echo "compiled $name"
done <<LIST
adpcm telecomm/adpcm/src/adpcm.c
basicmath automotive/basicmath/basicmath_small.c
bf security/blowfish/bf.c
bitcnts automotive/bitcount/bitcnts.c
blowfish security/blowfish/bf_enc.c
crc_32 telecomm/CRC32/crc_32.c
dijkstra network/dijkstra/dijkstra_small.c
fftmisc telecomm/FFT/fftmisc.c
lame consumer/lame/lame3.70/lame.c -DHAVEMPGLIB -DLAMEPARSE
patricia network/patricia/patricia.c
pbmsrch_small office/stringsearch/pbmsrch_small.c
pgp security/pgp/src/pgp.c -DUNIX -DPORTABLE -DIDEA32 -DMPORTABLE
qsort automotive/qsort/qsort_small.c
susan automotive/susan/susan.c
sha security/sha/sha.c
LIST
python3 "$(dirname "$0")/benchmarks.py" "$OUT" "$(dirname "$0")/../docs/bench"
