import io
import sys
from contextlib import redirect_stdout

from node2vec_adapters import read_spec, run_spec


if __name__ == "__main__":
    spec = read_spec(sys.argv[1])
    captured = io.StringIO()
    with redirect_stdout(captured):
        result = run_spec(spec)
    logs = captured.getvalue()
    if logs:
        print(logs, file=sys.stderr, end="")
    print(__import__("json").dumps(result))
