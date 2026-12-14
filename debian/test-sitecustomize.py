"""Pybuild-only namespace bootstrap, removed before installation."""

from pathlib import Path
from pkgutil import extend_path

import tgext

# The build directory is deliberately first, even when an older installed
# tgext.altcha sits under a regular (non-PEP420) tgext parent. Retain paths
# for other installed pluggables. Child regression processes inherit the
# build directory in PYTHONPATH and execute the same startup hook.
source = str(Path(__file__).resolve().parent / "tgext")
tgext.__path__ = [source] + [path for path in extend_path(tgext.__path__, tgext.__name__)
                            if Path(path).resolve() != Path(source)]
