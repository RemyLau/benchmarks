#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DATA_DIR="$ROOT_DIR/data"

cd "$DATA_DIR"

URL="https://ftp.ebi.ac.uk/pub/databases/gencode/Gencode_human/release_49/gencode.v49.annotation.gtf.gz"

curl -L -o gencode.v49.annotation.gtf.gz "$URL"
gzip -dkf gencode.v49.annotation.gtf.gz

python -c "from pathlib import Path
src = Path('gencode.v49.annotation.gtf')
dst = Path('gencode.v49.annotation.small.gtf')
count = 0
with src.open() as fin, dst.open('w') as fout:
    for line in fin:
        if line.startswith('#'):
            fout.write(line)
            continue
        if count < 10000:
            fout.write(line)
            count += 1
        else:
            break
print(f'wrote {count} records to {dst.name}')"
