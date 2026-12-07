# Authors: Martin Urban, Hannah Kullik
"""Runs pytest on the tests beside this file; extra arguments go to pytest.

    bazel test //tests                                # all tests
    bazel test //tests --test_arg=-k --test_arg=undo  # a selection
"""

import os
import pathlib
import sys

import pytest


def main() -> int:
  """Runs pytest against the tests directory or PYTEST_SUBDIR.

  Returns:
    Pytest exit status code.
  """
  tmp_tests = pathlib.Path(__file__).parent
  tmp_subdir = os.environ.get("PYTEST_SUBDIR", "").strip()
  tmp_target = str(tmp_tests / tmp_subdir) if tmp_subdir else str(tmp_tests)
  return pytest.main(
      [
          tmp_target,
          # pytest lists every folder from its root down to the tests; the
          # repository's root on Windows, the execroot, holds other tests'
          # temporary files, which can vanish while it lists them.
          f"--rootdir={tmp_tests}",
          # The runfiles tree is read-only; pytest's cache would write into it.
          "-p",
          "no:cacheprovider",
          *sys.argv[1:],
      ]
  )


if __name__ == "__main__":
  sys.exit(main())
